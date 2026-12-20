from datetime import UTC, datetime

from sqlalchemy import insert, select
from sqlalchemy.orm import Session

from backend.errors import AppError
from backend.models import ResearchObservation, ResearchScan, ScanHistory, User
from backend.schemas.screen import (
    MatchingStock,
    RejectedStock,
    ScanSnapshot,
    ScreenRequest,
    ScreenResponse,
    ScreenSource,
    UnavailableStock,
)
from backend.services.scoring_service import DEFAULT_WEIGHTS, RESEARCH_MODEL_VERSION


def scan_time(value: datetime) -> datetime:
    """Restore the UTC offset SQLite drops from ScanHistory's UTC timestamps."""
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def _observation(stock: MatchingStock | UnavailableStock) -> dict:
    """Keep only scoring evidence, including partial inputs when a rule was unavailable."""
    status = "matched"
    failed, missing = [], []
    reason = None
    if isinstance(stock, UnavailableStock):
        status = stock.status
        failed, missing = stock.failed_criteria, stock.missing_criteria
        reason = stock.reason
    elif isinstance(stock, RejectedStock):
        status = "rejected"
        failed, missing = stock.failed_criteria, stock.unevaluated_criteria
    return {
        "ticker": stock.ticker,
        "status": status,
        "metrics": stock.metrics.model_dump(by_alias=True) if stock.metrics else None,
        "score": stock.score.model_dump() if stock.score else None,
        "passed_criteria": stock.passed_criteria,
        "failed_criteria": [rule.model_dump() for rule in failed],
        "unevaluated_criteria": [rule.model_dump() for rule in missing],
        "reason": reason,
    }


def save_scan(
    db: Session,
    user: User | None,
    request: ScreenRequest,
    result: ScreenResponse,
    source: ScreenSource,
) -> str | None:
    """Commit a summary and all profile observations together, returning the private ID.

    Guest scans retain only their summary. Never fetch new data or rescore a ticker.
    A failed write leaves no committed portion of the scan.
    """
    record = ScanHistory(
        user_id=user.id if user else None,
        criteria=result.criteria.model_dump(exclude_none=True),
        stocks_analyzed=result.summary.successfully_analyzed,
        matches=result.summary.matched,
        failures=result.summary.unavailable + result.summary.errored,
        duration_seconds=result.performance.duration_seconds,
        result_summary=result.summary.model_dump(),
    )
    db.add(record)
    if user is None:
        db.commit()
        return None

    # Live results are grouped by outcome. Restore the normalized request order.
    stocks = {
        stock.ticker: stock
        for group in (result.matching_stocks, result.rejected_stocks, result.unavailable_stocks)
        for stock in group
    }
    db.flush()
    db.add(
        ResearchScan(
            scan_id=record.id,
            source=source,
            model_version=RESEARCH_MODEL_VERSION,
            weights=(request.weights or DEFAULT_WEIGHTS).model_dump(),
        )
    )
    db.flush()
    db.execute(
        insert(ResearchObservation.__table__),
        [
            {"scan_id": record.id, "position": index, **_observation(stocks[ticker])}
            for index, ticker in enumerate(request.tickers)
        ],
    )
    db.commit()
    return record.id


def load_snapshot(db: Session, user: User, scan_id: str) -> ScanSnapshot:
    """Return the owner's saved evidence in input order. Unknown and older scans give 404."""
    row = db.execute(
        select(ScanHistory, ResearchScan)
        .join(ResearchScan)
        .where(ScanHistory.id == scan_id, ScanHistory.user_id == user.id)
    ).one_or_none()
    if row is None:
        raise AppError("snapshot_not_found", "Scan snapshot was not found", 404)
    record, scan = row
    observations = db.scalars(
        select(ResearchObservation)
        .where(ResearchObservation.scan_id == scan.scan_id)
        .order_by(ResearchObservation.position)
    )
    return ScanSnapshot(
        scan_id=scan.scan_id,
        created_at=scan_time(record.created_at),
        source=scan.source,
        model_version=scan.model_version,
        weights=scan.weights,
        criteria=record.criteria,
        summary=record.result_summary,
        observations=list(observations),
    )
