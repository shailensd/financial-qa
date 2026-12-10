"""
FastAPI application for FinDoc Intelligence.

Users create companies, upload their documents (S-1/IPO prospectuses, 10-Ks,
annual reports, ...), pull in recent news sentiment, and ask questions that the
Planner-Executor-Critic agent answers with citations.
"""

import hashlib
import logging
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import Depends, FastAPI, File, Form, HTTPException, Query, UploadFile, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app import crud
from app.agent.pipeline import run_agent_pipeline
from app.auth import CurrentUser, auth_enabled, get_current_user
from app.config import settings
from app.database import SessionLocal, engine, get_db
from app.ml.document_processor import SUPPORTED_EXTENSIONS
from app.ml.hybrid_retrieval import HybridRetriever
from app.ml.llm_router import LLMRouter
from app.models import Company, Document
from app.services import news as news_service
from app.services import quotes as quote_service
from app.services.ingestion import fail_interrupted_ingestions, schedule_ingestion


logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(name)s - %(levelname)s - %(message)s")
logger = logging.getLogger(__name__)

DOC_TYPES = {"S-1", "F-1", "424B", "10-K", "10-Q", "20-F", "8-K", "annual_report", "investor_presentation", "other"}

# Process-wide singletons (stateless; safe to share across requests)
hybrid_retriever: Optional[HybridRetriever] = None
llm_router: Optional[LLMRouter] = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    global hybrid_retriever, llm_router
    logger.info("Starting FinDoc Intelligence API")
    hybrid_retriever = HybridRetriever(db_session_factory=SessionLocal)
    llm_router = LLMRouter()
    try:
        failed = await fail_interrupted_ingestions(SessionLocal)
        if failed:
            logger.warning(f"Marked {failed} interrupted ingestion(s) as failed")
    except Exception as e:
        logger.error(f"Database not ready at startup (did you run `alembic upgrade head`?): {e}")
    if not settings.available_models:
        logger.warning("No LLM is available: set an API key (GROQ/GEMINI/OPENAI/ANTHROPIC) or ENABLE_OLLAMA=true")
    yield
    await engine.dispose()


app = FastAPI(
    title="FinDoc Intelligence API",
    description="Upload company filings, track news sentiment, and ask cited questions.",
    version="2.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(Exception)
async def global_exception_handler(request, exc: Exception):
    logger.error(f"Unhandled exception: {exc}", exc_info=True)
    return JSONResponse(status_code=500, content={"detail": "Internal server error"})


def get_llm_router() -> LLMRouter:
    return llm_router or LLMRouter()


def get_retriever() -> HybridRetriever:
    return hybrid_retriever or HybridRetriever(db_session_factory=SessionLocal)


# ============================================================================
# Schemas
# ============================================================================

class CompanyCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=200)
    ticker: Optional[str] = Field(None, max_length=15)
    description: Optional[str] = Field(None, max_length=2000)


class CompanyOut(BaseModel):
    id: int
    name: str
    ticker: Optional[str]
    description: Optional[str]
    document_count: int = 0
    ready_document_count: int = 0
    news_refreshed_at: Optional[datetime] = None
    created_at: datetime


class DocumentOut(BaseModel):
    id: int
    company_id: int
    title: str
    doc_type: str
    filename: str
    size_bytes: int
    status: str
    progress: float
    error: Optional[str]
    page_count: Optional[int]
    chunk_count: int
    created_at: datetime


class NewsArticleOut(BaseModel):
    id: int
    title: str
    url: str
    source: Optional[str]
    summary: Optional[str]
    provider: str
    published_at: Optional[datetime]
    sentiment_score: Optional[float]
    sentiment_label: Optional[str]
    sentiment_rationale: Optional[str]


class SentimentOut(BaseModel):
    company_id: int
    score: Optional[float]
    label: Optional[str]
    article_count: int
    positive: int
    neutral: int
    negative: int
    daily: List[Dict[str, Any]]
    summary: Optional[str]
    refreshed_at: Optional[datetime]
    articles: List[NewsArticleOut]


class RefreshOut(BaseModel):
    fetched: int
    new: int
    scoring: str
    sentiment: SentimentOut


class QueryRequest(BaseModel):
    session_id: str = Field(..., min_length=1, max_length=100)
    company_id: int
    query_text: str = Field(..., min_length=3, max_length=2000)
    model: Optional[str] = Field(
        None, max_length=50,
        description="Optional alias to try first for every step. Normally omitted: each step is routed "
                    "to the best available model, with automatic failover.",
    )


