import asyncio
from datetime import UTC, datetime
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import select

from backend.database import SessionLocal, init_database
from backend.errors import AppError
from backend.models import (
    ResearchObservation,
    ResearchOutcome,
    ResearchScan,
    ScanHistory,
    User,
)
from backend.services import research_prices as prices
from backend.services.research_outcomes import evaluate_scan, get_outcomes


def test_owned_forward_evaluation(monkeypatch):
    init_database()
    with SessionLocal() as db:
        owner = User(email="forward@example.com", password_hash="unused")
        db.add(owner)
        db.flush()
        scan = ScanHistory(
            user_id=owner.id,
            criteria={},
            duration_seconds=0,
            created_at=datetime(2025, 1, 3, 17, tzinfo=UTC),
        )
        db.add(scan)
        db.flush()
        db.add(ResearchScan(scan_id=scan.id, source="screen", model_version="v1", weights={}))
        db.flush()
        for i, status in enumerate(("matched", "rejected", "error", "insufficient_data")):
            db.add(
                ResearchObservation(
                    scan_id=scan.id,
                    ticker=f"T{i}",
                    position=i,
                    status=status,
                    passed_criteria=[],
                    failed_criteria=[],
                    unevaluated_criteria=[],
                )
            )
        db.commit()
        fetch = AsyncMock(
            side_effect=[
                prices.PriceError("SPY missing", False),
                (100, 104),
                (100, 102),
                prices.PriceError("delisted", False),
            ]
        )
        monkeypatch.setattr(prices, "fetch_prices", fetch)
        with pytest.raises(AppError):
            asyncio.run(evaluate_scan(db, User(id="other"), scan.id))
        monkeypatch.setattr(prices, "market_ready", lambda *args: False)
        pending = asyncio.run(evaluate_scan(db, owner, scan.id))
        assert [x["ticker"] for x in pending] == ["T0", "T1"]
        assert all(x["status"] == "pending" and x["direction"] is None for x in pending)
        fetch.assert_not_awaited()
        monkeypatch.setattr(prices, "market_ready", lambda *args: True)
        retry = asyncio.run(evaluate_scan(db, owner, scan.id))
        assert [x["status"] for x in retry] == ["retry", "retry"]
        assert fetch.await_count == 1
        rows = asyncio.run(evaluate_scan(db, owner, scan.id))
        first, second = rows
        assert first["direction"] == "up" and first["excess_return"] == pytest.approx(-2)
        assert first["reason"] is None and first["status"] == "completed"
        assert second["status"] == "unavailable" and second["stock_return"] is None
        assert rows == asyncio.run(evaluate_scan(db, owner, scan.id))
        assert rows == get_outcomes(db, owner, scan.id)
        assert fetch.await_count == 4
        assert len(db.scalars(select(ResearchOutcome).filter_by(scan_id=scan.id)).all()) == 2
