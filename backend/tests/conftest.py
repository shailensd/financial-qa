"""
Shared test setup.

Environment variables are set *before* app modules are imported so tests never
pick up real API keys from a developer's .env file and never call real LLMs,
news APIs or embedding models.
"""

import hashlib
import math
import os
import re
from typing import Callable, Dict, List, Optional

_TEST_ENV = {
    "DATABASE_URL": "sqlite+aiosqlite:///:memory:",
    "LLM_MODELS": "fast=groq/test-fast,smart=gemini/test-smart,local=ollama/test-local",
    "FAST_MODELS": "fast,smart",
    "SMART_MODELS": "smart,fast",
    "GROQ_API_KEY": "test-groq-key",
    "GEMINI_API_KEY": "test-gemini-key",
    "OPENAI_API_KEY": "",
    "ANTHROPIC_API_KEY": "",
    "FINNHUB_API_KEY": "",
    "CLERK_PUBLISHABLE_KEY": "",  # sign-in off unless a test turns it on
    "VITE_CLERK_PUBLISHABLE_KEY": "",
    "CLERK_AUTHORIZED_PARTIES": "",
    "ENABLE_OLLAMA": "false",
    "EMBEDDING_MODEL": "local/test-embedder",
    "EMBEDDING_DIM": "64",
    "CHUNK_SIZE": "60",
    "CHUNK_OVERLAP": "10",
}
os.environ.update(_TEST_ENV)

import pytest  # noqa: E402
import pytest_asyncio  # noqa: E402
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine  # noqa: E402
from sqlalchemy.pool import StaticPool  # noqa: E402


# ----------------------------------------------------------------------------
# Fakes
# ----------------------------------------------------------------------------

class FakeEmbedder:
    """Deterministic bag-of-words hashing embedder: similar text -> similar vectors."""

    dim = 64
    model = "local/fake"
    is_local = True

    def embed(self, texts: List[str]) -> List[List[float]]:
        out = []
        for text in texts:
            vec = [0.0] * self.dim
            for tok in re.findall(r"[a-z0-9]+", text.lower()):
                h = int(hashlib.md5(tok.encode()).hexdigest(), 16)
                vec[h % self.dim] += 1.0
            norm = math.sqrt(sum(v * v for v in vec)) or 1.0
            out.append([v / norm for v in vec])
        return out

    def embed_query(self, text: str) -> List[float]:
        return self.embed([text])[0]


class FakeLLM:
    """
    Scripted LLM router. `responder(messages, model, call_index)` returns the reply;
    alternatively pass a list of replies consumed in order.
    """

    def __init__(self, replies: Optional[List[str]] = None, responder: Optional[Callable] = None):
        self.replies = list(replies or [])
        self.responder = responder
        self.calls: List[Dict] = []

    def complete(self, model, messages, **kwargs):
        self.calls.append({"model": model, "messages": messages, **kwargs})
        if self.responder:
            return self.responder(messages, model, len(self.calls) - 1)
        if not self.replies:
            raise AssertionError("FakeLLM ran out of scripted replies")
        return self.replies.pop(0)

    async def acomplete(self, model, messages, **kwargs):
        return self.complete(model, messages, **kwargs)

    async def acomplete_routed(self, task, messages, *, override=None, **kwargs):
        """Mimics LLMRouter routing: reports the alias the test env's tiers would pick."""
        alias = override or ("smart" if task in ("calc", "answer") else "fast")
        return self.complete(alias, messages, task=task, **kwargs), alias


# ----------------------------------------------------------------------------
# Database
# ----------------------------------------------------------------------------

@pytest_asyncio.fixture
async def session_factory():
    from sqlalchemy import event

    import app.models  # noqa: F401  (register tables)
    from app.database import Base

    engine = create_async_engine(
        "sqlite+aiosqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool,
    )

    @event.listens_for(engine.sync_engine, "connect")
    def _fk(dbapi_connection, _):
        cur = dbapi_connection.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.close()

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False, autoflush=False)
    yield factory
    await engine.dispose()


@pytest_asyncio.fixture
async def db(session_factory):
    async with session_factory() as session:
        yield session


@pytest.fixture
def fake_embedder():
    return FakeEmbedder()


@pytest.fixture
def retriever(session_factory, fake_embedder):
    from app.ml.hybrid_retrieval import HybridRetriever

    return HybridRetriever(db_session_factory=session_factory, embedder=fake_embedder)


SAMPLE_FILING = """ACME ROBOTICS, INC.
PROSPECTUS SUMMARY
Acme Robotics builds warehouse automation robots for logistics customers in North America and Europe.
We sell robots through multi-year subscription contracts and recognize revenue ratably over the term.

THE OFFERING
We are offering 12,500,000 shares of Class A common stock. The assumed initial public offering price is $18.00 per share.
We estimate net proceeds of approximately $205.3 million after underwriting discounts and commissions.

RISK FACTORS
We have a history of losses and may not achieve profitability. Our net loss was $84.2 million in 2024 and $61.7 million in 2023.
A small number of customers account for a large share of revenue. Our largest customer represented 31% of revenue in 2024.
Supply chain disruptions for semiconductors could delay robot deliveries.

USE OF PROCEEDS
We intend to use the net proceeds for research and development, expansion of our European sales team, and general corporate purposes.

MANAGEMENT'S DISCUSSION AND ANALYSIS
Total revenue was $142.6 million in 2024 compared to $98.4 million in 2023. Gross margin improved to 38% in 2024 from 33% in 2023.
Cash and cash equivalents were $57.9 million as of December 31, 2024. Net cash used in operating activities was $70.1 million in 2024.
"""


async def make_company_with_document(session_factory, embedder, name="Acme Robotics", ticker="ACME", text=SAMPLE_FILING):
    """Create a company and ingest `text` synchronously. Returns (company_id, document_id)."""
    from app import crud
    from app.services.ingestion import ingest_document

    data = text.encode()
    async with session_factory() as db:
        company = await crud.create_company(db, name=name, ticker=ticker)
        doc = await crud.create_document(
            db, company_id=company.id, title=f"{name} S-1", filename="s1.txt",
            sha256=hashlib.sha256(data).hexdigest(), size_bytes=len(data), doc_type="S-1",
        )
        await db.commit()
        company_id, doc_id = company.id, doc.id
    await ingest_document(doc_id, data, "s1.txt", session_factory, embedder=embedder)
    return company_id, doc_id
