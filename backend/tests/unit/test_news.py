from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import httpx
import pytest

from app.services import news
from tests.conftest import FakeLLM


def article(title, score=None, days_ago=0, summary=None):
    return SimpleNamespace(
        title=title, summary=summary, source="wire", provider="gdelt",
        published_at=datetime.now(timezone.utc) - timedelta(days=days_ago),
        sentiment_score=score, sentiment_label=news.label_for(score) if score is not None else None,
        sentiment_rationale=None,
    )


def test_lexicon_and_labels():
    assert news.lexicon_score("Acme beats estimates, shares surge") > 0
    assert news.lexicon_score("Acme hit with lawsuit, shares plunge") < 0
    assert news.lexicon_score("Acme holds annual meeting") == 0
    assert news.label_for(0.5) == "positive" and news.label_for(-0.5) == "negative" and news.label_for(0.1) == "neutral"


def test_aggregate_weights_recent_news_more():
    arts = [article("old bad", -1.0, days_ago=28), article("new good", 1.0, days_ago=0)]
    snap = news.aggregate_sentiment(arts)
    assert snap.score > 0.8
    assert snap.label == "positive"
    assert (snap.positive, snap.negative) == (1, 1)
    assert len(snap.daily) == 2


def test_aggregate_with_nothing_scored():
    snap = news.aggregate_sentiment([article("x")])
    assert snap.score is None and snap.article_count == 1


@pytest.mark.asyncio
async def test_llm_scoring_parses_json_and_clamps():
    arts = [article("Acme wins big contract"), article("Acme recalls robots")]
    llm = FakeLLM(['```json\n[{"id": 1, "score": 0.8, "rationale": "new revenue"}, {"id": 2, "score": -3}]\n```'])
    method = await news.score_articles("Acme", arts, llm, "fast")
    assert method == "llm:fast"
    assert arts[0].sentiment_score == 0.8 and arts[0].sentiment_label == "positive"
    assert arts[1].sentiment_score == -1.0  # clamped


@pytest.mark.asyncio
async def test_llm_scoring_falls_back_to_lexicon_on_bad_output():
    arts = [article("Acme shares plunge after lawsuit")]
    method = await news.score_articles("Acme", arts, FakeLLM(["I think it's bad"]), "fast")
    assert method == "lexicon"
    assert arts[0].sentiment_label == "negative"


@pytest.mark.asyncio
async def test_scoring_without_llm_uses_lexicon():
    arts = [article("Acme posts record profit")]
    assert await news.score_articles("Acme", arts, None, None) == "lexicon"
    assert arts[0].sentiment_score > 0


def _client(handler):
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


@pytest.mark.asyncio
async def test_fetch_finnhub_parses_items():
    def handler(request):
        assert request.url.params["symbol"] == "ACME"
        assert request.url.params["token"] == "k"
        return httpx.Response(200, json=[
            {"datetime": 1733700000, "headline": "Acme files for IPO", "source": "Reuters", "summary": "s", "url": "https://x/1"},
            {"headline": "no url"},
        ])
    async with _client(handler) as client:
        items = await news.fetch_finnhub(client, "ACME", 30, "k")
    assert len(items) == 1 and items[0].provider == "finnhub" and items[0].published_at.year == 2024


@pytest.mark.asyncio
async def test_fetch_gdelt_parses_and_handles_text_errors():
    def ok(request):
        assert '"Acme Robotics"' in request.url.params["query"]
        return httpx.Response(200, json={"articles": [
            {"url": "https://y/1", "title": "Acme Robotics expands", "domain": "news.com", "seendate": "20241201T101500Z"},
        ]})
    async with _client(ok) as client:
        items = await news.fetch_gdelt(client, "Acme Robotics", 30, 10)
    assert items[0].source == "news.com" and items[0].published_at.day == 1

    async with _client(lambda r: httpx.Response(200, text="Your search was too short")) as client:
        assert await news.fetch_gdelt(client, "A", 30, 10) == []
