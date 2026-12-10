"""
SQLAlchemy ORM models for FinDoc Intelligence.

Tables:
- companies:        companies the user is researching (user-created)
- documents:        uploaded files (S-1, 10-K, annual reports, ...) with ingestion status
- chunks:           text segments of a document, with an embedding vector
- news_articles:    news about a company, with LLM-scored sentiment
- queries/responses/citations: Q&A history and grounding
- memory_summaries: per-session conversational memory
- logs:             structured agent execution traces
- saved_answers:    answers the user chose to keep, stored as self-contained snapshots

`owner_id` columns are reserved for multi-user support; the app is single-user for now.
"""

from sqlalchemy import (
    JSON,
    Boolean,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
from sqlalchemy.types import TypeDecorator

from app.config import settings
from app.database import Base


EMBEDDING_DIM = settings.embedding_dim if settings else 384


class EmbeddingVector(TypeDecorator):
    """pgvector `vector(n)` on PostgreSQL; JSON list elsewhere (SQLite tests)."""

    impl = JSON
    cache_ok = True

    def __init__(self, dim: int = EMBEDDING_DIM):
        super().__init__()
        self.dim = dim

    def load_dialect_impl(self, dialect):
        if dialect.name == "postgresql":
            from pgvector.sqlalchemy import Vector
            return dialect.type_descriptor(Vector(self.dim))
        return dialect.type_descriptor(JSON())

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        return [float(x) for x in value]

    def process_result_value(self, value, dialect):
        if value is None:
            return None
        return [float(x) for x in value]


class Company(Base):
    __tablename__ = "companies"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, nullable=False)
    ticker = Column(String, nullable=True, index=True)
    description = Column(Text, nullable=True)
    owner_id = Column(String, nullable=True, index=True)
    news_summary = Column(Text, nullable=True)        # LLM-written themes from recent news
    news_refreshed_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    documents = relationship("Document", back_populates="company", cascade="all, delete-orphan", passive_deletes=True)
    news_articles = relationship("NewsArticle", back_populates="company", cascade="all, delete-orphan", passive_deletes=True)
    saved_answers = relationship("SavedAnswer", back_populates="company", cascade="all, delete-orphan", passive_deletes=True)

    __table_args__ = (UniqueConstraint("owner_id", "name", name="uq_company_owner_name"),)


