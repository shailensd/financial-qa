"""
Company news collection and sentiment scoring.

Sources
-------
- Finnhub company-news (needs FINNHUB_API_KEY and a ticker): best for listed companies.
- GDELT DOC 2.0 (free, no key): searches by company name, so it also covers
  private / pre-IPO companies. Used as fallback or when Finnhub returns nothing.

Scoring
-------
Articles are scored in one batched LLM call (-1..+1 plus a one-line rationale).
If no LLM is configured or the call fails, a small finance lexicon is used so
the feature still works offline.
"""

import json
import logging
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
import math
import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

import httpx

from app import crud
from app.config import settings
from app.models import Company, NewsArticle


logger = logging.getLogger(__name__)

FINNHUB_URL = "https://finnhub.io/api/v1/company-news"
GDELT_URL = "https://api.gdeltproject.org/api/v2/doc/doc"
GOOGLE_NEWS_URL = "https://news.google.com/rss/search"
HTTP_TIMEOUT = 15.0
RECENCY_HALF_LIFE_DAYS = 7.0


@dataclass
class RawArticle:
    url: str
    title: str
    provider: str
    source: Optional[str] = None
    summary: Optional[str] = None
    published_at: Optional[datetime] = None


# ----------------------------------------------------------------------------
# Fetching
# ----------------------------------------------------------------------------

async def fetch_finnhub(client: httpx.AsyncClient, ticker: str, days: int, api_key: str) -> List[RawArticle]:
    today = datetime.now(timezone.utc).date()
    resp = await client.get(FINNHUB_URL, params={
        "symbol": ticker,
        "from": (today - timedelta(days=days)).isoformat(),
        "to": today.isoformat(),
        "token": api_key,
    })
    resp.raise_for_status()
    out = []
    for item in resp.json() or []:
        if not item.get("url") or not item.get("headline"):
            continue
        ts = item.get("datetime")
        out.append(RawArticle(
            url=item["url"],
            title=item["headline"].strip(),
            provider="finnhub",
            source=item.get("source"),
            summary=(item.get("summary") or "").strip() or None,
            published_at=datetime.fromtimestamp(ts, tz=timezone.utc) if ts else None,
        ))
    return out


