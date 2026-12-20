"""Forward 21-session measurements using Tiingo's split/dividend adjusted closes."""

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from functools import lru_cache
from math import isfinite
from time import monotonic
from urllib.parse import quote
from zoneinfo import ZoneInfo

import holidays
import httpx

from backend.config import settings

PRICE_SOURCE = "tiingo_eod_adjClose"
_EASTERN = ZoneInfo("America/New_York")
_retry_after = 0.0


class PriceError(Exception):
    def __init__(self, message: str, retryable: bool):
        super().__init__(message)
        self.retryable = retryable


def _eastern(value: datetime) -> datetime:
    # SQLite timestamps are naive UTC.
    return (value if value.tzinfo else value.replace(tzinfo=UTC)).astimezone(_EASTERN)


@lru_cache(maxsize=32)
def _closures(year: int) -> frozenset[date]:
    return frozenset(holidays.financial_holidays("XNYS", years=year))


def evaluation_dates(scanned_at: datetime) -> tuple[date, date]:
    """Entry is the next NYSE session, counted as session zero."""
    day = _eastern(scanned_at).date()
    sessions = []
    while len(sessions) < 22:
        day += timedelta(days=1)
        if day.weekday() < 5 and day not in _closures(day.year):
            sessions.append(day)
    return sessions[0], sessions[-1]


def market_ready(exit_date: date, now: datetime) -> bool:
    # Tiingo publishes US EOD corrections through 8 pm ET, even on early closes.
    local = _eastern(now)
    return local.date() > exit_date or (local.date() == exit_date and local.hour >= 20)


def _market_today() -> date:
    return datetime.now(_EASTERN).date()


async def fetch_prices(ticker: str, entry: date, exit: date) -> tuple[float, float]:
    """Require both exact session dates. Never substitute raw closes or nearby bars."""
    global _retry_after
    if not settings.tiingo_api_key:
        raise PriceError("Configure TIINGO_API_KEY to retrieve adjusted prices.", True)
    if monotonic() < _retry_after:
        raise PriceError("Tiingo rate limit reached.", True)
    symbol = quote(ticker, safe="")
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            response = await client.get(
                f"https://api.tiingo.com/tiingo/daily/{symbol}/prices",
                params={"startDate": entry.isoformat(), "endDate": exit.isoformat()},
                headers={"Authorization": f"Token {settings.tiingo_api_key}"},
            )
    except httpx.HTTPError:
        raise PriceError("Tiingo price request failed.", True) from None
    if response.status_code == 429:
        delay = response.headers.get("Retry-After", "")
        _retry_after = monotonic() + (max(60, int(delay)) if delay.isdecimal() else 3600)
        raise PriceError("Tiingo rate limit reached.", True)
    if response.status_code == 404:
        raise PriceError("Ticker unavailable at Tiingo.", False)
    if response.status_code != 200:
        raise PriceError(f"Tiingo returned HTTP {response.status_code}.", True)
    try:
        rows = response.json()
        if not isinstance(rows, list):
            raise ValueError
        prices = {}
        for row in rows:
            day = date.fromisoformat(row["date"][:10])
            if day not in (entry, exit):
                continue
            price = row.get("adjClose")
            if (
                day in prices
                or type(price) not in (float, int)
                or not isfinite(price)
                or price <= 0
            ):
                raise ValueError
            prices[day] = float(price)
    except (ValueError, TypeError, KeyError, OverflowError):
        raise PriceError("Invalid Tiingo adjusted price data.", True) from None
    if entry not in prices or exit not in prices:
        # Allow delayed EOD data to settle before recording a permanent gap.
        retryable = exit not in prices and (_market_today() - exit).days < 3
        raise PriceError("Missing adjusted close on a required session.", retryable)
    return prices[entry], prices[exit]


def calculate_returns(
    stock: tuple[float, float],
    spy: tuple[float, float],
) -> tuple[float, float, float, str]:
    def change(pair: tuple[float, float]) -> Decimal:
        start, end = (Decimal(str(value)) for value in pair)
        return (end - start) * 100 / start

    actual, benchmark = change(stock), change(spy)
    direction = "up" if actual > 0 else "down" if actual < 0 else "flat"
    return float(actual), float(benchmark), float(actual - benchmark), direction
