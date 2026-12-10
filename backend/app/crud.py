"""
CRUD operations for FinDoc Intelligence.

All functions use joinedload to prevent N+1 query issues when accessing
foreign key relationships.
"""

from typing import List, Optional
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import case, desc, func, select, update
from sqlalchemy.orm import joinedload

from app.models import (
    Company,
    NewsArticle,
    Document,
    Chunk,
    Query,
    Response,
    Citation,
    MemorySummary,
    Log,
    SavedAnswer,
)


# ============================================================================
# Company Operations
# ============================================================================

async def create_company(
    db: AsyncSession,
    name: str,
    ticker: Optional[str] = None,
    description: Optional[str] = None,
    owner_id: Optional[str] = None,
) -> Company:
    company = Company(
        name=name.strip(),
        ticker=(ticker or "").strip().upper() or None,
        description=description,
        owner_id=owner_id,
    )
    db.add(company)
    await db.flush()
    await db.refresh(company)
    return company


async def get_company(db: AsyncSession, company_id: int) -> Optional[Company]:
    return await db.get(Company, company_id)


async def get_company_by_name(db: AsyncSession, name: str, owner_id: Optional[str] = None) -> Optional[Company]:
    stmt = select(Company).where(func.lower(Company.name) == name.strip().lower())
    stmt = stmt.where(Company.owner_id.is_(None) if owner_id is None else Company.owner_id == owner_id)
    return (await db.execute(stmt)).scalars().first()


async def list_companies(db: AsyncSession, owner_id: Optional[str] = None) -> List[tuple]:
    """Companies with document counts: list of (Company, total_docs, ready_docs)."""
    ready = func.sum(case((Document.status == "ready", 1), else_=0))
    stmt = (
        select(Company, func.count(Document.id), func.coalesce(ready, 0))
        .outerjoin(Document, Document.company_id == Company.id)
        .group_by(Company.id)
        .order_by(Company.name)
    )
    stmt = stmt.where(Company.owner_id.is_(None) if owner_id is None else Company.owner_id == owner_id)
    return [tuple(row) for row in (await db.execute(stmt)).all()]


async def delete_company(db: AsyncSession, company: Company) -> None:
    await db.delete(company)
    await db.flush()


# ============================================================================
# Document Operations
# ============================================================================

async def create_document(
    db: AsyncSession,
    company_id: int,
    title: str,
    filename: str,
    sha256: str,
    size_bytes: int,
    doc_type: str = "other",
    content_type: Optional[str] = None,
    metadata_json: Optional[dict] = None,
) -> Document:
    document = Document(
        company_id=company_id,
        title=title,
        doc_type=doc_type,
        filename=filename,
        content_type=content_type,
        sha256=sha256,
        size_bytes=size_bytes,
        status="queued",
        progress=0.0,
        chunk_count=0,
        metadata_json=metadata_json or {},
    )
    db.add(document)
    await db.flush()
    await db.refresh(document)
    return document


async def get_document(db: AsyncSession, document_id: int) -> Optional[Document]:
    return await db.get(Document, document_id)


async def get_document_by_hash(db: AsyncSession, company_id: int, sha256: str) -> Optional[Document]:
    stmt = select(Document).where(Document.company_id == company_id, Document.sha256 == sha256)
    return (await db.execute(stmt)).scalars().first()


async def list_documents(db: AsyncSession, company_id: int) -> List[Document]:
    stmt = select(Document).where(Document.company_id == company_id).order_by(desc(Document.created_at), desc(Document.id))
    return list((await db.execute(stmt)).scalars().all())


async def update_document_status(
    db: AsyncSession,
    document_id: int,
    *,
    status: Optional[str] = None,
    progress: Optional[float] = None,
    error: Optional[str] = None,
    page_count: Optional[int] = None,
    chunk_count: Optional[int] = None,
) -> None:
    values = {
        k: v for k, v in {
            "status": status, "progress": progress, "error": error,
            "page_count": page_count, "chunk_count": chunk_count,
        }.items() if v is not None
    }
    if values:
        await db.execute(update(Document).where(Document.id == document_id).values(**values))


async def delete_document(db: AsyncSession, document: Document) -> None:
    await db.delete(document)
    await db.flush()


# ============================================================================
# Chunk Operations
# ============================================================================

async def create_chunk(
    db: AsyncSession,
    document_id: int,
    company_id: int,
    chunk_text: str,
    chunk_index: int,
    section_label: Optional[str] = None,
    page_number: Optional[int] = None,
    embedding: Optional[List[float]] = None,
) -> Chunk:
    chunk = Chunk(
        document_id=document_id,
        company_id=company_id,
        chunk_text=chunk_text,
        chunk_index=chunk_index,
        section_label=section_label,
        page_number=page_number,
        embedding=embedding,
    )
    db.add(chunk)
    await db.flush()
    return chunk


async def add_chunks(db: AsyncSession, chunks: List[Chunk]) -> None:
    db.add_all(chunks)
    await db.flush()