async def fetch_gdelt(client: httpx.AsyncClient, company_name: str, days: int, limit: int) -> List[RawArticle]:
    name = re.sub(r"[\"()]", "", company_name).strip()
    resp = await client.get(GDELT_URL, params={
        "query": f'"{name}" sourcelang:english',
        "mode": "artlist",
        "format": "json",
        "maxrecords": str(min(max(limit, 1), 250)),
        "timespan": f"{min(days, 90)}d",
        "sort": "datedesc",
    })
    resp.raise_for_status()
    try:
        payload = resp.json()
    except ValueError:  # GDELT answers plain text for invalid/short queries
        logger.warning(f"GDELT returned non-JSON for '{name}': {resp.text[:120]}")
        return []
    out = []
    for item in payload.get("articles", []) or []:
        if not item.get("url") or not item.get("title"):
            continue
        published = None
        if item.get("seendate"):
            try:
                published = datetime.strptime(item["seendate"], "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)
            except ValueError:
                pass
        out.append(RawArticle(
            url=item["url"], title=item["title"].strip(), provider="gdelt",
            source=item.get("domain"), published_at=published,
        ))
    return out


async def fetch_google_news(client: httpx.AsyncClient, company_name: str, days: int, limit: int) -> List[RawArticle]:
    """Google News RSS search: no key needed, and much less rate-limited than GDELT."""
    name = re.sub(r"[\"()]", "", company_name).strip()
    resp = await client.get(GOOGLE_NEWS_URL, params={
        "q": f'"{name}" when:{min(max(days, 1), 90)}d', "hl": "en-US", "gl": "US", "ceid": "US:en",
    }, follow_redirects=True)
    resp.raise_for_status()
    root = ET.fromstring(resp.content)
    out = []
    for item in root.findall("./channel/item")[: max(limit, 1)]:
        url, title = (item.findtext("link") or "").strip(), (item.findtext("title") or "").strip()
        if not url or not title:
            continue
        source = (item.findtext("source") or "").strip() or None
        if source and title.endswith(f" - {source}"):
            title = title[: -len(source) - 3].rstrip()
        published = None
        if item.findtext("pubDate"):
            try:
                published = parsedate_to_datetime(item.findtext("pubDate")).astimezone(timezone.utc)
            except (TypeError, ValueError):
                pass
        out.append(RawArticle(url=url, title=title, provider="google_news", source=source, published_at=published))
    return out


async def collect_articles(company: Company, days: int, limit: int) -> List[RawArticle]:
    articles: List[RawArticle] = []
    errors: List[str] = []
    async with httpx.AsyncClient(timeout=HTTP_TIMEOUT, headers={"User-Agent": "FinDocIntelligence/1.0"}) as client:
        if company.ticker and settings.finnhub_api_key:
            try:
                articles = await fetch_finnhub(client, company.ticker, days, settings.finnhub_api_key)
            except Exception as e:
                errors.append(f"finnhub: {e}")
                logger.warning(f"Finnhub fetch failed for {company.ticker}: {e}")
        # Keyless fallbacks, most reliable first. GDELT allows one request per 5 seconds.
        for provider, fetch in (("google_news", fetch_google_news), ("gdelt", fetch_gdelt)):
            if articles:
                break
            try:
                articles = await fetch(client, company.name, days, limit)
            except Exception as e:
                reason = "rate limited, try again in a minute" if "429" in str(e) else str(e)[:200]
                errors.append(f"{provider}: {reason}")
                logger.warning(f"{provider} fetch failed for {company.name}: {e}")
    if not articles and errors:
        raise RuntimeError("Could not fetch news (" + "; ".join(errors) + ")")

    # de-duplicate by URL and near-identical headline, newest first
    seen_urls, seen_titles, unique = set(), set(), []
    for a in sorted(articles, key=lambda a: a.published_at or datetime.min.replace(tzinfo=timezone.utc), reverse=True):
        title_key = re.sub(r"\W+", " ", a.title.lower()).strip()
        if a.url in seen_urls or title_key in seen_titles:
            continue
        seen_urls.add(a.url)
        seen_titles.add(title_key)
        unique.append(a)
    return unique[:limit]


# ----------------------------------------------------------------------------
# Scoring
# ----------------------------------------------------------------------------

_POSITIVE = {
    "beat", "beats", "surge", "surges", "soar", "soars", "record", "growth", "profit", "profitable",
    "upgrade", "upgraded", "strong", "gain", "gains", "rally", "expands", "expansion", "wins", "approval",
    "approved", "partnership", "outperform", "raises", "raised", "boost", "jumps", "rises", "tops",
}
_NEGATIVE = {
    "miss", "misses", "plunge", "plunges", "drop", "drops", "falls", "loss", "losses", "lawsuit", "sued",
    "probe", "investigation", "downgrade", "downgraded", "weak", "decline", "declines", "layoffs", "cuts",
    "recall", "fraud", "delay", "delayed", "warning", "slump", "bankruptcy", "fine", "fined", "breach",
}


def lexicon_score(text: str) -> float:
    words = re.findall(r"[a-z]+", text.lower())
    pos = sum(w in _POSITIVE for w in words)
    neg = sum(w in _NEGATIVE for w in words)
    if pos == neg:
        return 0.0
    return max(-1.0, min(1.0, (pos - neg) / (pos + neg)))


def label_for(score: float) -> str:
    if score >= 0.2:
        return "positive"
    if score <= -0.2:
        return "negative"
    return "neutral"


SCORING_PROMPT = """You rate how news headlines affect the outlook for {company}.
For each numbered article return a JSON array of objects:
{{"id": <number>, "score": <float from -1.0 very negative to 1.0 very positive for {company}>, "rationale": "<max 15 words>"}}
Score the impact on {company} specifically, not the market in general. Articles not really about {company} get 0.
Return ONLY the JSON array.

Articles:
{articles}"""


def _extract_json_array(text: str) -> List[Dict[str, Any]]:
    text = text.strip()
    if "```" in text:
        text = re.sub(r"```(?:json)?", "", text)
    match = re.search(r"\[.*\]", text, re.DOTALL)
    if not match:
        raise ValueError("no JSON array in model output")
    data = json.loads(match.group(0))
    if not isinstance(data, list):
        raise ValueError("model output is not a list")
    return data


async def score_articles(company_name: str, articles: List[NewsArticle], llm_router=None, model: Optional[str] = None) -> str:
    """Fill sentiment fields on `articles` in place. Returns the method used."""
    if not articles:
        return "none"
    model = model or (settings.resolved_default_model if settings else None)
    if llm_router is not None and model:
        listing = "\n".join(
            f"{i}. {a.title}" + (f" — {a.summary[:300]}" if a.summary else "")
            for i, a in enumerate(articles, start=1)
        )
        try:
            raw = await llm_router.acomplete(
                model=model,
                messages=[{"role": "user", "content": SCORING_PROMPT.format(company=company_name, articles=listing)}],
                temperature=0.0,
            )
            by_id = {int(item["id"]): item for item in _extract_json_array(raw) if "id" in item}
            for i, article in enumerate(articles, start=1):
                item = by_id.get(i)
                if item is None:
                    score, rationale = lexicon_score(f"{article.title} {article.summary or ''}"), "lexicon fallback"
                else:
                    score = max(-1.0, min(1.0, float(item.get("score", 0.0))))
                    rationale = str(item.get("rationale", ""))[:300]
                article.sentiment_score = score
                article.sentiment_label = label_for(score)
                article.sentiment_rationale = rationale
            return f"llm:{model}"
        except Exception as e:
            logger.warning(f"LLM sentiment scoring failed, using lexicon: {e}")

    for article in articles:
        score = lexicon_score(f"{article.title} {article.summary or ''}")
        article.sentiment_score = score
        article.sentiment_label = label_for(score)
        article.sentiment_rationale = "keyword lexicon"
    return "lexicon"


async def summarize_news(company_name: str, articles: List[NewsArticle], llm_router, model: Optional[str]) -> Optional[str]:
    if not articles or llm_router is None or not model:
        return None
    listing = "\n".join(
        f"- [{a.sentiment_label}] {a.title}" for a in articles[:25]
    )
    prompt = (
        f"Summarize the main themes in recent news about {company_name} in 3-5 short bullet points. "
        "Note which themes are positive or negative. Do not give investment advice or price predictions.\n\n"
        f"Headlines:\n{listing}"
    )
    try:
        return (await llm_router.acomplete(model=model, messages=[{"role": "user", "content": prompt}], temperature=0.2)).strip()
    except Exception as e:
        logger.warning(f"News summary failed: {e}")
        return None


# ----------------------------------------------------------------------------
# Aggregation
# ----------------------------------------------------------------------------

@dataclass
class SentimentSnapshot:
    article_count: int
    score: Optional[float]               # recency-weighted mean, -1..1
    label: Optional[str]
    positive: int = 0
    neutral: int = 0
    negative: int = 0
    daily: List[Dict[str, Any]] = field(default_factory=list)  # [{date, score, count}]


def aggregate_sentiment(articles: List[NewsArticle], now: Optional[datetime] = None) -> SentimentSnapshot:
    scored = [a for a in articles if a.sentiment_score is not None]
    if not scored:
        return SentimentSnapshot(article_count=len(articles), score=None, label=None)
    now = now or datetime.now(timezone.utc)

    weighted, total_w = 0.0, 0.0
    daily: Dict[str, List[float]] = {}
    counts = {"positive": 0, "neutral": 0, "negative": 0}
    for a in scored:
        published = a.published_at
        if published is not None and published.tzinfo is None:
            published = published.replace(tzinfo=timezone.utc)
        age_days = max((now - published).total_seconds() / 86400, 0) if published else 14.0
        w = math.pow(0.5, age_days / RECENCY_HALF_LIFE_DAYS)
        weighted += w * a.sentiment_score
        total_w += w
        counts[a.sentiment_label or label_for(a.sentiment_score)] += 1
        if published:
            daily.setdefault(published.date().isoformat(), []).append(a.sentiment_score)

    score = weighted / total_w if total_w else 0.0
    return SentimentSnapshot(
        article_count=len(articles),
        score=round(score, 3),
        label=label_for(score),
        positive=counts["positive"],
        neutral=counts["neutral"],
        negative=counts["negative"],
        daily=[
            {"date": d, "score": round(sum(v) / len(v), 3), "count": len(v)}
            for d, v in sorted(daily.items())
        ],
    )


# ----------------------------------------------------------------------------
# Orchestration
# ----------------------------------------------------------------------------

async def refresh_company_news(db, company: Company, llm_router=None, model: Optional[str] = None) -> Dict[str, Any]:
    """Fetch new articles, score them, store them and refresh the company's news summary."""
    days = settings.news_lookback_days
    limit = settings.news_max_articles
    raw = await collect_articles(company, days, limit)

    new_articles: List[NewsArticle] = []
    for a in raw:
        article, created = await crud.upsert_news_article(
            db, company.id,
            url=a.url, title=a.title[:500], source=a.source, summary=a.summary,
            provider=a.provider, published_at=a.published_at,
        )
        if created:
            new_articles.append(article)

    model = model or settings.resolved_default_model
    method = await score_articles(company.name, new_articles, llm_router, model)

    recent = await crud.list_news(db, company.id, limit=limit)
    company.news_summary = await summarize_news(company.name, recent, llm_router, model) or company.news_summary
    company.news_refreshed_at = datetime.now(timezone.utc)
    await db.flush()
    return {"fetched": len(raw), "new": len(new_articles), "scoring": method}


def format_sentiment_for_agent(company: Company, articles: List[NewsArticle], max_headlines: int = 8) -> str:
    """Plain-text block the agent can cite; every number here is verifiable by the Critic."""
    snap = aggregate_sentiment(articles)
    if not articles:
        return f"No recent news stored for {company.name}."
    lines = [
        f"News sentiment for {company.name}: {snap.label} (score {snap.score} on a -1 to 1 scale) "
        f"across {snap.article_count} articles ({snap.positive} positive, {snap.neutral} neutral, {snap.negative} negative).",
    ]
    if company.news_summary:
        lines.append(f"Themes:\n{company.news_summary}")
    lines.append("Recent headlines:")
    for a in articles[:max_headlines]:
        date = a.published_at.date().isoformat() if a.published_at else "undated"
        lines.append(f"- {date} [{a.sentiment_label or 'unscored'}] {a.title} ({a.source or a.provider})")
    return "\n".join(lines)