class CitationOut(BaseModel):
    source_id: Optional[str]
    chunk_id: int
    chunk_text: str
    relevance_score: float
    document_title: Optional[str] = None
    page_number: Optional[int] = None
    section_label: Optional[str] = None


class ModelResponse(BaseModel):
    model: str                       # alias that wrote the answer
    models_used: Dict[str, str] = {}  # task -> alias (planner, calc, answer)
    mode: str
    response_text: str
    confidence_score: float
    refusal_flag: bool
    refusal_reason: Optional[str]
    repair_count: int
    citations: List[CitationOut]
    agent_trace: Dict[str, Any]
    latency_ms: int


class QueryResponse(BaseModel):
    results: List[ModelResponse]  # one result; a list for API compatibility


class HistoryTurn(BaseModel):
    query_id: int
    query_text: str
    timestamp: str
    model_used: str
    response_text: str
    confidence_score: float
    refusal_flag: bool
    repair_count: int


class HistoryResponse(BaseModel):
    session_id: str
    turns: List[HistoryTurn]


class LogEntry(BaseModel):
    log_id: int
    session_id: str
    query_id: int
    timestamp: str
    log_json: dict


class LogsResponse(BaseModel):
    logs: List[LogEntry]


class QuoteOut(BaseModel):
    symbol: str
    price: float
    change: Optional[float]
    change_percent: Optional[float]
    open: Optional[float]
    high: Optional[float]
    low: Optional[float]
    previous_close: Optional[float]
    as_of: Optional[datetime]       # time of the last trade
    source: str


class SavedAnswerCreate(BaseModel):
    question: str = Field(..., min_length=1, max_length=4000)
    answer: ModelResponse              # the answer exactly as /query returned it
    asked_at: Optional[datetime] = None


class SavedAnswerOut(BaseModel):
    id: int
    company_id: int
    question: str
    answer: ModelResponse
    asked_at: Optional[datetime]
    created_at: datetime


def _company_out(company: Company, total: int = 0, ready: int = 0) -> CompanyOut:
    return CompanyOut(
        id=company.id, name=company.name, ticker=company.ticker, description=company.description,
        document_count=int(total or 0), ready_document_count=int(ready or 0),
        news_refreshed_at=company.news_refreshed_at, created_at=company.created_at,
    )


def _document_out(d: Document) -> DocumentOut:
    return DocumentOut(
        id=d.id, company_id=d.company_id, title=d.title, doc_type=d.doc_type, filename=d.filename,
        size_bytes=d.size_bytes, status=d.status, progress=round(d.progress or 0.0, 3), error=d.error or None,
        page_count=d.page_count, chunk_count=d.chunk_count or 0, created_at=d.created_at,
    )


async def _require_company(db: AsyncSession, company_id: int, user: CurrentUser) -> Company:
    """The company, if it belongs to the caller. Someone else's company is reported as not found."""
    company = await crud.get_company(db, company_id)
    if company is None or company.owner_id != user.id:
        raise HTTPException(status_code=404, detail="Company not found")
    return company


async def _require_document(db: AsyncSession, document_id: int, user: CurrentUser) -> Document:
    document = await crud.get_document(db, document_id)
    if document is None or (await crud.get_company(db, document.company_id)).owner_id != user.id:
        raise HTTPException(status_code=404, detail="Document not found")
    return document


# ============================================================================
# System
# ============================================================================

@app.get("/", tags=["System"])
async def root():
    return {"name": "FinDoc Intelligence API", "version": "2.0.0", "docs": "/docs", "health": "/health"}


@app.get("/health", tags=["System"])
async def health_check(db: AsyncSession = Depends(get_db)):
    db_status, vector_status = "disconnected", "n/a"
    try:
        await db.execute(text("SELECT 1"))
        db_status = "connected"
        if db.bind.dialect.name == "postgresql":
            found = (await db.execute(text("SELECT 1 FROM pg_extension WHERE extname = 'vector'"))).scalar()
            vector_status = "ready" if found else "missing"
    except Exception as e:
        logger.error(f"Database health check failed: {e}")
    models = settings.available_models
    ok = db_status == "connected" and vector_status != "missing" and bool(models)
    return {
        "status": "ok" if ok else "degraded",
        "db": db_status,
        "pgvector": vector_status,
        "models_available": models,
        "news": ("finnhub+" if settings.finnhub_api_key else "") + "google_news+gdelt",
        "embedding_model": settings.embedding_model,
        "auth": "clerk" if auth_enabled() else "none",
    }