async def get_chunks_by_ids(db: AsyncSession, chunk_ids: List[int]) -> List[Chunk]:
    if not chunk_ids:
        return []
    stmt = select(Chunk).options(joinedload(Chunk.document)).where(Chunk.id.in_(chunk_ids))
    return list((await db.execute(stmt)).unique().scalars().all())


# ============================================================================
# News Operations
# ============================================================================

async def upsert_news_article(db: AsyncSession, company_id: int, **fields) -> tuple[NewsArticle, bool]:
    """Insert an article unless (company_id, url) exists. Returns (article, created)."""
    stmt = select(NewsArticle).where(NewsArticle.company_id == company_id, NewsArticle.url == fields["url"])
    existing = (await db.execute(stmt)).scalars().first()
    if existing:
        return existing, False
    article = NewsArticle(company_id=company_id, **fields)
    db.add(article)
    await db.flush()
    return article, True


async def list_news(db: AsyncSession, company_id: int, limit: int = 50) -> List[NewsArticle]:
    stmt = (
        select(NewsArticle)
        .where(NewsArticle.company_id == company_id)
        .order_by(desc(NewsArticle.published_at), desc(NewsArticle.id))
        .limit(limit)
    )
    return list((await db.execute(stmt)).scalars().all())


# ============================================================================
# Query Operations
# ============================================================================

async def create_query(
    db: AsyncSession,
    session_id: str,
    query_text: str,
    model_used: str,
    company_id: Optional[int] = None,
) -> Query:
    """
    Create a new query record.
    
    Args:
        db: Database session
        session_id: Session identifier
        query_text: User's query text
        model_used: Model used for this query
    
    Returns:
        Created Query instance
    """
    query = Query(
        session_id=session_id,
        query_text=query_text,
        model_used=model_used,
        company_id=company_id,
    )
    db.add(query)
    await db.flush()
    await db.refresh(query)
    return query


# ============================================================================
# Response Operations
# ============================================================================

async def create_response(
    db: AsyncSession,
    query_id: int,
    response_text: str,
    model_used: str,
    confidence_score: float,
    latency_ms: int,
    refusal_flag: bool = False,
    refusal_reason: Optional[str] = None,
    repair_count: int = 0,
) -> Response:
    """
    Create a new response record.
    
    Args:
        db: Database session
        query_id: Foreign key to queries table
        response_text: Generated response text
        model_used: Model used for generation
        confidence_score: Confidence score (0.0-1.0)
        latency_ms: Response latency in milliseconds
        refusal_flag: Whether the query was refused
        refusal_reason: Reason for refusal if applicable
        repair_count: Number of repair iterations
    
    Returns:
        Created Response instance with query relationship loaded
    """
    response = Response(
        query_id=query_id,
        response_text=response_text,
        model_used=model_used,
        confidence_score=confidence_score,
        latency_ms=latency_ms,
        refusal_flag=refusal_flag,
        refusal_reason=refusal_reason,
        repair_count=repair_count,
    )
    db.add(response)
    await db.flush()
    await db.refresh(response, ["query"])
    return response


# ============================================================================
# Citation Operations
# ============================================================================

async def create_citation(
    db: AsyncSession,
    response_id: int,
    chunk_id: int,
    relevance_score: float,
) -> Citation:
    """
    Create a new citation record.
    
    Args:
        db: Database session
        response_id: Foreign key to responses table
        chunk_id: Foreign key to chunks table
        relevance_score: Relevance score for this citation
    
    Returns:
        Created Citation instance with response and chunk relationships loaded
    """
    citation = Citation(
        response_id=response_id,
        chunk_id=chunk_id,
        relevance_score=relevance_score,
    )
    db.add(citation)
    await db.flush()
    await db.refresh(citation, ["response", "chunk"])
    return citation


# ============================================================================
# Memory Operations
# ============================================================================

async def write_memory(
    db: AsyncSession,
    session_id: str,
    turn_range_start: int,
    turn_range_end: int,
    summary_text: str,
) -> MemorySummary:
    """
    Write a memory summary entry.
    
    Args:
        db: Database session
        session_id: Session identifier
        turn_range_start: Starting turn number
        turn_range_end: Ending turn number
        summary_text: Summary text content
    
    Returns:
        Created MemorySummary instance
    """
    memory = MemorySummary(
        session_id=session_id,
        turn_range_start=turn_range_start,
        turn_range_end=turn_range_end,
        summary_text=summary_text,
    )
    db.add(memory)
    await db.flush()
    await db.refresh(memory)
    return memory


async def get_recent_memory(
    db: AsyncSession,
    session_id: str,
    limit: int = 1,
) -> List[MemorySummary]:
    """
    Get the most recent memory summaries for a session.
    
    Args:
        db: Database session
        session_id: Session identifier
        limit: Number of recent summaries to retrieve
    
    Returns:
        List of MemorySummary instances ordered by id descending (most recent first)
    """
    stmt = (
        select(MemorySummary)
        .where(MemorySummary.session_id == session_id)
        .order_by(desc(MemorySummary.id))  # Use id for deterministic ordering
        .limit(limit)
    )
    result = await db.execute(stmt)
    return list(result.scalars().all())


