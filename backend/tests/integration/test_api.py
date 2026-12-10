import asyncio
import json
from unittest.mock import AsyncMock, patch

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from app import main
from app.database import get_db
from app.services.ingestion import ingest_document
from tests.conftest import SAMPLE_FILING, FakeLLM


def answer_llm():
    def responder(messages, model, i):
        system = messages[0]["content"] if messages[0]["role"] == "system" else ""
        if "You plan research steps" in system:
            return json.dumps([{"tool": "LOOKUP", "inputs": {"query": "total revenue 2024"}}])
        if "You answer questions" in system:
            from tests.integration.test_pipeline import _sources
            sources = _sources(messages[-1]["content"])
            sid = next(k for k, v in sources.items() if "142.6" in v)
            return f"Total revenue was $142.6 million in 2024 [{sid}]."
        return "[]"
    return FakeLLM(responder=responder)


@pytest_asyncio.fixture
async def client(session_factory, retriever, fake_embedder):
    async def override_db():
        async with session_factory() as s:
            yield s

    tasks = []

    def schedule(document_id, data, filename, _factory):
        tasks.append(asyncio.create_task(
            ingest_document(document_id, data, filename, session_factory, embedder=fake_embedder)))

    main.app.dependency_overrides[get_db] = override_db
    with patch.object(main, "SessionLocal", session_factory), \
         patch.object(main, "hybrid_retriever", retriever), \
         patch.object(main, "llm_router", answer_llm()), \
         patch.object(main, "schedule_ingestion", schedule):
        async with AsyncClient(transport=ASGITransport(app=main.app), base_url="http://test") as ac:
            ac.ingestion_tasks = tasks
            yield ac
    main.app.dependency_overrides.clear()


async def create_company(client, name="Acme Robotics", ticker="acme"):
    r = await client.post("/companies", json={"name": name, "ticker": ticker})
    assert r.status_code == 201, r.text
    return r.json()


async def upload(client, company_id, content=SAMPLE_FILING.encode(), filename="acme-s1.txt", headers=None, **form):
    r = await client.post(f"/companies/{company_id}/documents", headers=headers,
                          files={"file": (filename, content, "text/plain")}, data={"doc_type": "S-1", **form})
    return r


@pytest.mark.asyncio
async def test_company_crud(client):
    company = await create_company(client)
    assert company["ticker"] == "ACME"
    assert (await client.post("/companies", json={"name": "acme robotics"})).status_code == 409
    listed = (await client.get("/companies")).json()
    assert [c["name"] for c in listed] == ["Acme Robotics"]
    assert (await client.delete(f"/companies/{company['id']}")).status_code == 204
    assert (await client.get(f"/companies/{company['id']}")).status_code == 404


@pytest.mark.asyncio
async def test_upload_process_and_query(client):
    company = await create_company(client)
    r = await upload(client, company["id"], title="Acme S-1")
    assert r.status_code == 202, r.text
    doc = r.json()
    assert doc["status"] == "queued" and doc["title"] == "Acme S-1"

    await asyncio.gather(*client.ingestion_tasks)
    doc = (await client.get(f"/documents/{doc['id']}")).json()
    assert doc["status"] == "ready" and doc["chunk_count"] > 0
    assert (await client.get(f"/companies/{company['id']}")).json()["ready_document_count"] == 1

    r = await client.post("/query", json={"session_id": "abc", "company_id": company["id"],
                                          "query_text": "What was total revenue in 2024?"})
    assert r.status_code == 200, r.text
    result = r.json()["results"][0]
    assert result["model"] == "smart"   # answers use the smart tier
    assert result["models_used"]["planner"] == "fast" and result["models_used"]["answer"] == "smart"
    assert "142.6" in result["response_text"]
    cit = result["citations"][0]
    assert cit["document_title"] == "Acme S-1" and "142.6" in cit["chunk_text"] and cit["source_id"].startswith("S")

    history = (await client.get("/history", params={"session_id": "abc"})).json()
    assert len(history["turns"]) == 1


