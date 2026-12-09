import hashlib

import pytest

from app import crud
from app.models import Chunk, Document
from app.services.ingestion import fail_interrupted_ingestions, ingest_document
from tests.conftest import make_company_with_document


@pytest.mark.asyncio
async def test_ingestion_creates_embedded_chunks_and_marks_ready(session_factory, fake_embedder):
    company_id, doc_id = await make_company_with_document(session_factory, fake_embedder)
    async with session_factory() as db:
        doc = await db.get(Document, doc_id)
        assert doc.status == "ready" and doc.progress == 1.0
        assert doc.chunk_count > 3 and doc.page_count >= 1
        chunks = await crud.get_chunks_by_ids(db, list(range(1, doc.chunk_count + 1)))
        assert all(c.company_id == company_id and len(c.embedding) == 64 for c in chunks)
        assert "Risk Factors" in {c.section_label for c in chunks}


@pytest.mark.asyncio
async def test_failed_parse_marks_document_failed(session_factory, fake_embedder):
    async with session_factory() as db:
        company = await crud.create_company(db, name="Broken Co")
        doc = await crud.create_document(db, company_id=company.id, title="bad", filename="bad.pdf",
                                         sha256="x" * 64, size_bytes=3)
        await db.commit()
    await ingest_document(doc.id, b"not a pdf", "bad.pdf", session_factory, embedder=fake_embedder)
    async with session_factory() as db:
        doc = await db.get(Document, doc.id)
        assert doc.status == "failed"
        assert "PDF" in doc.error


@pytest.mark.asyncio
async def test_retrieval_finds_relevant_section(retriever, session_factory, fake_embedder):
    company_id, _ = await make_company_with_document(session_factory, fake_embedder)
    hits = await retriever.retrieve("use of proceeds research and development", company_id, top_k=3)
    assert hits
    assert any(h.section_label == "Use of Proceeds" for h in hits)
    assert hits[0].document_title == "Acme Robotics S-1"


@pytest.mark.asyncio
async def test_retrieval_is_scoped_to_company(retriever, session_factory, fake_embedder):
    acme_id, _ = await make_company_with_document(session_factory, fake_embedder)
    other_id, _ = await make_company_with_document(
        session_factory, fake_embedder, name="Beta Foods", ticker="BETA",
        text="BETA FOODS\nRISK FACTORS\nFood safety recalls could hurt our brand and revenue.\n" * 3,
    )
    beta_hits = await retriever.retrieve("risk factors revenue", other_id, top_k=10)
    async with session_factory() as db:
        chunks = await crud.get_chunks_by_ids(db, [h.chunk_id for h in beta_hits])
    assert chunks and all(c.company_id == other_id for c in chunks)
    assert all("Acme" not in h.chunk_text for h in beta_hits)


@pytest.mark.asyncio
async def test_unready_documents_are_not_searched(retriever, session_factory, fake_embedder):
    company_id, doc_id = await make_company_with_document(session_factory, fake_embedder)
    async with session_factory() as db:
        await crud.update_document_status(db, doc_id, status="processing")
        await db.commit()
    assert await retriever.retrieve("revenue", company_id) == []


@pytest.mark.asyncio
async def test_deleting_company_cascades(session_factory, fake_embedder):
    company_id, _ = await make_company_with_document(session_factory, fake_embedder)
    async with session_factory() as db:
        await crud.delete_company(db, await crud.get_company(db, company_id))
        await db.commit()
    async with session_factory() as db:
        from sqlalchemy import func, select
        assert (await db.execute(select(func.count(Chunk.id)))).scalar() == 0


@pytest.mark.asyncio
async def test_interrupted_ingestions_marked_failed_on_startup(session_factory):
    async with session_factory() as db:
        company = await crud.create_company(db, name="Stuck Co")
        await crud.create_document(db, company_id=company.id, title="t", filename="t.txt",
                                   sha256=hashlib.sha256(b"t").hexdigest(), size_bytes=1)
        await db.commit()
    assert await fail_interrupted_ingestions(session_factory) == 1
