import asyncio
import json
from copy import deepcopy
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from unittest.mock import AsyncMock

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from backend.config import settings
from backend.errors import ProviderError
from backend.main import app
from backend.schemas.auto_investing import AutoInvestingRequest
from backend.services.auto_investing_service import AutoInvestingService, auto_investing_service
from backend.services.cache import MemoryTTLCache
from backend.services.financial_data_service import normalize_financials
from backend.services.financial_screening_service import screen_financials
from backend.services.finnhub_service import FinnhubService
from backend.services.stock_universe_service import StockUniverseService
from backend.tests.test_auth_api import register_and_login

AS_OF = date(2026, 12, 10)
FIXTURE = Path(__file__).parent / "fixtures" / "financials_reported_synthetic.json"


@pytest.fixture
def filings():
    return json.loads(FIXTURE.read_text())


def fact(payload, concept, period=0):
    return next(
        row
        for rows in payload["data"][period]["report"].values()
        for row in rows
        if row["concept"] == "us-gaap_" + concept
    )


def evaluate(payload, as_of=AS_OF):
    return screen_financials(normalize_financials("TEST", payload, as_of=as_of))


def rule(payload, key):
    return next(item for item in evaluate(payload).rules if item.key == key)


def test_synthetic_filing_passes_financials_without_investment_eligibility(filings):
    result = evaluate(filings)
    assert result.financial_requirements_passed and result.advances_to_research
    assert not result.investment_eligible
    assert len(result.rules) == 5
    assert result.financials.current_assets.accession == "synthetic-current"
    assert result.financials.current_assets.period_end == date(2025, 12, 31)
    assert result.financials.current_assets.unit == "USD"
    assert result.rules[0].value == 2


@pytest.mark.parametrize(
    "concept,value,key,status",
    [
        ("AssetsCurrent", 100, "current_ratio", "failed"),
        ("AssetsCurrent", "100.00001", "current_ratio", "passed"),
        ("AssetsCurrent", -1, "current_ratio", "invalid"),
        ("LiabilitiesCurrent", 0, "current_ratio", "invalid"),
        ("LiabilitiesCurrent", -1, "current_ratio", "invalid"),
        ("OperatingIncomeLoss", 15, "operating_margin", "failed"),
        ("OperatingIncomeLoss", "15.00001", "operating_margin", "passed"),
        ("RevenueFromContractWithCustomerExcludingAssessedTax", 0, "operating_margin", "invalid"),
        ("NetCashProvidedByUsedInOperatingActivities", 10, "positive_fcf", "failed"),
        ("NetCashProvidedByUsedInOperatingActivities", 40, "fcf_growth", "failed"),
        ("NetCashProvidedByUsedInOperatingActivities", "40.00001", "fcf_growth", "passed"),
        ("PaymentsOfDividends", 40, "dividend_coverage", "passed"),
        ("PaymentsOfDividends", "40.00001", "dividend_coverage", "failed"),
        ("PaymentsOfDividends", 0, "dividend_coverage", "passed"),
        ("PaymentsOfDividends", -5, "dividend_coverage", "invalid"),
        ("PaymentsToAcquirePropertyPlantAndEquipment", -10, "positive_fcf", "invalid"),
    ],
)
def test_mandatory_financial_boundaries(filings, concept, value, key, status):
    fact(filings, concept)["value"] = value
    assert rule(filings, key).status == status


@pytest.mark.parametrize("prior_ocf", [10, 0, -10])
def test_growth_requires_positive_prior_base(filings, prior_ocf):
    fact(filings, "NetCashProvidedByUsedInOperatingActivities", 1)["value"] = prior_ocf
    assert rule(filings, "fcf_growth").status == "invalid"


def test_absent_dividends_are_unknown_and_common_only_is_insufficient(filings):
    dividends = fact(filings, "PaymentsOfDividends")
    filings["data"][0]["report"]["cf"].remove(dividends)
    assert rule(filings, "dividend_coverage").status == "missing"
    dividends["concept"] = "us-gaap_PaymentsOfDividendsCommonStock"
    filings["data"][0]["report"]["cf"].append(dividends)
    assert rule(filings, "dividend_coverage").status == "missing"


@pytest.mark.parametrize(
    "changes",
    [
        {"unit": "EUR"},
        {"scale": 6},
        {"value": "NaN"},
        {"value": "Infinity"},
        {"value": True},
        {"value": None},
        {"value": "not-a-number"},
        {"value": "1e100"},
        {"dimensions": {"segment": "Europe"}},
        {"endDate": "2024-12-31"},
    ],
)
def test_ambiguous_or_invalid_facts_cannot_pass(filings, changes):
    fact(filings, "AssetsCurrent").update(changes)
    assert rule(filings, "current_ratio").status == "invalid"