@pytest.mark.asyncio
async def test_upload_validation(client):
    company = await create_company(client)
    assert (await upload(client, company["id"], filename="deck.pptx")).status_code == 415
    assert (await upload(client, company["id"], content=b"")).status_code == 422
    assert (await upload(client, company["id"], doc_type="bogus")).status_code == 422
    assert (await upload(client, 999)).status_code == 404
    assert (await upload(client, company["id"])).status_code == 202
    assert (await upload(client, company["id"])).status_code == 409  # same bytes again
    await asyncio.gather(*client.ingestion_tasks)


@pytest.mark.asyncio
async def test_query_requires_processed_documents_and_valid_models(client):
    company = await create_company(client)
    body = {"session_id": "s", "company_id": company["id"], "query_text": "What is revenue?"}
    r = await client.post("/query", json=body)
    assert r.status_code == 409 and "no processed documents" in r.json()["detail"]
    r = await client.post("/query", json={**body, "model": "local"})  # ollama disabled in tests
    assert r.status_code == 422
    assert (await client.post("/query", json={**body, "company_id": 999})).status_code == 404


@pytest.mark.asyncio
async def test_refusal_through_api(client):
    company = await create_company(client)
    await upload(client, company["id"])
    await asyncio.gather(*client.ingestion_tasks)
    r = await client.post("/query", json={"session_id": "s", "company_id": company["id"],
                                          "query_text": "Should I put all of my savings into Acme?"})
    result = r.json()["results"][0]
    assert result["refusal_flag"] is True and result["refusal_reason"] == "personal_financial_advice"


@pytest.mark.asyncio
async def test_sentiment_refresh_and_read(client):
    from app.services.news import RawArticle

    company = await create_company(client)
    articles = [
        RawArticle(url="https://n/1", title="Acme beats estimates as revenue surges", provider="gdelt"),
        RawArticle(url="https://n/2", title="Acme hit with lawsuit over patents", provider="gdelt"),
    ]
    with patch("app.services.news.collect_articles", AsyncMock(return_value=articles)):
        r = await client.post(f"/companies/{company['id']}/news/refresh")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["new"] == 2
    assert body["sentiment"]["article_count"] == 2
    labels = {a["title"]: a["sentiment_label"] for a in body["sentiment"]["articles"]}
    assert labels["Acme hit with lawsuit over patents"] == "negative"

    with patch("app.services.news.collect_articles", AsyncMock(return_value=articles)):
        again = (await client.post(f"/companies/{company['id']}/news/refresh")).json()
    assert again["new"] == 0  # de-duplicated by URL

    snap = (await client.get(f"/companies/{company['id']}/sentiment")).json()
    assert snap["refreshed_at"] is not None and len(snap["articles"]) == 2


@pytest.mark.asyncio
async def test_news_fetch_failure_returns_502(client):
    company = await create_company(client)
    with patch("app.services.news.collect_articles", AsyncMock(side_effect=RuntimeError("Could not fetch news: gdelt down"))):
        r = await client.post(f"/companies/{company['id']}/news/refresh")
    assert r.status_code == 502 and "gdelt down" in r.json()["detail"]


@pytest.mark.asyncio
async def test_models_and_health(client):
    models = (await client.get("/models")).json()
    by_id = {m["id"]: m for m in models["models"]}
    assert models["routing"]["planner"] == ["fast", "smart"]
    assert models["routing"]["answer"] == ["smart", "fast"]
    assert by_id["fast"]["available"] and not by_id["local"]["available"]
    health = (await client.get("/health")).json()
    assert health["db"] == "connected" and health["models_available"] == ["fast", "smart"]


SAVED_ANSWER = {
    "model": "smart", "models_used": {"planner": "fast", "answer": "smart"}, "mode": "qa",
    "response_text": "Total revenue was $142.6 million in 2024 [S1].",
    "confidence_score": 0.9, "refusal_flag": False, "refusal_reason": None, "repair_count": 0,
    "citations": [{"source_id": "S1", "chunk_id": 7, "chunk_text": "Revenue: $142.6 million",
                   "relevance_score": 0.8, "document_title": "Acme S-1", "page_number": 3}],
    "agent_trace": {"plan": [], "tool_results": [], "critic_verdict": "approved"},
    "latency_ms": 1200,
}


