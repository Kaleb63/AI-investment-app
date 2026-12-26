"""Exercise performance reads through saved synthetic screens and outcome rows."""

from datetime import date
from unittest.mock import AsyncMock

from fastapi.testclient import TestClient

from backend.database import SessionLocal
from backend.errors import ProviderError
from backend.main import create_app
from backend.models import ResearchOutcome
from backend.services import research_prices
from backend.services.research_outcomes import VERSION
from backend.services.scoring_service import DEFAULT_WEIGHTS, RESEARCH_MODEL_VERSION
from backend.services.screening_service import screening_service
from backend.tests.test_auth_api import register_and_login
from backend.tests.test_screener import FakeMarketData, make_metrics

URL = "/research/performance"


def outcome(scan_id, ticker, gain=10, *, version=VERSION, benchmark="SPY", sessions=21):
    return ResearchOutcome(
        scan_id=scan_id,
        ticker=ticker,
        evaluation_version=version,
        benchmark=benchmark,
        horizon_sessions=sessions,
        data_source=research_prices.PRICE_SOURCE,
        status="completed",
        entry_date=date(2025, 1, 6),
        exit_date=date(2025, 2, 6),
        stock_return=gain,
        benchmark_return=3,
        excess_return=gain - 3,
    )


def test_performance_only_reads_authenticated_profiles_saved_evidence(monkeypatch):
    market = FakeMarketData(
        {
            "AAPL": make_metrics("AAPL", pe_ratio=20, **{"52_week_return": -5}),
            "MSFT": make_metrics("MSFT", pe_ratio=45),
            "PART": make_metrics("PART", pe_ratio=None),
            "FAIL": ProviderError("finnhub_error", "offline", 502),
        }
    )
    monkeypatch.setattr(screening_service, "market_data", market)
    fetch = AsyncMock(side_effect=AssertionError("A performance read must never fetch prices"))
    monkeypatch.setattr(research_prices, "fetch_prices", fetch)
    with TestClient(create_app()) as client:
        owner = register_and_login(client, "performance")
        other = register_and_login(client, "performance-other")
        assert client.get(URL).status_code == 401
        assert client.get(URL + "?decision=unknown", headers=owner).status_code == 422
        saved = client.post(
            "/screen",
            headers=owner,
            json={"tickers": list(market.values), "max_pe_ratio": 30},
        ).json()
        assert saved["matching_stocks"][0]["score"]["overall_score"] == 86
        scan_id = saved["scan_id"]
        with SessionLocal() as db:
            db.add_all([outcome(scan_id, "AAPL"), outcome(scan_id, "MSFT", gain=3)])
            db.commit()

        empty = client.get(URL, headers=other).json()
        assert empty["total"] == 0 and empty["by_model"] == []
        assert empty["overall"]["avg_excess"] is None and empty["overall"]["win_rate"] is None

        result = client.get(URL, headers=owner).json()
        assert result["total"] == 4
        assert result["insufficient_data"] == result["errors"] == 1
        assert result["overall"] == {
            "completed": 2,
            "overlapping": 2,
            "pending": 0,
            "retry": 0,
            "unavailable": 0,
            "avg_return": 6.5,
            "avg_benchmark": 3,
            "avg_excess": 3.5,
            "win_rate": 50,
        }
        (model,) = result["by_model"]
        assert model["model_version"] == RESEARCH_MODEL_VERSION
        assert model["weights"] == DEFAULT_WEIGHTS.model_dump()
        matched = client.get(URL + "?decision=matched", headers=owner).json()
        assert matched["total"] == 4 and matched["errors"] == matched["insufficient_data"] == 1
        assert matched["by_decision"] == [{"decision": "matched", **matched["overall"]}]
        band = next(row for row in matched["by_score"] if row["band"] == "80–89")
        assert band["completed"] == 1 and band["overlapping"] == 0
        assert band["avg_excess"] == 7 and band["win_rate"] == 100
        rejected = client.get(URL + "?decision=rejected", headers=owner).json()
        assert rejected["overall"]["win_rate"] == 0
        assert rejected["overall"]["avg_excess"] == 0
        assert len(market.requests) == 4
        fetch.assert_not_called()


def test_performance_joins_only_compatible_outcomes_by_scan_and_ticker(monkeypatch):
    tickers = ["AAPL", "OLD", "SHORT", "OTHER", "NEW"]
    market = FakeMarketData({ticker: make_metrics(ticker) for ticker in tickers})
    monkeypatch.setattr(screening_service, "market_data", market)
    with TestClient(create_app()) as client:
        owner = register_and_login(client, "performance-versions")
        saved = client.post("/screen", headers=owner, json={"tickers": tickers}).json()
        scan_id = saved["scan_id"]
        custom = DEFAULT_WEIGHTS.model_dump() | {"valuation": 30, "growth": 15}
        client.post("/screen", headers=owner, json={"tickers": ["AAPL"], "weights": custom})
        with SessionLocal() as db:
            db.add_all(
                [
                    outcome(scan_id, "AAPL"),
                    outcome(scan_id, "AAPL", gain=99, version="old"),
                    outcome(scan_id, "OLD", version="old"),
                    outcome(scan_id, "SHORT", sessions=5),
                    outcome(scan_id, "OTHER", benchmark="QQQ"),
                ]
            )
            db.commit()

        result = client.get(URL, headers=owner).json()
        assert result["total"] == 6
        assert result["overall"]["completed"] == 1
        assert result["overall"]["pending"] == 5
        assert result["overall"]["avg_return"] == 10
        assert len(result["by_model"]) == 2
        other_model = next(row for row in result["by_model"] if row["weights"] == custom)
        assert other_model["pending"] == 1 and other_model["avg_return"] is None
