"""
Stock quotes from Finnhub's free /quote endpoint.

On the free plan this is the latest US trade price (typically from one exchange,
not the consolidated official tape), fetched on request rather than streamed.
Results are cached briefly per symbol so page loads and refresh clicks stay well
under the free rate limit (60 requests/minute).
"""

import logging
import time
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from typing import Dict, Optional, Tuple

import httpx

from app.config import settings


logger = logging.getLogger(__name__)

FINNHUB_QUOTE_URL = "https://finnhub.io/api/v1/quote"
HTTP_TIMEOUT = 8.0
CACHE_TTL_SECONDS = 30.0

_CACHE: Dict[str, Tuple[float, "Quote"]] = {}


class QuoteError(Exception):
    """A quote could not be produced. `status` is the HTTP status the API should return."""

    def __init__(self, message: str, status: int):
        super().__init__(message)
        self.status = status


@dataclass
class Quote:
    symbol: str
    price: float
    change: Optional[float]
    change_percent: Optional[float]
    open: Optional[float]
    high: Optional[float]
    low: Optional[float]
    previous_close: Optional[float]
    as_of: Optional[datetime]
    source: str = "finnhub"

    def to_dict(self) -> dict:
        return asdict(self)


def clear_cache() -> None:
    _CACHE.clear()


def _num(value) -> Optional[float]:
    return float(value) if isinstance(value, (int, float)) else None


def parse_quote(symbol: str, data: dict) -> Quote:
    price = _num(data.get("c"))
    ts = data.get("t")
    # Finnhub answers unknown symbols with 200 and all-zero fields.
    if not price or not ts:
        raise QuoteError(f"No price found for ticker '{symbol}'. Check the ticker symbol.", 404)
    return Quote(
        symbol=symbol,
        price=price,
        change=_num(data.get("d")),
        change_percent=_num(data.get("dp")),
        open=_num(data.get("o")),
        high=_num(data.get("h")),
        low=_num(data.get("l")),
        previous_close=_num(data.get("pc")),
        as_of=datetime.fromtimestamp(ts, tz=timezone.utc),
    )


async def get_quote(symbol: str, client: Optional[httpx.AsyncClient] = None) -> Quote:
    """Latest quote for `symbol`, served from a short cache when fresh."""
    api_key = settings.finnhub_api_key
    if not api_key:
        raise QuoteError("Stock prices need FINNHUB_API_KEY in backend/.env.", 503)

    symbol = symbol.strip().upper()
    cached = _CACHE.get(symbol)
    if cached and time.monotonic() - cached[0] < CACHE_TTL_SECONDS:
        return cached[1]

    owns_client = client is None
    client = client or httpx.AsyncClient(timeout=HTTP_TIMEOUT, headers={"User-Agent": "FinDocIntelligence/1.0"})
    try:
        resp = await client.get(FINNHUB_QUOTE_URL, params={"symbol": symbol, "token": api_key})
    except httpx.HTTPError as e:
        logger.warning(f"Finnhub quote request failed for {symbol}: {e}")
        raise QuoteError("Could not reach the price provider. Try again shortly.", 502) from e
    finally:
        if owns_client:
            await client.aclose()

    if resp.status_code == 429:
        raise QuoteError("The price provider's rate limit was reached. Try again in a minute.", 429)
    if resp.status_code in (401, 403):
        raise QuoteError("The price provider rejected the API key (or this symbol needs a paid plan).", 502)
    if resp.status_code >= 400:
        raise QuoteError(f"The price provider returned an error ({resp.status_code}).", 502)

    quote = parse_quote(symbol, resp.json() or {})
    _CACHE[symbol] = (time.monotonic(), quote)
    return quote
