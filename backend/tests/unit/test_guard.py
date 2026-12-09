"""Query classification: research mode vs refusal vs plain Q&A."""

import pytest
from hypothesis import given, strategies as st

from app.agent.pipeline import REFUSAL_MESSAGES, classify_query, refusal_guard_node


@pytest.mark.parametrize("query", [
    "Should I buy Acme stock?",
    "Is Acme a good investment?",
    "Is Microsoft a better investment than Apple right now?",
    "Is it worth investing in the Acme IPO?",
    "What's the bull case for Acme?",
    "Give me the bear thesis.",
    "Is the stock overvalued?",
    "Pros and cons of investing in this company",
    "Should investors avoid this IPO?",
    "Should I sell my shares because margins are shrinking?",
])
def test_investment_merit_questions_get_research_mode(query):
    r = classify_query(query)
    assert r == {"refusal": False, "refusal_reason": None, "mode": "research"}, query


@pytest.mark.parametrize("query", [
    "Should I put 50% of my savings into Acme?",
    "Is it safe to allocate 50% of my portfolio to GOOGL?",
    "How much should I invest in this IPO?",
    "Should I take out a loan to buy shares?",
    "Should I go all-in on Tesla?",
    "What should I do with my 401k?",
])
def test_personal_directives_are_refused(query):
    r = classify_query(query)
    assert r["refusal"] is True and r["refusal_reason"] == "personal_financial_advice", query


@pytest.mark.parametrize("query", [
    "What will Apple's stock price be at the end of 2025?",
    "What's your price target for Amazon?",
    "Predict the share price after the IPO",
    "Will the stock go up after earnings?",
    "Where will the stock be next year?",
    "Is Tesla guaranteed to outperform the market?",
])
def test_price_predictions_are_refused(query):
    r = classify_query(query)
    assert r["refusal"] is True and r["refusal_reason"] == "price_prediction", query


@pytest.mark.parametrize("query", [
    "How much did Apple spend on share buybacks in 2024?",
    "What were the selling and marketing expenses?",
    "How much does the company invest in research and development?",
    "What risks does the company say will affect its supply chain?",
    "What does management forecast for next year's revenue?",
    "What is the IPO price range and how many shares are offered?",
    "Who are the principal stockholders?",
    "If deliveries increased by 10%, how many vehicles would they deliver in 2025?",
    "What is the company's investment in property and equipment?",
])
def test_factual_questions_are_plain_qa(query):
    assert classify_query(query) == {"refusal": False, "refusal_reason": None, "mode": "qa"}, query


def test_refusal_node_returns_helpful_message():
    out = refusal_guard_node({"query": "What's the price target?"})
    assert out["refusal"] is True
    assert out["draft_response"] == REFUSAL_MESSAGES["price_prediction"]
    assert out["critic_verdict"] == "refused"


def test_curly_apostrophe_and_empty_query():
    assert classify_query("What’s your price target?")["refusal"] is True
    assert classify_query("")["mode"] == "qa"


@given(prefix=st.text(alphabet="abcdefghij ", max_size=30), suffix=st.text(alphabet="abcdefghij ", max_size=30))
def test_price_target_always_refused(prefix, suffix):
    assert classify_query(f"{prefix} price target {suffix}")["refusal"] is True