@app.get("/auth/config", tags=["System"])
async def auth_config():
    """What the frontend needs to sign users in. The publishable key is public by design."""
    if not auth_enabled():
        return {"provider": None, "publishable_key": None}
    return {"provider": "clerk", "publishable_key": settings.clerk_publishable_key}


@app.get("/models", tags=["System"])
async def list_models():
    return {"models": LLMRouter().describe_models(), "routing": settings.routing}


# ============================================================================
# Companies
# ============================================================================

@app.get("/companies", response_model=List[CompanyOut], tags=["Companies"])
async def list_companies(db: AsyncSession = Depends(get_db), user: CurrentUser = Depends(get_current_user)):
    return [_company_out(c, total, ready) for c, total, ready in await crud.list_companies(db, owner_id=user.id)]


@app.post("/companies", response_model=CompanyOut, status_code=201, tags=["Companies"])
async def create_company(body: CompanyCreate, db: AsyncSession = Depends(get_db), user: CurrentUser = Depends(get_current_user)):
    if await crud.get_company_by_name(db, body.name, owner_id=user.id):
        raise HTTPException(status_code=409, detail=f"A company named '{body.name}' already exists")
    company = await crud.create_company(
        db, name=body.name, ticker=body.ticker, description=body.description, owner_id=user.id,
    )
    await db.commit()
    return _company_out(company)


@app.get("/companies/{company_id}", response_model=CompanyOut, tags=["Companies"])
async def get_company(company_id: int, db: AsyncSession = Depends(get_db), user: CurrentUser = Depends(get_current_user)):
    company = await _require_company(db, company_id, user)
    docs = await crud.list_documents(db, company_id)
    return _company_out(company, len(docs), sum(d.status == "ready" for d in docs))


@app.delete("/companies/{company_id}", status_code=204, tags=["Companies"])
async def delete_company(company_id: int, db: AsyncSession = Depends(get_db), user: CurrentUser = Depends(get_current_user)):
    company = await _require_company(db, company_id, user)
    await crud.delete_company(db, company)
    await db.commit()


# ============================================================================
# Documents
# ============================================================================

@app.get("/companies/{company_id}/documents", response_model=List[DocumentOut], tags=["Documents"])
async def list_documents(company_id: int, db: AsyncSession = Depends(get_db), user: CurrentUser = Depends(get_current_user)):
    await _require_company(db, company_id, user)
    return [_document_out(d) for d in await crud.list_documents(db, company_id)]


@app.post("/companies/{company_id}/documents", response_model=DocumentOut, status_code=202, tags=["Documents"])
async def upload_document(
    company_id: int,
    file: UploadFile = File(...),
    title: Optional[str] = Form(None),
    doc_type: str = Form("other"),
    db: AsyncSession = Depends(get_db),
    user: CurrentUser = Depends(get_current_user),
):
    """Accept a PDF/HTML/TXT upload and process it in the background. Poll GET /documents/{id}."""
    await _require_company(db, company_id, user)
    filename = Path(file.filename or "upload").name
    ext = Path(filename).suffix.lower()
    if ext not in SUPPORTED_EXTENSIONS:
        raise HTTPException(status_code=415, detail=f"Unsupported file type '{ext}'. Use one of {sorted(SUPPORTED_EXTENSIONS)}")
    if doc_type not in DOC_TYPES:
        raise HTTPException(status_code=422, detail=f"doc_type must be one of {sorted(DOC_TYPES)}")

    limit = settings.max_upload_mb * 1024 * 1024
    data = bytearray()
    while chunk := await file.read(1024 * 1024):
        data.extend(chunk)
        if len(data) > limit:
            raise HTTPException(status_code=413, detail=f"File exceeds {settings.max_upload_mb} MB limit")
    if not data:
        raise HTTPException(status_code=422, detail="Empty file")

    sha = hashlib.sha256(data).hexdigest()
    existing = await crud.get_document_by_hash(db, company_id, sha)
    if existing:
        if existing.status != "failed":
            raise HTTPException(status_code=409, detail=f"This file was already uploaded as '{existing.title}'")
        await crud.delete_document(db, existing)  # allow retrying a failed upload

    document = await crud.create_document(
        db, company_id=company_id, title=(title or Path(filename).stem)[:300], filename=filename,
        sha256=sha, size_bytes=len(data), doc_type=doc_type, content_type=file.content_type,
    )
    await db.commit()
    schedule_ingestion(document.id, bytes(data), filename, SessionLocal)
    return _document_out(document)


