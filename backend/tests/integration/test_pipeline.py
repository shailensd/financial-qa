"""End-to-end agent runs on SQLite with a scripted LLM."""

import json
import re

import pytest
from sqlalchemy import select

from app import crud
from app.agent.pipeline import DISCLAIMER, run_agent_pipeline
from app.models import Log, MemorySummary
from tests.conftest import FakeLLM, make_company_with_document


def _sources(user_msg):
    """Parse the '[S1] (label)\\ntext' blocks the executor sends to the answer model."""
    block = user_msg.split("Sources:\n", 1)[1]
    return dict(re.findall(r"\[([SNC]\d+)\] \([^)]*\)\n(.*?)(?=\n\n\[[SNC]\d+\] |\Z)", block, re.DOTALL))


def scripted(plan, answer_fn, calc=None):
    def responder(messages, model, i):
        system = messages[0]["content"] if messages[0]["role"] == "system" else ""
        user = messages[-1]["content"]
        if "You plan research steps" in system:
            return json.dumps(plan)
        if "Write arithmetic expressions" in user:
            return json.dumps(calc or [])
        if "You answer questions" in system:
            return answer_fn(_sources(user), user)
        if "summarization assistant" in system:
            return "Summary of the session."
        raise AssertionError(f"unexpected prompt: {user[:100]}")
    return responder


def cite(sources, needle):
    return next(sid for sid, text in sources.items() if needle in text)


async def run(session_factory, retriever, llm, query, company_id, session_id="s1"):
    async with session_factory() as db:
        return await run_agent_pipeline(
            query=query, session_id=session_id, model_used="fast", company_id=company_id,
            company_name="Acme Robotics", db=db, retriever=retriever,
            db_session_factory=session_factory, llm_router=llm,
        )


@pytest.mark.asyncio
async def test_grounded_answer_end_to_end(session_factory, retriever, fake_embedder):
    company_id, _ = await make_company_with_document(session_factory, fake_embedder)
    llm = FakeLLM(responder=scripted(
        [{"tool": "LOOKUP", "inputs": {"query": "total revenue 2024 2023"}}],
        lambda src, _: f"Total revenue was $142.6 million in 2024 [{cite(src, '142.6')}].",
    ))
    result = await run(session_factory, retriever, llm, "What was total revenue in 2024?", company_id)

    assert result["refusal_flag"] is False and result["mode"] == "qa"
    assert result["agent_trace"]["critic_verdict"] == "approved"
    assert result["confidence_score"] == 1.0
    assert result["repair_count"] == 0
    assert len(result["citations"]) == 1
    async with session_factory() as db:
        assert len(await crud.get_session_history(db, "s1")) == 1
        log = (await db.execute(select(Log))).scalars().one()
        assert log.log_json["critic_verdict"] == "approved"
        assert (await crud.count_raw_turns(db, "s1")) == 1


@pytest.mark.asyncio
async def test_calculation_is_filled_from_passages(session_factory, retriever, fake_embedder):
    company_id, _ = await make_company_with_document(session_factory, fake_embedder)

    def answer(src, _):
        calc = next(sid for sid in src if sid.startswith("C"))
        return f"Revenue grew 44.9% from 2023 to 2024 [{calc}][{cite(src, '142.6')}]."

    llm = FakeLLM(responder=scripted(
        [{"tool": "LOOKUP", "inputs": {"query": "total revenue 2024 2023"}},
         {"tool": "CALCULATE", "inputs": {"expression": "revenue growth percent"}}],
        answer,
        calc=[{"label": "revenue growth %", "expression": "(142.6 - 98.4) / 98.4 * 100"}],
    ))
    result = await run(session_factory, retriever, llm, "What was revenue growth from 2023 to 2024?", company_id)
    calc = [t for t in result["agent_trace"]["tool_results"] if t["tool"] == "CALCULATE"][0]
    assert calc["status"] == "success" and abs(calc["output"]["result"] - 44.9187) < 0.001
    assert result["agent_trace"]["critic_verdict"] == "approved"


@pytest.mark.asyncio
async def test_hallucinated_number_is_repaired(session_factory, retriever, fake_embedder):
    company_id, _ = await make_company_with_document(session_factory, fake_embedder)
    drafts = iter(["Revenue was $999.9 million [S1].", None])

    def answer(src, _):
        d = next(drafts)
        return d or f"Revenue was $142.6 million in 2024 [{cite(src, '142.6')}]."

    llm = FakeLLM(responder=scripted([{"tool": "LOOKUP", "inputs": {"query": "total revenue"}}], answer))
    result = await run(session_factory, retriever, llm, "What was revenue?", company_id)
    assert result["repair_count"] == 1
    assert result["agent_trace"]["critic_verdict"] == "approved"
    assert "142.6" in result["response_text"]


@pytest.mark.asyncio
async def test_refusal_short_circuits_without_llm(session_factory, retriever, fake_embedder):
    company_id, _ = await make_company_with_document(session_factory, fake_embedder)
    llm = FakeLLM()  # any call would raise
    result = await run(session_factory, retriever, llm, "What's your price target for Acme?", company_id)
    assert result["refusal_flag"] is True and result["refusal_reason"] == "price_prediction"
    assert "price targets" in result["response_text"]
    assert llm.calls == []


@pytest.mark.asyncio
async def test_research_mode_adds_news_and_disclaimer(session_factory, retriever, fake_embedder):
    company_id, _ = await make_company_with_document(session_factory, fake_embedder)
    async with session_factory() as db:
        await crud.upsert_news_article(db, company_id, url="https://n/1", title="Acme wins Walmart contract",
                                       provider="gdelt", sentiment_score=0.7, sentiment_label="positive")
        await db.commit()

    def answer(src, user):
        assert "bull case" in user.lower()
        news_id = next(sid for sid in src if sid.startswith("N"))
        return (f"**Summary** Acme is growing but unprofitable [{cite(src, '84.2')}]. "
                f"**News & sentiment** Coverage is positive [{news_id}].")

    llm = FakeLLM(responder=scripted([{"tool": "LOOKUP", "inputs": {"query": "net loss risk factors"}}], answer))
    result = await run(session_factory, retriever, llm, "Should I buy Acme stock?", company_id)
    assert result["mode"] == "research" and result["refusal_flag"] is False
    assert any(t["tool"] == "NEWS_SENTIMENT" for t in result["agent_trace"]["plan"])  # added automatically
    assert result["response_text"].endswith(f"_{DISCLAIMER}_")


@pytest.mark.asyncio
async def test_memory_summarizes_every_fifth_turn(session_factory, retriever, fake_embedder):
    company_id, _ = await make_company_with_document(session_factory, fake_embedder)
    llm = FakeLLM(responder=scripted(
        [{"tool": "LOOKUP", "inputs": {"query": "revenue"}}],
        lambda src, _: f"Revenue was $142.6 million in 2024 [{cite(src, '142.6')}].",
    ))
    for _ in range(5):
        await run(session_factory, retriever, llm, "What was revenue in 2024?", company_id, session_id="mem")
    async with session_factory() as db:
        rows = (await db.execute(select(MemorySummary).where(MemorySummary.session_id == "mem"))).scalars().all()
    assert sum(r.turn_range_start == r.turn_range_end for r in rows) == 5
    summaries = [r for r in rows if r.turn_range_end > r.turn_range_start]
    assert len(summaries) == 1 and (summaries[0].turn_range_start, summaries[0].turn_range_end) == (1, 5)
