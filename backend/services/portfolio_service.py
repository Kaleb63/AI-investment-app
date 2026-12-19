import asyncio
from typing import Any

from backend.errors import AppError, RateLimitError
from backend.schemas.common import normalize_ticker
from backend.schemas.portfolio import PortfolioSummary
from backend.services.ai_service import AIService, ai_service
from backend.services.finnhub_service import FinnhubService, finnhub_service
from backend.services.scoring_service import score_equity

ENRICHMENT_TIMEOUT_SECONDS = 20


class PortfolioService:
    def __init__(self, market_data: FinnhubService, ai: AIService) -> None:
        self.market_data = market_data
        self.ai = ai

    async def _enrich_holding(self, holding: dict[str, Any], deadline: float) -> dict[str, Any]:
        """Copy a holding and score only equities with a supported ticker.

        Omit account IDs from analysis and AI evidence. Demo metrics bypass
        market lookups. Live lookups share a deadline across the portfolio.
        A slow sector lookup preserves the equity score.
        """
        enriched = dict(holding)
        enriched.pop("account_id", None)
        ticker = holding.get("ticker")
        if not isinstance(ticker, str):
            ticker = enriched["ticker"] = None
        asset_type = str(holding.get("type") or "other").lower()
        if asset_type != "equity":
            enriched["analysis"] = {
                "status": "not_analyzed",
                "reason": f"{asset_type} requires a separate analysis model",
            }
            return enriched
        try:
            ticker = normalize_ticker(ticker or "")
        except ValueError:
            enriched["analysis"] = {
                "status": "not_analyzed",
                "reason": "Missing or unsupported equity ticker",
            }
            return enriched

        simulated_metrics = holding.get("simulated_metrics")
        if simulated_metrics:
            enriched["analysis"] = {
                "metrics": simulated_metrics,
                "score": score_equity(simulated_metrics),
            }
            enriched.pop("simulated_metrics", None)
            return enriched

        try:
            async with asyncio.timeout_at(deadline):
                metrics = await self.market_data.get_clean_metrics(ticker)
            score = score_equity(metrics)
            enriched["analysis"] = {"metrics": metrics, "score": score}
        except TimeoutError:
            enriched["analysis"] = {"status": "unavailable", "reason": "Market lookup timed out"}
            return enriched
        except AppError as exc:
            enriched["analysis"] = {"status": "unavailable", "reason": exc.message}
            if isinstance(exc, RateLimitError):
                return enriched

        try:
            async with asyncio.timeout_at(deadline):
                profile = await self.market_data.get_company_profile(ticker)
            enriched["sector"] = profile.get("finnhubIndustry") or None
        except (AppError, TimeoutError):
            enriched["sector"] = None
        return enriched

    async def analyze(
        self,
        holdings: list[dict[str, Any]],
        *,
        simulated: bool = False,
        include_ai: bool = False,
        failed_connections: int = 0,
    ) -> PortfolioSummary:
        """Return holdings by descending known value, followed by unpriced positions.

        Weights use the sum of positive known values. An empty account has
        zero value, while an entirely unpriced portfolio has unknown totals.
        Skip AI when any connection failed or a position value is unavailable.
        """
        deadline = asyncio.get_running_loop().time() + ENRICHMENT_TIMEOUT_SECONDS
        enriched = await asyncio.gather(*(self._enrich_holding(row, deadline) for row in holdings))
        priced = []
        unpriced = []
        for holding in enriched:
            if holding.get("value") is None:
                holding["value"] = holding["weight"] = None
                unpriced.append(holding)
            else:
                holding["value"] = float(holding["value"])
                priced.append(holding)
        priced.sort(key=lambda item: item["value"], reverse=True)
        all_unpriced = bool(unpriced) and not priced

        total_value = sum(max(holding["value"], 0) for holding in priced)
        for holding in priced:
            holding["weight"] = round(
                holding["value"] / total_value * 100 if total_value else 0,
                2,
            )

        weights = [holding["weight"] for holding in priced]
        hhi = sum(weight**2 for weight in weights)
        fraction_hhi = hhi / 10000
        asset_values: dict[str, float] = {}
        sector_values: dict[str, float] = {}
        for holding in priced:
            asset_type = str(holding.get("type") or "other").lower()
            asset_values[asset_type] = asset_values.get(asset_type, 0) + holding["value"]
            if asset_type == "equity":
                sector = holding.get("sector") or "Unknown"
                sector_values[sector] = sector_values.get(sector, 0) + holding["value"]

        def allocation(values: dict[str, float]) -> dict[str, float]:
            """Express each group as a percentage of known portfolio value, even for sectors."""
            return {
                key: round(value / total_value * 100, 2) if total_value else 0
                for key, value in sorted(values.items())
            }

        sector_allocation = allocation(sector_values)
        largest_sector = None
        if sector_allocation:
            sector, weight = max(sector_allocation.items(), key=lambda item: item[1])
            largest_sector = {"sector": sector, "weight": weight}

        largest_position = None
        if priced:
            largest_position = {
                "ticker": priced[0].get("ticker"),
                "name": priced[0].get("name"),
                "weight": priced[0]["weight"],
            }

        summary_data = {
            "simulated": simulated,
            "failed_connections": failed_connections,
            "unpriced_positions": len(unpriced),
            "total_value": None if all_unpriced else round(total_value, 2),
            "position_count": len(enriched),
            "largest_position": largest_position,
            "top_3_concentration": None if all_unpriced else round(sum(weights[:3]), 2),
            "top_5_concentration": None if all_unpriced else round(sum(weights[:5]), 2),
            "concentration_hhi": None if all_unpriced else round(hhi, 2),
            "effective_position_count": round(1 / fraction_hhi, 2) if fraction_hhi else None,
            "asset_type_allocation": allocation(asset_values),
            "sector_allocation": sector_allocation,
            "largest_sector": largest_sector,
            "holdings": priced + unpriced,
            "ai_explanation": None,
        }
        if include_ai and not failed_connections and not unpriced:
            try:
                ai_evidence = {
                    key: value
                    for key, value in summary_data.items()
                    if key not in {"ai_explanation"}
                }
                summary_data["ai_explanation"] = await self.ai.explain_portfolio(ai_evidence)
            except AppError:
                summary_data["ai_explanation"] = None
        return PortfolioSummary.model_validate(summary_data)


portfolio_service = PortfolioService(finnhub_service, ai_service)
