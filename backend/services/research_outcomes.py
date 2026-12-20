"""Evaluate saved observations without recomputing any original model inputs."""

from collections.abc import Callable
from datetime import UTC, datetime
from time import monotonic

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from backend.errors import AppError
from backend.models import ResearchObservation, ResearchOutcome, ResearchScan, ScanHistory, User
from backend.services import research_prices as prices
from backend.services.scan_history_service import scan_time

# Includes the benchmark, horizon, adjusted-price definition and entry rule.
VERSION = "spy-21-v1"


def get_outcomes(db: Session, user: User, scan_id: str) -> list[dict]:
    """Include pending observations even before the first refresh. Never fetch prices here."""
    created = db.scalar(
        select(ScanHistory.created_at)
        .join(ResearchScan)
        .where(ScanHistory.id == scan_id, ScanHistory.user_id == user.id)
    )
    if created is None:
        raise AppError("snapshot_not_found", "Scan snapshot was not found", 404)
    tickers = db.scalars(
        select(ResearchObservation.ticker)
        .where(
            ResearchObservation.scan_id == scan_id,
            ResearchObservation.status.in_(("matched", "rejected")),
        )
        .order_by(ResearchObservation.position)
    ).all()
    saved = {}
    for record in db.execute(
        select(ResearchOutcome.__table__).where(
            ResearchOutcome.scan_id == scan_id,
            ResearchOutcome.evaluation_version == VERSION,
        )
    ).mappings():
        row = dict(record)
        row.pop("scan_id")
        if row["evaluated_at"]:
            row["evaluated_at"] = scan_time(row["evaluated_at"])
        saved[row["ticker"]] = row
    if len(saved) < len(tickers):
        entry, exit_date = prices.evaluation_dates(scan_time(created))
        for ticker in tickers:
            saved.setdefault(
                ticker,
                dict(
                    ticker=ticker,
                    evaluation_version=VERSION,
                    benchmark="SPY",
                    horizon_sessions=21,
                    data_source=prices.PRICE_SOURCE,
                    status="pending",
                    entry_date=entry,
                    exit_date=exit_date,
                    entry_price=None,
                    exit_price=None,
                    benchmark_entry_price=None,
                    benchmark_exit_price=None,
                    stock_return=None,
                    benchmark_return=None,
                    excess_return=None,
                    direction=None,
                    reason=None,
                    evaluated_at=None,
                ),
            )
    return [saved[ticker] for ticker in tickers]


async def evaluate_scan(
    db: Session, user: User, scan_id: str, *, cache: dict | None = None,
    active: Callable[[], bool] | None = None, timeout: float | None = None,
) -> list[dict]:
    """Refresh one scan. Share exact-date price pairs and failures only within this run."""
    rows = get_outcomes(db, user, scan_id)
    # Release the read transaction before making provider requests.
    db.commit()
    if cache is None:
        cache = {}

    async def pair(ticker, entry, end):
        key = ticker, entry, end
        if key not in cache:
            try:
                cache[key] = await prices.fetch_prices(*key)
            except prices.PriceError as exc:
                cache[key] = exc
        result = cache[key]
        if isinstance(result, prices.PriceError):
            raise result
        return result

    changes = []
    deadline = monotonic() + timeout if timeout else None
    now = datetime.now(UTC)
    # Give previously unattempted tickers a turn even during repeated provider outages.
    for row in sorted(rows, key=lambda item: item["status"] == "retry"):
        if (deadline and monotonic() >= deadline) or (active and not active()):
            break
        if row["status"] not in ("retry", "pending"):
            continue
        entry, end = row["entry_date"], row["exit_date"]
        if not prices.market_ready(end, now):
            continue
        spy = None
        try:
            spy = await pair("SPY", entry, end)
            stock = await pair(row["ticker"], entry, end)
            gain, baseline, excess, direction = prices.calculate_returns(stock, spy)
        except prices.PriceError as exc:
            row.update(
                status="retry" if spy is None or exc.retryable else "unavailable", reason=str(exc)
            )
        else:
            row.update(
                status="completed",
                entry_price=stock[0],
                exit_price=stock[1],
                benchmark_entry_price=spy[0],
                benchmark_exit_price=spy[1],
                stock_return=gain,
                benchmark_return=baseline,
                excess_return=excess,
                direction=direction,
                reason=None,
            )
        row.update(evaluated_at=datetime.now(UTC), data_source=prices.PRICE_SOURCE)
        changes.append(dict(scan_id=scan_id, **row))
        if len(changes) == 20:
            _persist(db, changes)
            changes.clear()

    if changes:
        _persist(db, changes)
    return get_outcomes(db, user, scan_id)


def _persist(db: Session, changes: list[dict]) -> None:
    # A simultaneous manual and scheduled refresh must never overwrite a settled observation.
    table = ResearchOutcome.__table__
    insert = sqlite_insert if db.get_bind().dialect.name == "sqlite" else pg_insert
    stmt = insert(table)
    db.execute(
        stmt.on_conflict_do_update(
            index_elements=list(table.primary_key),
            set_={c.name: stmt.excluded[c.name] for c in table.c if not c.primary_key},
            where=(table.c.status == "pending") | (table.c.status == "retry"),
        ),
        changes,
    )
    db.commit()
