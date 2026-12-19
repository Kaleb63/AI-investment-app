import asyncio

from backend.errors import RateLimitError
from backend.services.portfolio_service import PortfolioService


class NoExternalMarket:
    async def get_clean_metrics(self, ticker):
        raise AssertionError("cash and preloaded demo data must not call market data")

    async def get_company_profile(self, ticker):
        raise AssertionError("preloaded demo data must not call company profile")


class NoAI:
    async def explain_portfolio(self, evidence):
        raise AssertionError("AI should not run unless requested")


def holding(ticker, value, asset_type="equity"):
    item = {
        "ticker": ticker,
        "name": ticker or "Cash",
        "type": asset_type,
        "shares": 1,
        "price": value,
        "value": value,
    }
    if asset_type == "equity":
        item["sector"] = "Technology"
        item["simulated_metrics"] = {
            "ticker": ticker,
            "pe_ratio": 15,
            "revenue_growth": 20,
            "eps_growth": 20,
            "profit_margin": 20,
            "return_on_equity": 20,
            "current_ratio": 2,
            "52_week_return": 20,
        }
    return item


def test_single_holding_is_100_percent_concentrated():
    service = PortfolioService(NoExternalMarket(), NoAI())
    result = asyncio.run(service.analyze([holding("ONE", 100)]))
    assert result.holdings[0].weight == 100
    assert result.top_3_concentration == 100
    assert result.concentration_hhi == 10000
    assert result.effective_position_count == 1


def test_multiple_holdings_cash_and_percentages():
    service = PortfolioService(NoExternalMarket(), NoAI())
    result = asyncio.run(
        service.analyze(
            [
                holding("AAA", 50),
                holding("BBB", 30),
                holding(None, 20, "cash"),
            ]
        )
    )
    assert [item.weight for item in result.holdings] == [50, 30, 20]
    assert result.top_3_concentration == 100
    assert result.asset_type_allocation == {"cash": 20, "equity": 80}
    assert result.holdings[2].analysis["status"] == "not_analyzed"


def test_unsupported_asset_and_missing_ticker_are_not_equity_scored():
    service = PortfolioService(NoExternalMarket(), NoAI())
    result = asyncio.run(
        service.analyze(
            [
                holding(None, 60, "equity"),
                holding("BOND", 40, "fixed income"),
            ]
        )
    )
    assert all(item.analysis["status"] == "not_analyzed" for item in result.holdings)


def test_missing_values_are_distinct_from_zero_and_excluded_from_allocations():
    service = PortfolioService(NoExternalMarket(), NoAI())
    missing = holding("FUND", None, "etf")
    del missing["value"]
    rows = [missing, holding(None, 25, "cash"), holding("ONE", 75), holding("ZERO", 0)]
    result = asyncio.run(service.analyze(rows, include_ai=True))
    assert result.position_count == 4
    assert result.unpriced_positions == 1
    assert result.failed_connections == 0
    assert [item.value for item in result.holdings] == [75, 25, 0, None]
    assert [item.weight for item in result.holdings] == [75, 25, 0, None]
    assert result.total_value == 100
    assert result.largest_position.ticker == "ONE"
    assert result.concentration_hhi == 6250
    assert result.asset_type_allocation == {"equity": 75, "cash": 25}
    assert result.sector_allocation == {"Technology": 75}
    assert result.ai_explanation is None


def test_unpriced_portfolio_is_distinct_from_empty_account():
    service = PortfolioService(NoExternalMarket(), NoAI())
    result = asyncio.run(service.analyze([holding("ONE", None)], include_ai=True))
    assert result.unpriced_positions == result.position_count == 1
    assert result.total_value is None
    assert result.top_3_concentration is result.top_5_concentration is None
    assert result.concentration_hhi is result.effective_position_count is None
    assert result.largest_position is result.largest_sector is None
    assert result.asset_type_allocation == result.sector_allocation == {}
    assert result.holdings[0].weight is result.holdings[0].value is None
    empty = asyncio.run(service.analyze([]))
    assert empty.position_count == empty.unpriced_positions == empty.total_value == 0
    assert empty.top_3_concentration == empty.top_5_concentration == empty.concentration_hhi == 0


def test_failed_connections_keep_known_amounts_and_skip_ai():
    service = PortfolioService(NoExternalMarket(), NoAI())
    result = asyncio.run(
        service.analyze([holding("ONE", 30)], failed_connections=2, include_ai=True)
    )
    assert result.failed_connections == 2
    assert result.unpriced_positions == 0
    assert result.total_value == 30
    assert result.ai_explanation is None


def test_requested_ai_explanation_never_receives_brokerage_account_ids():
    class AI:
        async def explain_portfolio(self, evidence):
            assert all("account_id" not in item for item in evidence["holdings"])
            return "Example"

    service = PortfolioService(NoExternalMarket(), AI())
    rows = [holding("ONE", 75), holding(None, 25, "cash")]
    for row in rows:
        row["account_id"] = "private"
    result = asyncio.run(service.analyze(rows, include_ai=True))
    assert result.ai_explanation == "Example"
    assert all(row["account_id"] == "private" for row in rows)


def live_equity(ticker):
    row = holding(ticker, 10)
    row["name"] = "Example company"
    del row["simulated_metrics"], row["sector"]
    return row


def test_invalid_equity_ticker_still_counts_without_market_requests():
    service = PortfolioService(NoExternalMarket(), NoAI())
    result = asyncio.run(service.analyze([live_equity("BAD/TICKER"), live_equity(123)]))
    assert result.total_value == 20
    assert [item.ticker for item in result.holdings] == ["BAD/TICKER", None]
    assert all(item.analysis["status"] == "not_analyzed" for item in result.holdings)


def test_enrichment_deadline_and_rate_limits_preserve_other_scores(monkeypatch):
    class Market:
        async def get_clean_metrics(self, ticker):
            if ticker == "SLOW":
                await asyncio.Event().wait()
            if ticker == "LIMIT":
                raise RateLimitError("rate_limited", "Too many requests", 429)
            return {"pe_ratio": 15}

        async def get_company_profile(self, ticker):
            assert ticker in {"OK", "PROFILE"}
            if ticker == "PROFILE":
                await asyncio.Event().wait()
            return {"finnhubIndustry": "Technology"}

    monkeypatch.setattr("backend.services.portfolio_service.ENRICHMENT_TIMEOUT_SECONDS", 0.02)
    service = PortfolioService(Market(), NoAI())
    rows = [live_equity(ticker) for ticker in ["SLOW", "LIMIT", "PROFILE", "OK"]]
    result = asyncio.run(asyncio.wait_for(service.analyze(rows), timeout=2))
    slow, limited, profile, ok = result.holdings
    assert result.total_value == 40
    assert slow.analysis["status"] == limited.analysis["status"] == "unavailable"
    assert profile.analysis["score"]["overall_score"] == 100
    assert ok.analysis["score"]["overall_score"] == 100
    assert profile.sector is None
    assert ok.sector == "Technology"
