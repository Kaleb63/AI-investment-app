"""Exercise profile research snapshots through the API with offline market and AI data."""

import asyncio
from dataclasses import replace
from unittest.mock import AsyncMock

from fastapi.testclient import TestClient
from sqlalchemy import event, select
from sqlalchemy.exc import IntegrityError

from backend.config import settings
from backend.database import SessionLocal, engine
from backend.errors import ProviderError
from backend.main import app
from backend.models import ResearchObservation, ResearchScan, ScanHistory
from backend.schemas.screen import ScreeningCriteria
from backend.services.ai_service import ai_service
from backend.services.scoring_service import DEFAULT_WEIGHTS, RESEARCH_MODEL_VERSION
from backend.services.screening_service import screening_service
from backend.tests.test_auth_api import register_and_login
from backend.tests.test_screener import FakeMarketData, make_metrics


def test_snapshot_keeps_every_outcome_order_and_original_inputs(monkeypatch):
    market = FakeMarketData(
        {
            "FAIL": make_metrics("FAIL", pe_ratio=36, current_ratio=None),
            "PART": make_metrics("PART", pe_ratio=None, eps=0, **{"52_week_return": -5}),
            "PASS": make_metrics("PASS", profit_margin=0),
            "EMPTY": {"ticker": "EMPTY"},
            "ERROR": ProviderError("finnhub_error", "private upstream details", 502),
        }
    )
    monkeypatch.setattr(screening_service, "market_data", market)
    weights = DEFAULT_WEIGHTS.model_dump() | {"valuation": 30, "growth": 15}
    payload = {
        "tickers": [" fail ", "PART", "pass", "EMPTY", "FAIL", "ERROR"],
        "weights": weights,
        "max_pe_ratio": 30,
        "min_profit_margin": 0,
        "min_current_ratio": 1,
    }
    with TestClient(app) as client:
        owner = register_and_login(client, "snapshot-owner")
        other = register_and_login(client, "snapshot-other")
        response = client.post("/screen", headers=owner, json=payload)
        assert response.status_code == 200
        result = response.json()
        assert "private upstream details" not in response.text
        assert "metrics" not in result["unavailable_stocks"][0]
        url = f"/scan_history/{result['scan_id']}"
        assert client.get(url).status_code == 401
        assert client.get(url, headers=other).status_code == 404
        assert client.get("/scan_history", headers=other).json() == []
        (summary,) = client.get("/scan_history", headers=owner).json()
        assert summary["id"] == result["scan_id"]
        assert summary["has_snapshot"] and "observations" not in summary
        assert summary["summary"] == result["summary"]
        assert summary["created_at"].endswith(("Z", "+00:00"))

        market.values["PASS"]["profit_margin"] = 53
        detail = client.get(url, headers=owner)
        assert detail.status_code == 200
        assert "private upstream details" not in detail.text
        saved = detail.json()
        assert saved["created_at"] == summary["created_at"]
        assert saved["scan_id"] == result["scan_id"]
        assert saved["model_version"] == RESEARCH_MODEL_VERSION
        assert saved["weights"] == weights
        assert saved["source"] == "screen"
        assert saved["criteria"] == result["criteria"]
        assert saved["summary"] == result["summary"]
        rows = saved["observations"]
        assert [row["ticker"] for row in rows] == list(market.values)
        assert [row["status"] for row in rows] == [
            "rejected",
            "insufficient_data",
            "matched",
            "insufficient_data",
            "error",
        ]
        failed, partial, passed, empty, error = rows
        assert failed["failed_criteria"] == result["rejected_stocks"][0]["failed_criteria"]
        assert failed["unevaluated_criteria"][0]["criterion"] == "min_current_ratio"
        assert partial["score"]["data_coverage"] == 70
        assert partial["score"]["categories"]["valuation"] is None
        assert partial["metrics"]["eps"] == 0
        assert partial["metrics"]["52_week_return"] == -5
        assert partial["unevaluated_criteria"][0]["criterion"] == "max_pe_ratio"
        assert "min_profit_margin" in partial["passed_criteria"]
        assert passed["metrics"]["profit_margin"] == 0
        assert passed["score"] == result["matching_stocks"][0]["score"]
        assert empty["score"]["overall_score"] is None
        assert empty["score"]["data_coverage"] == 0
        assert error["metrics"] is None and error["score"] is None
        assert error["reason"] == "Finnhub could not return metrics"
        assert len(market.requests) == 5

        # The same tickers on a later run create a separate observation set.
        again = client.post("/screen", headers=owner, json=payload).json()
        assert again["scan_id"] != saved["scan_id"]
        assert client.get(url, headers=owner).json() == saved