def test_duplicate_fact_conflicts_and_unsupported_extensions(filings):
    duplicate = deepcopy(fact(filings, "AssetsCurrent"))
    duplicate["value"] = 900
    filings["data"][0]["report"]["bs"].append(duplicate)
    assert rule(filings, "current_ratio").status == "invalid"
    for row in filings["data"][0]["report"]["bs"]:
        row["concept"] = row["concept"].replace("us-gaap_", "company_")
    assert rule(filings, "current_ratio").status == "missing"


def test_dates_staleness_and_prior_comparability(filings):
    end = date(2025, 12, 31)
    fresh = evaluate(filings, end + timedelta(days=settings.financial_statement_max_age_days))
    assert fresh.status == "passed"
    stale = evaluate(filings, end + timedelta(days=settings.financial_statement_max_age_days + 1))
    assert stale.status == "stale"
    filings["data"][1]["startDate"] = "2024-04-01"
    assert rule(filings, "fcf_growth").status == "invalid"


@pytest.mark.parametrize(
    "field,value",
    [
        ("startDate", None),
        ("filedDate", None),
        ("filedDate", "2025-01-01"),
        ("startDate", "2025-10-01"),
    ],
)
def test_invalid_annual_dates(filings, field, value):
    filings["data"][0][field] = value
    assert rule(filings, "current_ratio").status == "invalid"


def test_newest_amendment_is_selected_without_becoming_prior_year(filings):
    amendment = deepcopy(filings["data"][0])
    amendment.update(form="10-K/A", filedDate="2026-03-01", accessNumber="amendment")
    amendment["report"]["bs"][0]["value"] = 100
    filings["data"].append(amendment)
    result = evaluate(filings)
    assert result.rules[0].status == "failed"
    assert result.financials.current_assets.accession == "amendment"
    assert result.financials.prior_operating_cash_flow.accession == "synthetic-prior"


def test_future_filings_are_excluded_and_missing_prior_is_not_substituted(filings):
    filings["data"][0]["filedDate"] = "2027-01-01"
    result = evaluate(filings)
    assert result.financials.operating_cash_flow.accession == "synthetic-prior"
    assert not result.financial_requirements_passed
    filings["data"] = []
    assert evaluate(filings).status == "missing"


@pytest.mark.parametrize("payload", [None, [], {}, {"data": {}}, {"symbol": "WRONG", "data": []}])
def test_invalid_provider_shape(payload):
    with pytest.raises(ProviderError):
        normalize_financials("TEST", payload, as_of=AS_OF)


@pytest.mark.parametrize(
    "payload",
    [
        {"tickers": []},
        {"tickers": ["BAD SYMBOL"]},
        {"limit": 0},
        {"offset": -1},
        {"limit": True},
        {"limit": 26},
        {"tickers": ["TEST"], "offset": 0},
        {"tickers": ["TEST"], "limit": 2},
        {"unexpected": 1},
    ],
)
def test_scan_input_validation(payload):
    with pytest.raises(ValidationError):
        AutoInvestingRequest(**payload)


def test_ticker_normalization():
    assert AutoInvestingRequest(tickers=[" test ", "TEST"]).tickers == ["TEST"]


class FakeProvider:
    def __init__(self, filings):
        self.filings = filings
        self.active = self.maximum_active = 0
        self.calls = []

    async def get_symbols(self, exchange="US"):
        return [
            {"symbol": ticker, "type": kind, "currency": "USD"}
            for ticker, kind in [
                ("AAA", "Common Stock"),
                ("TEST", "Common Stock"),
                ("ZZZ", "Common Stock"),
                ("AAA", "Common Stock"),
                ("ETF", "ETP"),
            ]
        ]

    async def get_financials_reported(self, ticker):
        self.calls.append(ticker)
        self.active += 1
        self.maximum_active = max(self.maximum_active, self.active)
        try:
            await asyncio.sleep(0)
            if ticker == "ZZZ":
                raise ProviderError("test_error", "Private provider URL with token", 502)
            return {**self.filings, "symbol": ticker}
        finally:
            self.active -= 1


def make_service(filings, monkeypatch):
    class FixedClock:
        @staticmethod
        def now(tz):
            return datetime(2026, 12, 10, tzinfo=UTC)

    monkeypatch.setattr("backend.services.auto_investing_service.datetime", FixedClock)
    provider = FakeProvider(filings)
    return AutoInvestingService(provider, StockUniverseService(provider)), provider


