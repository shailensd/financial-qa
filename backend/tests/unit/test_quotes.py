import httpx
import pytest

from app.config import settings
from app.services import quotes


FINNHUB_OK = {"c": 171.23, "d": 1.45, "dp": 0.854, "h": 172.0, "l": 169.5, "o": 170.1, "pc": 169.78, "t": 1765314000}


def mock_client(handler):
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


@pytest.fixture(autouse=True)
def _key_and_cache(monkeypatch):
    monkeypatch.setattr(settings, "finnhub_api_key", "test-key")
    quotes.clear_cache()
    yield
    quotes.clear_cache()


@pytest.mark.asyncio
async def test_parses_a_quote_and_sends_symbol_and_token():
    seen = {}

    def handler(request):
        seen.update(dict(request.url.params))
        return httpx.Response(200, json=FINNHUB_OK)

    q = await quotes.get_quote(" goog ", client=mock_client(handler))
    assert seen == {"symbol": "GOOG", "token": "test-key"}
    assert q.symbol == "GOOG" and q.price == 171.23
    assert q.change == 1.45 and q.change_percent == pytest.approx(0.854)
    assert (q.open, q.high, q.low, q.previous_close) == (170.1, 172.0, 169.5, 169.78)
    assert q.as_of.year >= 2025 and q.as_of.tzinfo is not None


@pytest.mark.asyncio
async def test_unknown_symbol_is_404():
    zeros = {"c": 0, "d": None, "dp": None, "h": 0, "l": 0, "o": 0, "pc": 0, "t": 0}
    with pytest.raises(quotes.QuoteError) as e:
        await quotes.get_quote("ZZZZ", client=mock_client(lambda r: httpx.Response(200, json=zeros)))
    assert e.value.status == 404 and "ZZZZ" in str(e.value)


@pytest.mark.asyncio
@pytest.mark.parametrize("status,expected", [(429, 429), (401, 502), (403, 502), (500, 502)])
async def test_provider_errors_map_to_clear_statuses(status, expected):
    with pytest.raises(quotes.QuoteError) as e:
        await quotes.get_quote("GOOG", client=mock_client(lambda r: httpx.Response(status, json={})))
    assert e.value.status == expected


@pytest.mark.asyncio
async def test_network_failure_is_502():
    def handler(request):
        raise httpx.ConnectError("down")

    with pytest.raises(quotes.QuoteError) as e:
        await quotes.get_quote("GOOG", client=mock_client(handler))
    assert e.value.status == 502


@pytest.mark.asyncio
async def test_missing_key_is_503_without_calling_out(monkeypatch):
    monkeypatch.setattr(settings, "finnhub_api_key", None)
    calls = []
    with pytest.raises(quotes.QuoteError) as e:
        await quotes.get_quote("GOOG", client=mock_client(lambda r: calls.append(r) or httpx.Response(200, json=FINNHUB_OK)))
    assert e.value.status == 503 and "FINNHUB_API_KEY" in str(e.value)
    assert calls == []


@pytest.mark.asyncio
async def test_quotes_are_cached_briefly(monkeypatch):
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(200, json=FINNHUB_OK)

    client = mock_client(handler)
    clock = [1000.0]
    monkeypatch.setattr(quotes.time, "monotonic", lambda: clock[0])
    await quotes.get_quote("GOOG", client=client)
    await quotes.get_quote("goog", client=client)
    assert len(calls) == 1                      # served from cache
    clock[0] += quotes.CACHE_TTL_SECONDS + 1
    await quotes.get_quote("GOOG", client=client)
    assert len(calls) == 2                      # expired, fetched again
