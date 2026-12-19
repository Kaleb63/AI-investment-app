"""Local, all-or-nothing import of long stock and ETF positions.

Snapshots supply shares and optional current USD prices. Activity exports must
cover the account from inception. Without intraday timestamps only end-of-day
balances can be checked. The caller must confirm completeness and reconcile the
result against the brokerage before saving. Cash is outside this import.
"""

import csv
import re
from collections.abc import Iterator
from datetime import date, datetime
from decimal import Decimal, localcontext
from io import StringIO
from typing import NoReturn

from backend.errors import AppError
from backend.schemas.common import TICKER_PATTERN

MAX_ROWS = 10_000
MAX_POSITIONS = 500
MAX_CHARACTERS = 1_048_576
_LIMIT = Decimal("1000000000000")
_NUMBER = re.compile(
    r"(?:(?:[0-9]{1,12}|[0-9]{1,3}(?:,[0-9]{3}){1,3})(?:\.[0-9]{1,12})?|\.[0-9]{1,12})"
)
_ACTIVITY = {"activity date", "instrument", "description", "trans code", "quantity"}
_CASH = {"ACH", "CDIV", "DIV", "FDIV", "INT", "MINT", "DTAX", "FEE", "GOLD", "WIRE"}
_UNSUPPORTED = re.compile(
    r"\b(?:cryptocurrency|crypto|bitcoin|ethereum|dogecoin|stock split|reverse split|"
    r"stock transfer|option contract|option exercise|option assignment)\b|"
    r"\b(?:call|put)\s+\$?\d|\$\d+(?:\.\d+)?\s+(?:call|put)\b",
    re.IGNORECASE,
)
_SNAPSHOT = "Use a current Ticker,Shares,Price snapshot instead."


def _invalid(message: str, line: int | None = None) -> NoReturn:
    """Reject the whole file without putting account details or raw CSV in the error."""
    prefix = f"Check CSV line {line}. " if line else ""
    raise AppError("invalid_holdings", prefix + message, 422) from None


def _rows(text: str) -> Iterator[tuple[int, list[str]]]:
    """Yield nonblank records with the starting physical line, including quoted newlines."""
    if not isinstance(text, str) or len(text) > MAX_CHARACTERS or "\x00" in text:
        _invalid("Choose a UTF-8 CSV file up to 1 MiB.")
    reader = csv.reader(StringIO(text.removeprefix("\ufeff"), newline=""),
                        strict=True, skipinitialspace=True)
    count = 0
    while True:
        line = reader.line_num + 1
        try:
            fields = next(reader, None)
        except csv.Error:
            _invalid("Check the CSV quoting and field lengths.", line)
        if fields is None:
            return
        row = [value.strip() for value in fields]
        if any(row):
            count += 1
            if count > MAX_ROWS + 1:
                _invalid("Choose a file with at most 10,000 data rows.", line)
            yield line, row


def _number(raw: str, line: int, field: str) -> Decimal:
    """Parse positive magnitudes exactly. Only sales may have a minus sign or S suffix."""
    if field == "price":
        raw = raw.removeprefix("$").strip()
    elif field == "sell":
        raw = raw.upper().removesuffix("S").strip()
        if raw.startswith("-"):
            raw = raw[1:]
        elif raw.startswith("(") and raw.endswith(")"):
            raw = raw[1:-1]
        else:
            raw = raw.removeprefix("+")
    else:
        raw = raw.removeprefix("+")
    if not _NUMBER.fullmatch(raw):
        _invalid(f"Enter a positive {field} value with up to 12 digits on either side.", line)
    value = Decimal(raw.replace(",", ""))
    if value <= 0:
        _invalid(f"The {field} value must be greater than zero.", line)
    return value


def _ticker(raw: str, line: int) -> str:
    """Keep the project's ticker syntax and reject currency pairs and option symbols."""
    symbol = raw.upper()
    if (
        not raw.isascii() or not TICKER_PATTERN.fullmatch(symbol) or symbol.endswith("-USD")
        or not re.fullmatch(r"[A-Z0-9]+(?:[.-][A-Z0-9]+)*", symbol)
    ):
        _invalid("Use a valid stock or ETF ticker.", line)
    return symbol


def _trade_date(raw: str, line: int, as_of: date | None) -> date:
    """Accept US or ISO dates and reject later events instead of dropping them."""
    try:
        day = datetime.strptime(raw, "%m/%d/%Y" if "/" in raw else "%Y-%m-%d").date()
    except ValueError:
        _invalid("Use MM/DD/YYYY or YYYY-MM-DD for Activity Date.", line)
    if as_of is not None and day > as_of:
        _invalid("Activity is after the selected date. Check the date or export.", line)
    return day


