"""Catch up the signed-in Windows profile at launch and after each US market day."""

import asyncio
import logging
from datetime import UTC, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import and_, or_, select

from backend.database import SessionLocal
from backend.models import ResearchObservation, ResearchOutcome, ScanHistory, User
from backend.services.desktop_session import has_active_session
from backend.services.research_outcomes import VERSION, evaluate_scan
from backend.services.research_prices import evaluation_dates, market_ready
from backend.services.scan_history_service import scan_time

logger = logging.getLogger(__name__)


def due_scans(owner: str, now: datetime) -> list[str]:
    observation, result = ResearchObservation, ResearchOutcome
    query = (
        select(ScanHistory.id, ScanHistory.created_at)
        .join(observation, observation.scan_id == ScanHistory.id)
        .outerjoin(result, and_(
            result.scan_id == observation.scan_id,
            result.ticker == observation.ticker,
            result.evaluation_version == VERSION,
        ))
        .where(
            ScanHistory.user_id == owner,
            observation.status.in_(("matched", "rejected")),
            or_(result.status.is_(None), result.status.in_(("pending", "retry"))),
        )
        .distinct()
        .order_by(ScanHistory.created_at)
    )
    with SessionLocal() as db:
        return [
            key for key, created in db.execute(query)
            if market_ready(evaluation_dates(scan_time(created))[1], now)
        ]


async def catch_up(owner: str) -> None:
    cache = {}
    for scan_id in due_scans(owner, datetime.now(UTC)):
        if not has_active_session(owner):
            return
        try:
            with SessionLocal() as db:
                user = db.get(User, owner)
                if not user or not user.is_active:
                    return
                await evaluate_scan(
                    db, user, scan_id, cache=cache, active=lambda: has_active_session(owner)
                )
        except Exception:
            logger.warning("Research refresh failed for a scan. Will retry next run.")
        await asyncio.sleep(0)


async def run_daily(owner: str, wake: asyncio.Event) -> None:
    eastern = ZoneInfo("America/New_York")
    while has_active_session(owner):
        wake.clear()
        try:
            await catch_up(owner)
        except Exception:
            logger.warning("Research catch-up failed. Will retry next run.")
        now = datetime.now(eastern)
        next_run = datetime.combine(now.date(), time(20, 15), eastern)
        if next_run <= now:
            next_run += timedelta(days=1)
        try:
            await asyncio.wait_for(wake.wait(), next_run.timestamp() - now.timestamp())
        except TimeoutError:
            pass


async def start_research_runner(state, owner: str) -> None:
    """Run on the app loop after authentication. Multiple tabs share one desktop task."""
    task = getattr(state, "research_task", None)
    if task is None or task.done():
        state.research_wake = asyncio.Event()
        state.research_task = asyncio.create_task(run_daily(owner, state.research_wake))
    else:
        state.research_wake.set()
