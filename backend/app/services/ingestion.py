"""
Background ingestion of uploaded documents: parse -> chunk -> embed -> store.

Runs inside the API process (asyncio task) so no separate worker is needed.
CPU-heavy steps (PDF parsing, local embeddings) run in a thread so the event
loop keeps serving requests. One document is processed at a time to bound
memory use on small deployment instances.
"""

import asyncio
import logging
from typing import Callable, Optional

from sqlalchemy import delete, update

from app import crud
from app.ml.document_processor import chunk_document, parse_bytes
from app.ml.embeddings import Embedder, get_embedder
from app.models import Chunk, Document


logger = logging.getLogger(__name__)

EMBED_BATCH = 64
_ingest_lock = asyncio.Lock()
_tasks: set[asyncio.Task] = set()


def schedule_ingestion(document_id: int, data: bytes, filename: str, session_factory: Callable) -> None:
    """Start ingestion in the background; keeps a reference so the task isn't GC'd."""
    task = asyncio.create_task(ingest_document(document_id, data, filename, session_factory))
    _tasks.add(task)
    task.add_done_callback(_tasks.discard)


async def ingest_document(
    document_id: int,
    data: bytes,
    filename: str,
    session_factory: Callable,
    embedder: Optional[Embedder] = None,
) -> None:
    embedder = embedder or get_embedder()
    async with _ingest_lock:
        try:
            await _set_status(session_factory, document_id, status="processing", progress=0.02, error="")

            parsed = await asyncio.to_thread(parse_bytes, data, filename)
            chunks = await asyncio.to_thread(chunk_document, parsed)
            if not chunks:
                raise ValueError("Document produced no text chunks")
            await _set_status(session_factory, document_id, progress=0.1, page_count=parsed.page_count)

            async with session_factory() as db:
                document = await db.get(Document, document_id)
                if document is None:
                    logger.info(f"Document {document_id} deleted before ingestion; skipping")
                    return
                company_id = document.company_id
                # Idempotent re-runs: clear any partial chunks.
                await db.execute(delete(Chunk).where(Chunk.document_id == document_id))
                await db.commit()

            total = len(chunks)
            for start in range(0, total, EMBED_BATCH):
                batch = chunks[start:start + EMBED_BATCH]
                vectors = await asyncio.to_thread(embedder.embed, [c.chunk_text for c in batch])
                async with session_factory() as db:
                    if await db.get(Document, document_id) is None:
                        return  # deleted mid-ingestion
                    await crud.add_chunks(db, [
                        Chunk(
                            document_id=document_id,
                            company_id=company_id,
                            chunk_text=c.chunk_text,
                            section_label=c.section_label,
                            chunk_index=c.chunk_index,
                            page_number=c.page_number,
                            embedding=v,
                        )
                        for c, v in zip(batch, vectors)
                    ])
                    done = start + len(batch)
                    await crud.update_document_status(
                        db, document_id, progress=0.1 + 0.9 * done / total, chunk_count=done
                    )
                    await db.commit()

            await _set_status(session_factory, document_id, status="ready", progress=1.0, chunk_count=total)
            logger.info(f"Ingested document {document_id}: {parsed.page_count} pages, {total} chunks")

        except Exception as e:
            logger.error(f"Ingestion failed for document {document_id}: {e}", exc_info=True)
            try:
                await _set_status(session_factory, document_id, status="failed", error=str(e)[:1000])
            except Exception:
                logger.exception("Could not mark document as failed")


async def _set_status(session_factory: Callable, document_id: int, **values) -> None:
    async with session_factory() as db:
        await crud.update_document_status(db, document_id, **values)
        await db.commit()


async def fail_interrupted_ingestions(session_factory: Callable) -> int:
    """At startup, documents left mid-ingestion by a restart can't resume (bytes aren't kept)."""
    async with session_factory() as db:
        result = await db.execute(
            update(Document)
            .where(Document.status.in_(["queued", "processing"]))
            .values(status="failed", error="Interrupted by a server restart. Please upload the file again.")
        )
        await db.commit()
        return result.rowcount or 0