async def get_raw_turns(
    db: AsyncSession,
    session_id: str,
    limit: int = 2,
) -> List[tuple[Query, Response]]:
    """
    Get the most recent raw query-response turns for a session.
    
    Args:
        db: Database session
        session_id: Session identifier
        limit: Number of recent turns to retrieve
    
    Returns:
        List of (Query, Response) tuples ordered by query id descending (most recent first)
    """
    stmt = (
        select(Query, Response)
        .join(Response, Query.id == Response.query_id)
        .where(Query.session_id == session_id)
        .order_by(desc(Query.id))  # Use id for deterministic ordering
        .limit(limit)
    )
    result = await db.execute(stmt)
    return list(result.all())


async def get_session_history(
    db: AsyncSession,
    session_id: str,
) -> List[tuple[Query, Response]]:
    """
    Get complete session history with all queries and responses.
    
    Uses joinedload to prevent N+1 queries when accessing relationships.
    
    Args:
        db: Database session
        session_id: Session identifier
    
    Returns:
        List of (Query, Response) tuples ordered by timestamp ascending
    """
    stmt = (
        select(Query)
        .options(joinedload(Query.responses))
        .where(Query.session_id == session_id)
        .order_by(Query.timestamp)
    )
    result = await db.execute(stmt)
    queries = result.unique().scalars().all()
    
    # Flatten to (Query, Response) tuples
    history = []
    for query in queries:
        for response in query.responses:
            history.append((query, response))
    
    return history


# ============================================================================
# Log Operations
# ============================================================================

async def create_log(
    db: AsyncSession,
    session_id: str,
    query_id: int,
    log_json: dict,
) -> Log:
    """
    Create a new structured log entry.
    
    Args:
        db: Database session
        session_id: Session identifier
        query_id: Foreign key to queries table
        log_json: Structured log data as dictionary
    
    Returns:
        Created Log instance with query relationship loaded
    """
    log = Log(
        session_id=session_id,
        query_id=query_id,
        log_json=log_json,
    )
    db.add(log)
    await db.flush()
    await db.refresh(log, ["query"])
    return log


async def get_logs(
    db: AsyncSession,
    session_id: Optional[str] = None,
    query_id: Optional[int] = None,
    limit: int = 100,
    session_prefix: Optional[str] = None,
) -> List[Log]:
    """
    Retrieve structured logs with optional filtering.
    
    Uses joinedload to prevent N+1 queries when accessing query relationship.
    
    Args:
        db: Database session
        session_id: Optional session filter
        query_id: Optional query filter
        limit: Maximum number of logs to retrieve
    
    Returns:
        List of Log instances ordered by created_at descending
    """
    stmt = select(Log).options(joinedload(Log.query))
    
    if session_id:
        stmt = stmt.where(Log.session_id == session_id)
    if query_id:
        stmt = stmt.where(Log.query_id == query_id)
    if session_prefix:
        # Signed-in users only see logs of their own (namespaced) sessions.
        stmt = stmt.where(Log.session_id.startswith(session_prefix, autoescape=True))
    
    stmt = stmt.order_by(desc(Log.created_at)).limit(limit)
    
    result = await db.execute(stmt)
    return list(result.unique().scalars().all())


async def count_raw_turns(db: AsyncSession, session_id: str) -> int:
    """Number of single-turn memory entries written for a session."""
    stmt = select(func.count(MemorySummary.id)).where(
        MemorySummary.session_id == session_id,
        MemorySummary.turn_range_start == MemorySummary.turn_range_end,
    )
    return int((await db.execute(stmt)).scalar() or 0)


# ============================================================================
# Saved Answers
# ============================================================================

async def create_saved_answer(
    db: AsyncSession, company_id: int, question: str, answer: dict, asked_at=None, owner_id: Optional[str] = None,
) -> SavedAnswer:
    saved = SavedAnswer(company_id=company_id, question=question, answer=answer, asked_at=asked_at, owner_id=owner_id)
    db.add(saved)
    await db.flush()
    await db.refresh(saved)
    return saved


async def list_saved_answers(db: AsyncSession, company_id: int) -> List[SavedAnswer]:
    stmt = (
        select(SavedAnswer)
        .where(SavedAnswer.company_id == company_id)
        .order_by(desc(SavedAnswer.created_at), desc(SavedAnswer.id))
    )
    return list((await db.execute(stmt)).scalars().all())


async def get_saved_answer(db: AsyncSession, saved_id: int) -> Optional[SavedAnswer]:
    return await db.get(SavedAnswer, saved_id)


async def delete_saved_answer(db: AsyncSession, saved: SavedAnswer) -> None:
    await db.delete(saved)
    await db.flush()
