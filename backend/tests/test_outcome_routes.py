import asyncio
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock

from fastapi.testclient import TestClient

from backend.database import SessionLocal
from backend.main import app
from backend.models import ScanHistory
from backend.services import research_prices, research_runner
from backend.services.screening_service import screening_service
from backend.tests.test_auth_api import register_and_login
from backend.tests.test_screener import FakeMarketData, make_metrics


def test_owner_only_catch_up_and_manual_refresh(monkeypatch):
    market = FakeMarketData({"TRACK": make_metrics("TRACK")})
    monkeypatch.setattr(screening_service, "market_data", market)
    prices = AsyncMock(side_effect=[(100, 105), (100, 103)])
    monkeypatch.setattr(research_prices, "fetch_prices", prices)
    with TestClient(app) as client:
        owner = register_and_login(client, "outcome-runner")
        other = register_and_login(client, "outcome-private")
        scan = client.post("/screen", headers=owner, json={"tickers": ["TRACK"]}).json()
        scan_id = scan["scan_id"]
        url = f"/scan_history/{scan_id}/outcomes"
        for request in (client.get, client.post):
            assert request(url).status_code == 401
            assert request(url, headers=other).status_code == 404
            assert request(url, headers=owner).json()[0]["status"] == "pending"
        with SessionLocal() as db:
            record = db.get(ScanHistory, scan_id)
            owner_id = record.user_id
            record.created_at = datetime(2024, 1, 3, 15, tzinfo=UTC)
            db.commit()
        now = datetime.now(UTC)
        assert research_runner.due_scans(owner_id, now) == [scan_id]
        assert client.get(url, headers=owner).json()[0]["stock_return"] is None
        prices.assert_not_awaited()
        asyncio.run(research_runner.catch_up(owner_id))
        prices.assert_not_awaited()
        monkeypatch.setattr(research_runner, "has_active_session", lambda uid: uid == owner_id)
        asyncio.run(research_runner.catch_up(owner_id))
        assert research_runner.due_scans(owner_id, now) == []
        result, = client.post(url, headers=owner).json()
        assert result["direction"] == "up"
        assert result["stock_return"] == 3
        assert result["excess_return"] == -2
        assert prices.await_count == 2


def test_large_refresh_persists_across_batches(monkeypatch):
    tickers = [f"ROW{i}" for i in range(23)]
    market = FakeMarketData({ticker: make_metrics(ticker) for ticker in tickers})
    monkeypatch.setattr(screening_service, "market_data", market)
    prices = AsyncMock(return_value=(100, 97))
    monkeypatch.setattr(research_prices, "fetch_prices", prices)
    monkeypatch.setattr(research_prices, "market_ready", lambda *_: True)
    with TestClient(app) as client:
        owner = register_and_login(client, "outcome-batch")
        scan = client.post("/screen", headers=owner, json={"tickers": tickers}).json()
        url = f"/scan_history/{scan['scan_id']}/outcomes"
        rows = client.post(url, headers=owner).json()
        assert [row["ticker"] for row in rows] == tickers
        assert all(row["direction"] == "down" for row in rows)
        assert client.get(url, headers=owner).json() == rows
        assert prices.await_count == len(tickers) + 1


def test_desktop_reuses_runner_until_logout(monkeypatch):
    async def exercise():
        state = SimpleNamespace()
        finished = asyncio.Event()
        monkeypatch.setattr(research_runner, "has_active_session", lambda _: not finished.is_set())
        refresh = AsyncMock(side_effect=lambda _: finished.set())
        monkeypatch.setattr(research_runner, "catch_up", refresh)
        await research_runner.start_research_runner(state, "local")
        task = state.research_task
        await asyncio.wait_for(finished.wait(), 2)
        await research_runner.start_research_runner(state, "local")
        assert task is state.research_task
        await asyncio.wait_for(task, 2)
        refresh.assert_awaited_once_with("local")

    asyncio.run(exercise())