class Document(Base):
    """An uploaded file. `status`: queued -> processing -> ready | failed."""

    __tablename__ = "documents"

    id = Column(Integer, primary_key=True, index=True)
    company_id = Column(Integer, ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True)
    title = Column(String, nullable=False)
    doc_type = Column(String, nullable=False, default="other")  # S-1, 10-K, 10-Q, annual_report, other
    filename = Column(String, nullable=False)
    content_type = Column(String, nullable=True)
    sha256 = Column(String(64), nullable=False)
    size_bytes = Column(Integer, nullable=False, default=0)
    status = Column(String, nullable=False, default="queued", index=True)
    progress = Column(Float, nullable=False, default=0.0)
    error = Column(Text, nullable=True)
    page_count = Column(Integer, nullable=True)
    chunk_count = Column(Integer, nullable=False, default=0)
    metadata_json = Column(JSON, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    company = relationship("Company", back_populates="documents")
    chunks = relationship("Chunk", back_populates="document", cascade="all, delete-orphan", passive_deletes=True)

    __table_args__ = (UniqueConstraint("company_id", "sha256", name="uq_document_company_sha"),)


class Chunk(Base):
    __tablename__ = "chunks"

    id = Column(Integer, primary_key=True, index=True)
    document_id = Column(Integer, ForeignKey("documents.id", ondelete="CASCADE"), nullable=False, index=True)
    company_id = Column(Integer, ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True)
    chunk_text = Column(Text, nullable=False)
    section_label = Column(String, nullable=True)
    chunk_index = Column(Integer, nullable=False)
    page_number = Column(Integer, nullable=True)
    embedding = Column(EmbeddingVector(), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    document = relationship("Document", back_populates="chunks")
    citations = relationship("Citation", back_populates="chunk")


class NewsArticle(Base):
    __tablename__ = "news_articles"

    id = Column(Integer, primary_key=True, index=True)
    company_id = Column(Integer, ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True)
    url = Column(String, nullable=False)
    title = Column(String, nullable=False)
    source = Column(String, nullable=True)
    summary = Column(Text, nullable=True)
    provider = Column(String, nullable=False)  # finnhub | gdelt
    published_at = Column(DateTime(timezone=True), nullable=True, index=True)
    sentiment_score = Column(Float, nullable=True)   # -1 (very negative) .. +1 (very positive)
    sentiment_label = Column(String, nullable=True)  # negative | neutral | positive
    sentiment_rationale = Column(Text, nullable=True)
    fetched_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    company = relationship("Company", back_populates="news_articles")

    __table_args__ = (UniqueConstraint("company_id", "url", name="uq_news_company_url"),)


class Query(Base):
    __tablename__ = "queries"

    id = Column(Integer, primary_key=True, index=True)
    session_id = Column(String, nullable=False, index=True)
    company_id = Column(Integer, ForeignKey("companies.id", ondelete="SET NULL"), nullable=True, index=True)
    query_text = Column(Text, nullable=False)
    timestamp = Column(DateTime(timezone=True), server_default=func.now(), nullable=False, index=True)
    model_used = Column(String, nullable=False)

    responses = relationship("Response", back_populates="query", cascade="all, delete-orphan")
    logs = relationship("Log", back_populates="query", cascade="all, delete-orphan")


class Response(Base):
    __tablename__ = "responses"

    id = Column(Integer, primary_key=True, index=True)
    query_id = Column(Integer, ForeignKey("queries.id", ondelete="CASCADE"), nullable=False, index=True)
    response_text = Column(Text, nullable=False)
    model_used = Column(String, nullable=False)
    confidence_score = Column(Float, nullable=False)
    refusal_flag = Column(Boolean, nullable=False, default=False)
    refusal_reason = Column(String, nullable=True)
    repair_count = Column(Integer, nullable=False, default=0)
    latency_ms = Column(Integer, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    query = relationship("Query", back_populates="responses")
    citations = relationship("Citation", back_populates="response", cascade="all, delete-orphan")


class Citation(Base):
    __tablename__ = "citations"

    id = Column(Integer, primary_key=True, index=True)
    response_id = Column(Integer, ForeignKey("responses.id", ondelete="CASCADE"), nullable=False, index=True)
    chunk_id = Column(Integer, ForeignKey("chunks.id", ondelete="CASCADE"), nullable=False, index=True)
    relevance_score = Column(Float, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    response = relationship("Response", back_populates="citations")
    chunk = relationship("Chunk", back_populates="citations")


class MemorySummary(Base):
    """Raw turns (turn_range_start == turn_range_end) and compressed multi-turn summaries."""

    __tablename__ = "memory_summaries"

    id = Column(Integer, primary_key=True, index=True)
    session_id = Column(String, nullable=False, index=True)
    turn_range_start = Column(Integer, nullable=False)
    turn_range_end = Column(Integer, nullable=False)
    summary_text = Column(Text, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False, index=True)


class Log(Base):
    __tablename__ = "logs"

    id = Column(Integer, primary_key=True, index=True)
    session_id = Column(String, nullable=False, index=True)
    query_id = Column(Integer, ForeignKey("queries.id", ondelete="CASCADE"), nullable=False, index=True)
    log_json = Column(JSON, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False, index=True)

    query = relationship("Query", back_populates="logs")


class SavedAnswer(Base):
    """An answer the user saved for later reference.

    `answer` is a full snapshot of the API answer (text, citations with their passage
    text, trace, models used), so it stays readable even if the cited document is
    later deleted or the conversation history is pruned.
    """

    __tablename__ = "saved_answers"

    id = Column(Integer, primary_key=True, index=True)
    company_id = Column(Integer, ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True)
    owner_id = Column(String, nullable=True, index=True)
    question = Column(Text, nullable=False)
    answer = Column(JSON, nullable=False)
    asked_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False, index=True)

    company = relationship("Company", back_populates="saved_answers")
