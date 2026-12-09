"""
Company-scoped hybrid retrieval.

1. Dense:  cosine similarity over chunk embeddings (pgvector `<=>` on Postgres)
2. Sparse: Postgres full-text search (`ts_rank_cd` over an OR-query of the terms)
3. Fusion: Reciprocal Rank Fusion (RRF)

On SQLite (tests / quick local runs) both legs are computed in Python
(cosine + BM25) over the company's chunks, so behaviour stays the same.
Every search is filtered to one company, so uploads from different companies
never leak into each other's answers.
"""

import asyncio
import logging
import math
import re
from dataclasses import dataclass
from typing import Callable, Dict, List, Optional

from sqlalchemy import Float, func, literal, select

from app.ml.embeddings import Embedder, get_embedder
from app.models import Chunk, Document


logger = logging.getLogger(__name__)

RRF_K = 60
# Plain alphanumeric tokens only: they are joined into a to_tsquery string, so no
# punctuation may reach it.
_TOKEN_RE = re.compile(r"[a-z0-9]+")
_STOPWORDS = {
    "a", "an", "the", "of", "in", "on", "for", "to", "and", "or", "is", "are", "was", "were",
    "what", "which", "who", "how", "did", "does", "do", "its", "it", "their", "by", "with",
    "as", "at", "from", "be", "this", "that", "about", "much", "many", "company", "s",
}


@dataclass
class ScoredChunk:
    chunk_id: int
    chunk_text: str
    score: float
    section_label: Optional[str] = None
    page_number: Optional[int] = None
    document_id: Optional[int] = None
    document_title: Optional[str] = None


def tokenize(text: str) -> List[str]:
    return [t for t in _TOKEN_RE.findall(text.lower()) if t not in _STOPWORDS]


def reciprocal_rank_fusion(ranked_lists: List[List[int]], k: int = RRF_K) -> Dict[int, float]:
    scores: Dict[int, float] = {}
    for ranked in ranked_lists:
        for rank, chunk_id in enumerate(ranked, start=1):
            scores[chunk_id] = scores.get(chunk_id, 0.0) + 1.0 / (k + rank)
    return scores


class HybridRetriever:
    def __init__(self, db_session_factory: Callable, embedder: Optional[Embedder] = None):
        self.db_session_factory = db_session_factory
        self._embedder = embedder

    @property
    def embedder(self) -> Embedder:
        if self._embedder is None:
            self._embedder = get_embedder()
        return self._embedder

    async def retrieve(self, query: str, company_id: int, top_k: int = 8) -> List[ScoredChunk]:
        """Hybrid search within one company's ready documents."""
        if not query.strip():
            return []
        query_vec = await asyncio.to_thread(self.embedder.embed_query, query)
        candidates = max(top_k * 4, 20)

        async with self.db_session_factory() as db:
            if db.bind.dialect.name == "postgresql":
                dense = await self._dense_pg(db, query_vec, company_id, candidates)
                sparse = await self._sparse_pg(db, query, company_id, candidates)
            else:
                dense, sparse = await self._python_search(db, query, query_vec, company_id, candidates)

            fused = reciprocal_rank_fusion([dense, sparse])
            if not fused:
                return []
            top_ids = sorted(fused, key=fused.get, reverse=True)[:top_k]
            rows = (await db.execute(
                select(Chunk, Document.title)
                .join(Document, Document.id == Chunk.document_id)
                .where(Chunk.id.in_(top_ids))
            )).all()

        by_id = {chunk.id: (chunk, title) for chunk, title in rows}
        return [
            ScoredChunk(
                chunk_id=cid,
                chunk_text=by_id[cid][0].chunk_text,
                score=fused[cid],
                section_label=by_id[cid][0].section_label,
                page_number=by_id[cid][0].page_number,
                document_id=by_id[cid][0].document_id,
                document_title=by_id[cid][1],
            )
            for cid in top_ids if cid in by_id
        ]

    # --- Postgres -----------------------------------------------------------

    @staticmethod
    def _ready_filter(company_id: int):
        return (Chunk.company_id == company_id) & (Document.status == "ready")

    async def _dense_pg(self, db, query_vec: List[float], company_id: int, limit: int) -> List[int]:
        from pgvector.sqlalchemy import Vector

        distance = Chunk.embedding.op("<=>", return_type=Float)(literal(query_vec, type_=Vector(len(query_vec))))
        stmt = (
            select(Chunk.id)
            .join(Document, Document.id == Chunk.document_id)
            .where(self._ready_filter(company_id), Chunk.embedding.isnot(None))
            .order_by(distance)
            .limit(limit)
        )
        return list((await db.execute(stmt)).scalars().all())

    async def _sparse_pg(self, db, query: str, company_id: int, limit: int) -> List[int]:
        terms = tokenize(query)
        if not terms:
            return []
        # OR the terms so partial matches still rank; ts_rank_cd rewards covering more of them.
        tsquery = func.to_tsquery("english", " | ".join(dict.fromkeys(terms)))
        tsvector = func.to_tsvector("english", Chunk.chunk_text)
        rank = func.ts_rank_cd(tsvector, tsquery)
        stmt = (
            select(Chunk.id)
            .join(Document, Document.id == Chunk.document_id)
            .where(self._ready_filter(company_id), tsvector.op("@@")(tsquery))
            .order_by(rank.desc())
            .limit(limit)
        )
        return list((await db.execute(stmt)).scalars().all())

    # --- Fallback (SQLite) -------------------------------------------------

    async def _python_search(self, db, query: str, query_vec: List[float], company_id: int, limit: int):
        from rank_bm25 import BM25Okapi

        rows = (await db.execute(
            select(Chunk.id, Chunk.chunk_text, Chunk.embedding)
            .join(Document, Document.id == Chunk.document_id)
            .where(self._ready_filter(company_id))
        )).all()
        if not rows:
            return [], []

        def cosine(a: List[float], b: List[float]) -> float:
            dot = sum(x * y for x, y in zip(a, b))
            na = math.sqrt(sum(x * x for x in a))
            nb = math.sqrt(sum(y * y for y in b))
            return dot / (na * nb) if na and nb else 0.0

        dense_scored = [(cid, cosine(query_vec, emb)) for cid, _, emb in rows if emb]
        dense = [cid for cid, _ in sorted(dense_scored, key=lambda x: x[1], reverse=True)[:limit]]

        sparse: List[int] = []
        terms = tokenize(query)
        if terms:
            bm25 = BM25Okapi([tokenize(text) or [""] for _, text, _ in rows])
            scores = bm25.get_scores(terms)
            ranked = sorted(zip((r[0] for r in rows), scores), key=lambda x: x[1], reverse=True)
            sparse = [cid for cid, s in ranked[:limit] if s > 0]
        return dense, sparse