@app.get("/documents/{document_id}", response_model=DocumentOut, tags=["Documents"])
async def get_document(document_id: int, db: AsyncSession = Depends(get_db), user: CurrentUser = Depends(get_current_user)):
    return _document_out(await _require_document(db, document_id, user))


@app.delete("/documents/{document_id}", status_code=204, tags=["Documents"])
async def delete_document(document_id: int, db: AsyncSession = Depends(get_db), user: CurrentUser = Depends(get_current_user)):
    document = await _require_document(db, document_id, user)
    await crud.delete_document(db, document)
    await db.commit()


# ============================================================================
# News & sentiment
# ============================================================================

async def _sentiment_out(db: AsyncSession, company: Company) -> SentimentOut:
    articles = await crud.list_news(db, company.id, limit=settings.news_max_articles)
    snap = news_service.aggregate_sentiment(articles)
    return SentimentOut(
        company_id=company.id, score=snap.score, label=snap.label, article_count=snap.article_count,
        positive=snap.positive, neutral=snap.neutral, negative=snap.negative, daily=snap.daily,
        summary=company.news_summary, refreshed_at=company.news_refreshed_at,
        articles=[NewsArticleOut(
            id=a.id, title=a.title, url=a.url, source=a.source, summary=a.summary, provider=a.provider,
            published_at=a.published_at, sentiment_score=a.sentiment_score, sentiment_label=a.sentiment_label,
            sentiment_rationale=a.sentiment_rationale,
        ) for a in articles],
    )


@app.get("/companies/{company_id}/sentiment", response_model=SentimentOut, tags=["News"])
async def get_sentiment(company_id: int, db: AsyncSession = Depends(get_db), user: CurrentUser = Depends(get_current_user)):
    return await _sentiment_out(db, await _require_company(db, company_id, user))


@app.post("/companies/{company_id}/news/refresh", response_model=RefreshOut, tags=["News"])
async def refresh_news(company_id: int, model: Optional[str] = Query(None), db: AsyncSession = Depends(get_db), user: CurrentUser = Depends(get_current_user)):
    company = await _require_company(db, company_id, user)
    if model and model not in settings.available_models:
        raise HTTPException(status_code=422, detail=f"Model '{model}' is not available")
    router = get_llm_router() if settings.available_models else None  # no LLM: keyword scoring
    try:
        stats = await news_service.refresh_company_news(db, company, router, model)
    except RuntimeError as e:
        raise HTTPException(status_code=502, detail=str(e))
    await db.commit()
    return RefreshOut(**stats, sentiment=await _sentiment_out(db, company))


# ============================================================================
# Query
# ============================================================================

@app.get("/companies/{company_id}/quote", response_model=QuoteOut, tags=["News"])
async def get_quote(company_id: int, db: AsyncSession = Depends(get_db), user: CurrentUser = Depends(get_current_user)):
    """Latest stock price for the company's ticker (Finnhub; fetched on request, cached ~30 s)."""
    company = await _require_company(db, company_id, user)
    if not company.ticker:
        raise HTTPException(status_code=404, detail=f"{company.name} has no ticker, so there is no stock price.")
    try:
        quote = await quote_service.get_quote(company.ticker)
    except quote_service.QuoteError as e:
        raise HTTPException(status_code=e.status, detail=str(e))
    return QuoteOut(**quote.to_dict())


@app.post("/query", response_model=QueryResponse, tags=["Query"])
async def query_endpoint(request: QueryRequest, db: AsyncSession = Depends(get_db), user: CurrentUser = Depends(get_current_user)):
    company = await _require_company(db, request.company_id, user)
    available = settings.available_models
    if not available:
        raise HTTPException(status_code=503, detail="No LLM is configured. Set an API key or ENABLE_OLLAMA=true.")
    if request.model and request.model not in available:
        raise HTTPException(status_code=422, detail=f"Model '{request.model}' is not available. Available: {available}")

    docs = await crud.list_documents(db, company.id)
    if not any(d.status == "ready" for d in docs):
        detail = "is still processing" if any(d.status in ("queued", "processing") for d in docs) else "has no processed documents"
        raise HTTPException(status_code=409, detail=f"{company.name} {detail}. Upload a document and wait for it to finish.")

    result = await run_agent_pipeline(
        query=request.query_text, session_id=user.session(request.session_id), model_override=request.model,
        company_id=company.id, company_name=company.name, owner_id=user.id, db=db,
        retriever=get_retriever(), db_session_factory=SessionLocal, llm_router=get_llm_router(),
    )
    chunks = {c.id: c for c in await crud.get_chunks_by_ids(db, [c["chunk_id"] for c in result["citations"]])}
    citations = []
    for c in result["citations"]:
        chunk = chunks.get(c["chunk_id"])
        if chunk is None:
            continue
        citations.append(CitationOut(
            source_id=c.get("source_id"), chunk_id=chunk.id, chunk_text=chunk.chunk_text,
            relevance_score=c.get("relevance_score", 0.0),
            document_title=chunk.document.title if chunk.document else None,
            page_number=chunk.page_number, section_label=chunk.section_label,
        ))
    response = ModelResponse(
        model=result.get("model") or "unknown", models_used=result.get("models_used") or {},
        mode=result.get("mode", "qa"), response_text=result["response_text"],
        confidence_score=result["confidence_score"], refusal_flag=result["refusal_flag"],
        refusal_reason=result["refusal_reason"], repair_count=result["repair_count"],
        citations=citations, agent_trace=result["agent_trace"], latency_ms=result["latency_ms"],
    )
    return QueryResponse(results=[response])


