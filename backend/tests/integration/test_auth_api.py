"""With sign-in on, every endpoint needs a valid token and users only ever see their own data."""

import asyncio
from datetime import datetime, timezone
from unittest.mock import AsyncMock, patch

import pytest

from app.agent.tools import ToolContext, _resolve_company
from app.services import quotes
from tests.auth_helpers import PUBLISHABLE_KEY, bearer, clerk_enabled
from tests.integration.test_api import SAVED_ANSWER, client, upload  # noqa: F401  (fixture)

A, B = bearer("user_a"), bearer("user_b")


@pytest.mark.asyncio
async def test_public_endpoints_and_auth_config(client):
    assert (await client.get("/auth/config")).json() == {"provider": None, "publishable_key": None}
    assert (await client.get("/health")).json()["auth"] == "none"
    with clerk_enabled():
        assert (await client.get("/auth/config")).json() == {"provider": "clerk", "publishable_key": PUBLISHABLE_KEY}
        health = await client.get("/health")
        assert health.status_code == 200 and health.json()["auth"] == "clerk"
        assert (await client.get("/models")).status_code == 200


@pytest.mark.asyncio
@pytest.mark.parametrize("method, path", [
    ("get", "/companies"), ("post", "/companies"), ("get", "/companies/1"), ("delete", "/companies/1"),
    ("get", "/companies/1/documents"), ("get", "/documents/1"), ("delete", "/documents/1"),
    ("get", "/companies/1/sentiment"), ("post", "/companies/1/news/refresh"), ("get", "/companies/1/quote"),
    ("post", "/query"), ("get", "/history?session_id=x"), ("get", "/logs"),
    ("get", "/companies/1/saved"), ("post", "/companies/1/saved"), ("delete", "/saved/1"),
])
async def test_data_endpoints_need_a_token(client, method, path):
    with clerk_enabled():
        r = await client.request(method, path)
    assert r.status_code == 401, (path, r.text)
    assert r.headers["www-authenticate"] == "Bearer"


@pytest.mark.asyncio
async def test_users_only_see_their_own_data(client):
    with clerk_enabled():
        acme = (await client.post("/companies", json={"name": "Acme Robotics", "ticker": "acme"}, headers=A)).json()
        cid = acme["id"]
        r = await client.post(f"/companies/{cid}/documents", headers=A,
                              files={"file": ("acme.txt", b"Revenue was $1 million.", "text/plain")},
                              data={"doc_type": "S-1"})
        assert r.status_code == 202, r.text
        doc = r.json()
        await asyncio.gather(*client.ingestion_tasks)
        saved = (await client.post(f"/companies/{cid}/saved", json={"question": "q", "answer": SAVED_ANSWER},
                                   headers=A)).json()

        # A sees everything.
        assert [c["id"] for c in (await client.get("/companies", headers=A)).json()] == [cid]
        assert (await client.get(f"/documents/{doc['id']}", headers=A)).status_code == 200

        # B sees nothing, and A's ids are "not found" rather than "forbidden".
        assert (await client.get("/companies", headers=B)).json() == []
        q = AsyncMock(return_value=quotes.Quote("ACME", 1, 0, 0, 1, 1, 1, 1, datetime.now(timezone.utc)))
        with patch.object(quotes, "get_quote", q):
            for method, path in [
                ("get", f"/companies/{cid}"), ("delete", f"/companies/{cid}"),
                ("get", f"/companies/{cid}/documents"), ("get", f"/documents/{doc['id']}"),
                ("delete", f"/documents/{doc['id']}"), ("get", f"/companies/{cid}/sentiment"),
                ("post", f"/companies/{cid}/news/refresh"), ("get", f"/companies/{cid}/quote"),
                ("get", f"/companies/{cid}/saved"), ("delete", f"/saved/{saved['id']}"),
            ]:
                r = await client.request(method, path, headers=B)
                assert r.status_code == 404, (method, path, r.status_code)
            q.assert_not_called()
        r = await client.post(f"/companies/{cid}/saved", json={"question": "q", "answer": SAVED_ANSWER}, headers=B)
        assert r.status_code == 404
        r = await client.post(f"/companies/{cid}/documents", headers=B,
                              files={"file": ("x.txt", b"hello", "text/plain")}, data={"doc_type": "S-1"})
        assert r.status_code == 404
        r = await client.post("/query", headers=B, json={"session_id": "s", "company_id": cid, "query_text": "Revenue?"})
        assert r.status_code == 404

        # Names are unique per user, not globally.
        assert (await client.post("/companies", json={"name": "Acme Robotics"}, headers=B)).status_code == 201
        assert (await client.post("/companies", json={"name": "acme robotics"}, headers=A)).status_code == 409

        # Nothing of A's was deleted by B's attempts.
        assert (await client.get(f"/documents/{doc['id']}", headers=A)).status_code == 200
        assert len((await client.get(f"/companies/{cid}/saved", headers=A)).json()) == 1


@pytest.mark.asyncio
async def test_sessions_history_and_logs_are_per_user(client):
    with clerk_enabled():
        cid = (await client.post("/companies", json={"name": "Acme Robotics"}, headers=A)).json()["id"]
        r = await upload(client, cid, headers=A)
        assert r.status_code == 202, r.text
        await asyncio.gather(*client.ingestion_tasks)
        r = await client.post("/query", headers=A, json={
            "session_id": "same-id", "company_id": cid, "query_text": "What was total revenue in 2024?"})
        assert r.status_code == 200, r.text

        assert len((await client.get("/history?session_id=same-id", headers=A)).json()["turns"]) == 1
        assert (await client.get("/history?session_id=same-id", headers=B)).json()["turns"] == []

        a_logs = (await client.get("/logs", headers=A)).json()["logs"]
        assert a_logs and {l["session_id"] for l in a_logs} == {"same-id"}   # shown without the user prefix
        assert (await client.get("/logs", headers=B)).json()["logs"] == []
        assert (await client.get("/logs?session_id=same-id", headers=B)).json()["logs"] == []
        # Guessing the stored, namespaced id doesn't help either.
        assert (await client.get("/logs?session_id=user_a:same-id", headers=B)).json()["logs"] == []
        assert (await client.get("/history?session_id=user_a:same-id", headers=B)).json()["turns"] == []


@pytest.mark.asyncio
async def test_compare_only_resolves_the_users_own_companies(session_factory, retriever):
    from app import crud
    async with session_factory() as db:
        mine = await crud.create_company(db, "Acme Robotics", owner_id="user_a")
        await crud.create_company(db, "Globex", owner_id="user_b")
        await crud.create_company(db, "Initech", owner_id="user_a")
        await db.commit()
    ctx = ToolContext(company_id=mine.id, company_name=mine.name, retriever=retriever,
                      db_session_factory=session_factory, calc_vars={}, owner_id="user_a")
    _cid, name, _rest = await _resolve_company("Initech 2024", ctx)
    assert name == "Initech"
    _cid, name, rest = await _resolve_company("Globex 2024", ctx)   # another user's company
    assert name == "Acme Robotics" and rest == "Globex 2024"
