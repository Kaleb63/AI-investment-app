import asyncio
from datetime import UTC, date, datetime
from types import SimpleNamespace

import httpx
import pytest

from backend.services import research_prices as prices

ENTRY = date(2025, 4, 21)
EXIT = date(2025, 5, 20)


def test_sessions_use_new_york_dates_and_skip_exchange_closures():
    # Thursday evening Eastern, followed by Good Friday and the weekend.
    assert prices.evaluation_dates(datetime(2025, 4, 18, 1, tzinfo=UTC)) == (ENTRY, EXIT)
    assert prices.evaluation_dates(datetime(2025, 4, 19, 13))[0] == ENTRY
    assert prices.evaluation_dates(datetime(2025, 4, 21, 13))[0] == date(2025, 4, 22)
    assert prices.evaluation_dates(datetime(2025, 1, 8, 16))[0] == date(2025, 1, 10)
    assert prices.evaluation_dates(datetime(2021, 12, 30, 15))[0] == date(2021, 12, 31)
    assert not prices.market_ready(EXIT, datetime(2025, 5, 20, 23, 59))
    assert prices.market_ready(EXIT, datetime(2025, 5, 21, 0, tzinfo=UTC))


def test_direction_is_absolute_not_excess():
    assert prices.calculate_returns((100, 102), (200, 208)) == (2, 4, -2, "up")
    assert prices.calculate_returns((100, 99), (200, 190)) == (-1, -5, 4, "down")
    assert prices.calculate_returns((100, 100), (200, 202)) == (0, 1, -1, "flat")


@pytest.fixture
def provider(monkeypatch):
    monkeypatch.setattr(prices, "settings", SimpleNamespace(tiingo_api_key="mock"))
    monkeypatch.setattr(prices, "_retry_after", 0)
    monkeypatch.setattr(prices, "_market_today", lambda: date(2025, 5, 23))
    responses = []

    async def get(self, url, *, params, headers):
        assert params == {"startDate": ENTRY.isoformat(), "endDate": EXIT.isoformat()}
        assert headers["Authorization"] == "Token mock"
        assert "mock" not in url
        return responses.pop(0)

    monkeypatch.setattr(httpx.AsyncClient, "get", get)
    return responses


def test_split_and_dividend_adjusted_prices(provider):
    provider.append(
        httpx.Response(
            200,
            json=[
                {"date": "2025-04-21T00:00:00Z", "close": 200, "adjClose": 99},
                {"date": "2025-05-20T00:00:00Z", "close": 101, "adjClose": 101},
            ],
        )
    )
    assert asyncio.run(prices.fetch_prices("ABC", ENTRY, EXIT)) == (99, 101)


@pytest.mark.parametrize(
    ("status", "rows", "retryable"),
    [
        (404, {}, False),
        (
            200,
            [{"date": "2025-04-21", "adjClose": 30}, {"date": "2025-05-19", "adjClose": 3}],
            False,
        ),
        (200, [{"date": "2025-04-21", "close": 30}], True),
        (200, [{"date": "2025-04-21", "adjClose": 0}], True),
        (503, {}, True),
    ],
)
def test_missing_or_invalid_data(provider, status, rows, retryable):
    provider.append(httpx.Response(status, json=rows))
    with pytest.raises(prices.PriceError) as error:
        asyncio.run(prices.fetch_prices("ABC", ENTRY, EXIT))
    assert error.value.retryable is retryable


def test_delayed_exit_is_retryable(provider, monkeypatch):
    monkeypatch.setattr(prices, "_market_today", lambda: date(2025, 5, 22))
    provider.append(httpx.Response(200, json=[{"date": "2025-04-21", "adjClose": 25}]))
    with pytest.raises(prices.PriceError) as error:
        asyncio.run(prices.fetch_prices("ABC", ENTRY, EXIT))
    assert error.value.retryable


def test_rate_limit_stops_further_requests(provider):
    provider.append(httpx.Response(429))
    for ticker in ("ABC", "XYZ"):
        with pytest.raises(prices.PriceError, match="rate limit"):
            asyncio.run(prices.fetch_prices(ticker, ENTRY, EXIT))