# ============================================================================
# Session history & logs
# ============================================================================

@app.get("/history", response_model=HistoryResponse, tags=["Session"])
async def get_history(session_id: str = Query(..., min_length=1, max_length=100), db: AsyncSession = Depends(get_db), user: CurrentUser = Depends(get_current_user)):
    history = await crud.get_session_history(db, user.session(session_id))
    return HistoryResponse(session_id=session_id, turns=[
        HistoryTurn(
            query_id=q.id, query_text=q.query_text, timestamp=q.timestamp.isoformat(), model_used=r.model_used,
            response_text=r.response_text, confidence_score=r.confidence_score,
            refusal_flag=r.refusal_flag, repair_count=r.repair_count,
        ) for q, r in history
    ])


def _unscoped(session_id: str, user: CurrentUser) -> str:
    """Show users their session ids as they chose them, without the user prefix."""
    prefix = user.session("")
    return session_id[len(prefix):] if user.id and session_id.startswith(prefix) else session_id


@app.get("/logs", response_model=LogsResponse, tags=["Logging"])
async def get_logs(
    session_id: Optional[str] = Query(None),
    query_id: Optional[int] = Query(None),
    limit: int = Query(100, ge=1, le=1000),
    db: AsyncSession = Depends(get_db),
    user: CurrentUser = Depends(get_current_user),
):
    logs = await crud.get_logs(
        db=db, session_id=user.session(session_id) if session_id else None, query_id=query_id, limit=limit,
        session_prefix=user.session("") if user.id else None,
    )
    return LogsResponse(logs=[
        LogEntry(log_id=l.id, session_id=_unscoped(l.session_id, user), query_id=l.query_id,
                 timestamp=l.created_at.isoformat(), log_json=l.log_json)
        for l in logs
    ])


# ============================================================================
# Saved answers
# ============================================================================

def _saved_out(saved) -> SavedAnswerOut:
    return SavedAnswerOut(
        id=saved.id, company_id=saved.company_id, question=saved.question,
        answer=saved.answer, asked_at=saved.asked_at, created_at=saved.created_at,
    )


@app.get("/companies/{company_id}/saved", response_model=List[SavedAnswerOut], tags=["Saved answers"])
async def list_saved_answers(company_id: int, db: AsyncSession = Depends(get_db), user: CurrentUser = Depends(get_current_user)):
    await _require_company(db, company_id, user)
    return [_saved_out(s) for s in await crud.list_saved_answers(db, company_id)]


@app.post("/companies/{company_id}/saved", response_model=SavedAnswerOut, status_code=201, tags=["Saved answers"])
async def save_answer(company_id: int, body: SavedAnswerCreate, db: AsyncSession = Depends(get_db), user: CurrentUser = Depends(get_current_user)):
    await _require_company(db, company_id, user)
    saved = await crud.create_saved_answer(
        db, company_id=company_id, question=body.question.strip(),
        answer=body.answer.model_dump(), asked_at=body.asked_at, owner_id=user.id,
    )
    await db.commit()
    return _saved_out(saved)


@app.delete("/saved/{saved_id}", status_code=204, tags=["Saved answers"])
async def delete_saved_answer(saved_id: int, db: AsyncSession = Depends(get_db), user: CurrentUser = Depends(get_current_user)):
    saved = await crud.get_saved_answer(db, saved_id)
    if saved is None or (await crud.get_company(db, saved.company_id)).owner_id != user.id:
        raise HTTPException(status_code=404, detail="Saved answer not found")
    await crud.delete_saved_answer(db, saved)
    await db.commit()