def test_universe_paging_and_failure_isolation(filings, monkeypatch):
    service, provider = make_service(filings, monkeypatch)
    first = asyncio.run(service.scan(AutoInvestingRequest(limit=2)))
    assert [item.ticker for item in first.results] == ["AAA", "TEST"]
    assert first.next_offset == 2 and first.total_available == 3
    second = asyncio.run(service.scan(AutoInvestingRequest(limit=2, offset=2)))
    assert second.next_offset is None and second.results[0].status == "provider_error"
    assert "token" not in second.model_dump_json()
    explicit = asyncio.run(service.scan(AutoInvestingRequest(tickers=["TEST", "ZZZ", "ETF"])))
    assert [item.status for item in explicit.results] == ["passed", "provider_error", "invalid"]
    assert "ETF" not in provider.calls
    assert provider.maximum_active <= settings.finnhub_max_concurrency
    empty = asyncio.run(service.scan(AutoInvestingRequest(offset=99)))
    assert empty.processed_count == 0 and empty.next_offset is None


def test_timeout_and_cancellation_clean_up_workers(filings, monkeypatch):
    service, provider = make_service(filings, monkeypatch)
    cancelled = []

    async def slow(ticker):
        try:
            await asyncio.sleep(30)
        finally:
            cancelled.append(ticker)

    monkeypatch.setattr(provider, "get_financials_reported", slow)
    # Frozen settings are overridden and restored through a replacement settings object.
    from dataclasses import replace

    monkeypatch.setattr(
        "backend.services.auto_investing_service.settings",
        replace(settings, scan_timeout_seconds=0.02),
    )
    result = asyncio.run(service.scan(AutoInvestingRequest(tickers=["TEST"])))
    assert result.results[0].error_code == "scan_timeout"
    assert cancelled == ["TEST"]

    async def cancel_scan():
        task = asyncio.create_task(service.scan(AutoInvestingRequest(tickers=["TEST"])))
        await asyncio.sleep(0.005)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(cancel_scan())
    assert cancelled == ["TEST", "TEST"]


def test_api_requires_authentication_and_persists_owner_snapshot(filings, monkeypatch):
    service, _ = make_service(filings, monkeypatch)
    monkeypatch.setattr(auto_investing_service, "scan", service.scan)
    with TestClient(app) as client:
        assert client.post("/auto-investing/scan", json={"limit": 2}).status_code == 401
        owner = register_and_login(client, "financial-owner")
        other = register_and_login(client, "financial-other")
        response = client.post("/auto-investing/scan", json={"tickers": ["TEST"]}, headers=owner)
        assert response.status_code == 200, response.text
        result = response.json()
        scan_id = result["scan_id"]
        assert result["results"][0]["financial_requirements_passed"]
        assert not result["results"][0]["investment_eligible"]
        assert client.get(f"/auto-investing/scans/{scan_id}", headers=owner).json() == result
        assert client.get(f"/auto-investing/scans/{scan_id}", headers=other).status_code == 404
        assert client.get(f"/auto-investing/scans/{scan_id}").status_code == 401
        assert client.get("/auto-investing/scans/not-found", headers=owner).status_code == 404


def test_finnhub_statement_contract_cache_and_retry_pacing(filings, monkeypatch):
    from dataclasses import replace

    monkeypatch.setattr(
        "backend.services.finnhub_service.settings", replace(settings, finnhub_api_key="test-key")
    )
    calls = []

    async def handler(request):
        calls.append(request)
        assert request.url.params["freq"] == "annual"
        assert request.url.params["symbol"] == "TEST"
        if len(calls) == 1:
            return httpx.Response(429, headers={"Retry-After": "0"})
        return httpx.Response(200, json=filings)

    async def run():
        async with httpx.AsyncClient(
            transport=httpx.MockTransport(handler), base_url="https://example.test"
        ) as client:
            service = FinnhubService(MemoryTTLCache(), client)
            pace = AsyncMock()
            monkeypatch.setattr(service, "_pace_statement_request", pace)
            first = await service.get_financials_reported("test")
            second = await service.get_financials_reported("TEST")
            assert first == second == filings
            assert pace.await_count == 2 and len(calls) == 2

    asyncio.run(run())


def test_statement_pacing_spaces_attempts(monkeypatch):
    from types import SimpleNamespace

    from backend.services import finnhub_service as module

    now = [0.0]
    waits = []

    async def sleep(delay):
        waits.append(delay)
        now[0] += delay

    monkeypatch.setattr(module, "clock", SimpleNamespace(monotonic=lambda: now[0]))
    monkeypatch.setattr(
        module,
        "asyncio",
        SimpleNamespace(
            Semaphore=asyncio.Semaphore,
            Lock=asyncio.Lock,
            sleep=sleep,
        ),
    )
    service = FinnhubService(MemoryTTLCache())

    async def run():
        await service._pace_statement_request()
        await service._pace_statement_request()
        await service._pace_statement_request()

    asyncio.run(run())
    assert waits == [0, 2, 2]