def _activity(
    rows: Iterator[tuple[int, dict[str, str]]], as_of: date | None
) -> dict[str, Decimal]:
    """Reconstruct share balances in date order, with purchases first within each day.

    A repeated trade with the same day, symbol, quantity, side, price and amount
    could be a distinct execution or a duplicate. Require a snapshot in that case.
    Execution prices and cash amounts never value a position.
    """
    balances: dict[str, Decimal] = {}
    trades = []
    seen = set()
    for line, row in rows:
        day = _trade_date(row["activity date"], line, as_of)
        code = row["trans code"].upper()
        raw = row["quantity"]
        if code in _CASH and (not raw or re.fullmatch(r"0+(?:\.0+)?", raw)):
            continue
        if code not in {"BUY", "SELL"} or _UNSUPPORTED.search(row["description"]):
            _invalid(f"Only stock and ETF buys and sells are supported. {_SNAPSHOT}", line)
        ticker = _ticker(row["instrument"], line)
        amount = _number(raw, line, code.lower())
        signature = (day, ticker, code, amount, row.get("price"), row.get("amount"))
        if signature in seen:
            _invalid(f"Possible duplicate trade. {_SNAPSHOT}", line)
        seen.add(signature)
        balances.setdefault(ticker, Decimal(0))
        trades.append((day, code == "SELL", line, ticker, amount))

    for _, sell, line, ticker, amount in sorted(trades):
        balances[ticker] += -amount if sell else amount
        if balances[ticker] < 0:
            _invalid(f"Sales exceed available shares. Check for missing history. {_SNAPSHOT}", line)
        if balances[ticker] >= _LIMIT:
            _invalid("Share balance exceeds the supported range.", line)
    return {ticker: shares for ticker, shares in balances.items() if shares}


def _records(
    rows: Iterator[tuple[int, list[str]]], headers: list[str], activity: bool
) -> Iterator[tuple[int, dict[str, str]]]:
    """Skip a final Robinhood disclaimer only. A malformed row never ends the import."""
    footer = False
    for line, row in rows:
        content = [field for field in row if field]
        if activity and len(content) == 1 and (
            "informational purposes only" in content[0].lower()
            or content[0].lower().startswith(("this report ", "end of report"))
        ):
            footer = True
            continue
        if not activity and headers[-1] == "price" and len(row) == len(headers) - 1:
            row.append("")
        if footer or len(row) != len(headers):
            _invalid("Check that each record has the same columns as the header.", line)
        yield line, dict(zip(headers, row, strict=True))


def parse_holdings_csv(text: str, *, as_of: date | None = None) -> dict:
    """Return the source and open positions in first-seen order with plain decimal strings.

    Snapshot aliases are Symbol for Ticker and Quantity for Shares. A missing
    price stays null. Any invalid record raises invalid_holdings (422). The date
    cutoff applies only to activity. No network, database or filesystem access.
    """
    rows = _rows(text)
    line, fields = next(rows, (1, []))
    headers = [name.lower() for name in fields]
    activity = _ACTIVITY.issubset(headers)
    if not activity:
        aliases = {"symbol": "ticker", "quantity": "shares", "current price": "price"}
        headers = [aliases.get(name, name) for name in headers]
        if set(headers) - {"price"} != {"ticker", "shares"}:
            _invalid("Use Ticker,Shares and optional Price or a Robinhood activity export.", line)
    if len(headers) != len(set(headers)) or "" in headers:
        _invalid("Give every column a unique name.", line)

    records = _records(rows, headers, activity)
    prices: dict[str, Decimal] = {}
    with localcontext() as context:
        context.prec = 32
        if activity:
            balances = _activity(records, as_of)
        else:
            balances = {}
            for line, row in records:
                ticker = _ticker(row["ticker"], line)
                if ticker in balances:
                    _invalid("Combine duplicate tickers into one snapshot row per position.", line)
                balances[ticker] = _number(row["shares"], line, "shares")
                if row.get("price"):
                    prices[ticker] = _number(row["price"], line, "price")

        if not balances:
            _invalid("No open positions found. Check your file or supply a current snapshot.")
        if len(balances) > MAX_POSITIONS:
            _invalid("Choose a file with at most 500 open positions.")
        return {
            "source": "activity" if activity else "snapshot",
            "holdings": [
                {
                    "ticker": ticker,
                    "shares": format(shares.normalize(), "f"),
                    "price": format(prices[ticker].normalize(), "f") if ticker in prices else None,
                }
                for ticker, shares in balances.items()
            ],
        }