def test_invalid_provider_inputs_cannot_corrupt_an_otherwise_valid_snapshot(monkeypatch):
    market = FakeMarketData(
        {
            "AAA": make_metrics("WRONG"),
            "BBB": make_metrics("BBB", beta=float("nan")),
            "CCC": make_metrics("CCC", current_ratio=True),
            "DDD": make_metrics("DDD", beta=0),
        }
    )
    monkeypatch.setattr(screening_service, "market_data", market)
    with TestClient(app) as client:
        owner = register_and_login(client, "bad-metrics")
        result = client.post("/screen", headers=owner, json={"tickers": list(market.values)}).json()
        saved = client.get(f"/scan_history/{result['scan_id']}", headers=owner).json()
        assert saved["summary"]["errored"] == 3
        assert saved["summary"]["matched"] == 1
        for row in saved["observations"][:3]:
            assert row["score"] is None and row["metrics"] is None
            assert row["status"] == "error"
        assert saved["observations"][3]["metrics"]["beta"] == 0


def test_ai_history_keeps_interpreted_rules_without_prompt_or_explanations(monkeypatch):
    monkeypatch.setattr(
        ai_service, "parse_screening_query", AsyncMock(return_value=ScreeningCriteria(min_score=0))
    )
    monkeypatch.setattr(
        ai_service,
        "explain_screen_match",
        AsyncMock(side_effect=["optional prose", RuntimeError("offline")]),
    )
    market = FakeMarketData({ticker: make_metrics(ticker) for ticker in ("AAA", "BBB")})
    monkeypatch.setattr(screening_service, "market_data", market)
    with TestClient(app) as client:
        owner = register_and_login(client, "ai-history")
        body = {"query": "private prompt", "tickers": ["AAA", "BBB"]}
        response = client.post("/ai_screen", json=body, headers=owner).json()
        assert response["explanation_errors"] == {"BBB": "AI explanation unavailable"}
        scan_id = response["results"]["scan_id"]
        detail = client.get(f"/scan_history/{scan_id}", headers=owner)
        assert detail.status_code == 200
        assert "private prompt" not in detail.text and "optional prose" not in detail.text
        assert detail.json()["criteria"]["min_score"] == 0
        assert detail.json()["weights"] == DEFAULT_WEIGHTS.model_dump()
        assert detail.json()["source"] == "ai_screen"
        assert len(detail.json()["observations"]) == 2


def test_guest_and_legacy_scans_have_no_private_snapshot(monkeypatch):
    market = FakeMarketData({"AAA": make_metrics("AAA")})
    monkeypatch.setattr(screening_service, "market_data", market)
    with TestClient(app) as client:
        owner = register_and_login(client, "legacy")
        user_id = client.get("/auth/me", headers=owner).json()["id"]
        result = client.post("/screen", json={"tickers": ["AAA"], "min_score": 27.25})
        assert result.status_code == 200 and result.json()["scan_id"] is None
        with SessionLocal() as db:
            guest = db.scalar(
                select(ScanHistory).where(
                    ScanHistory.user_id.is_(None),
                    ScanHistory.criteria["min_score"].as_float() == 27.25,
                )
            )
            assert guest and db.get(ResearchScan, guest.id) is None
            assert db.get(ResearchObservation, (guest.id, "AAA")) is None
            legacy = ScanHistory(user_id=user_id, criteria={}, duration_seconds=1)
            db.add(legacy)
            db.commit()
        (row,) = client.get("/scan_history", headers=owner).json()
        assert row["id"] == legacy.id and not row["has_snapshot"]
        for scan_id in (legacy.id, guest.id, "nonexistent"):
            assert client.get(f"/scan_history/{scan_id}", headers=owner).status_code == 404


def test_timeout_keeps_requested_weights_even_without_a_single_score(monkeypatch):
    async def slow_metrics(_ticker):
        await asyncio.sleep(10)

    monkeypatch.setattr(screening_service.market_data, "get_clean_metrics", slow_metrics)
    monkeypatch.setattr(
        "backend.services.screening_service.settings", replace(settings, scan_timeout_seconds=0.01)
    )
    weights = DEFAULT_WEIGHTS.model_dump() | {"momentum": 0, "valuation": 35}
    with TestClient(app) as client:
        owner = register_and_login(client, "timeout")
        result = client.post(
            "/screen", json={"tickers": ["AAA"], "weights": weights}, headers=owner
        ).json()
        detail = client.get(f"/scan_history/{result['scan_id']}", headers=owner).json()
        assert detail["weights"] == weights
        (observation,) = detail["observations"]
        assert observation["status"] == "error"
        assert observation["score"] is None and observation["reason"] == "Stock scan timed out"


def test_snapshot_write_failure_does_not_commit_a_partial_scan(monkeypatch):
    market = FakeMarketData({"AAA": make_metrics("AAA")})
    monkeypatch.setattr(screening_service, "market_data", market)

    def fail_insert(conn, cursor, statement, parameters, context, executemany):
        if statement.startswith("INSERT INTO research_observations"):
            raise IntegrityError("simulated insert failure", {}, RuntimeError())

    with TestClient(app) as client:
        owner = register_and_login(client, "rollback")
        event.listen(engine, "before_cursor_execute", fail_insert)
        try:
            response = client.post("/screen", json={"tickers": ["AAA"]}, headers=owner)
        finally:
            event.remove(engine, "before_cursor_execute", fail_insert)
        assert response.status_code == 503
        assert client.get("/scan_history", headers=owner).json() == []