@pytest.mark.asyncio
async def test_saved_answers_crud(client):
    company = await create_company(client)
    cid = company["id"]
    assert (await client.get(f"/companies/{cid}/saved")).json() == []

    first = await client.post(f"/companies/{cid}/saved", json={
        "question": "  What was revenue?  ", "answer": SAVED_ANSWER, "asked_at": "2026-12-09T10:00:00Z"})
    assert first.status_code == 201, first.text
    first = first.json()
    assert first["question"] == "What was revenue?"
    # The snapshot keeps the cited passage text, so it survives document deletion.
    assert first["answer"]["citations"][0]["chunk_text"] == "Revenue: $142.6 million"
    assert first["answer"]["models_used"] == {"planner": "fast", "answer": "smart"}
    assert first["asked_at"].startswith("2026-12-09T10:00")

    second = (await client.post(f"/companies/{cid}/saved", json={"question": "Margins?", "answer": SAVED_ANSWER})).json()
    listed = (await client.get(f"/companies/{cid}/saved")).json()
    assert [s["id"] for s in listed] == [second["id"], first["id"]]   # newest first

    assert (await client.delete(f"/saved/{first['id']}")).status_code == 204
    assert (await client.delete(f"/saved/{first['id']}")).status_code == 404
    assert [s["id"] for s in (await client.get(f"/companies/{cid}/saved")).json()] == [second["id"]]


@pytest.mark.asyncio
async def test_saved_answers_validation_and_scoping(client):
    acme = (await create_company(client))["id"]
    beta = (await create_company(client, name="Beta Corp", ticker=None))["id"]

    assert (await client.post(f"/companies/{acme}/saved", json={"question": "", "answer": SAVED_ANSWER})).status_code == 422
    bad = {k: v for k, v in SAVED_ANSWER.items() if k != "response_text"}
    assert (await client.post(f"/companies/{acme}/saved", json={"question": "q", "answer": bad})).status_code == 422
    assert (await client.post("/companies/9999/saved", json={"question": "q", "answer": SAVED_ANSWER})).status_code == 404
    assert (await client.get("/companies/9999/saved")).status_code == 404

    await client.post(f"/companies/{acme}/saved", json={"question": "q", "answer": SAVED_ANSWER})
    assert (await client.get(f"/companies/{beta}/saved")).json() == []   # per company

    # Deleting the company deletes its saved answers.
    assert (await client.delete(f"/companies/{acme}")).status_code == 204
    await create_company(client)
    new_acme = next(c["id"] for c in (await client.get("/companies")).json() if c["name"] == "Acme Robotics")
    assert (await client.get(f"/companies/{new_acme}/saved")).json() == []


@pytest.mark.asyncio
async def test_quote_endpoint(client):
    from datetime import datetime, timezone
    from app.services import quotes

    acme = (await create_company(client))["id"]
    no_ticker = (await create_company(client, name="Private Co", ticker=None))["id"]

    quote = quotes.Quote(symbol="ACME", price=12.5, change=-0.25, change_percent=-1.96, open=12.8,
                         high=12.9, low=12.4, previous_close=12.75,
                         as_of=datetime(2026, 12, 9, 21, 0, tzinfo=timezone.utc))
    with patch.object(quotes, "get_quote", AsyncMock(return_value=quote)) as get:
        r = await client.get(f"/companies/{acme}/quote")
    assert r.status_code == 200, r.text
    assert r.json()["price"] == 12.5 and r.json()["change_percent"] == -1.96 and r.json()["source"] == "finnhub"
    get.assert_awaited_once_with("ACME")

    r = await client.get(f"/companies/{no_ticker}/quote")
    assert r.status_code == 404 and "no ticker" in r.json()["detail"]
    assert (await client.get("/companies/9999/quote")).status_code == 404

    with patch.object(quotes, "get_quote", AsyncMock(side_effect=quotes.QuoteError("need key", 503))):
        r = await client.get(f"/companies/{acme}/quote")
    assert r.status_code == 503 and r.json()["detail"] == "need key"
