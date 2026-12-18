import asyncio
import logging
import time
from datetime import UTC, date, datetime

from backend.config import settings
from backend.errors import AppError
from backend.schemas.auto_investing import (
    AutoInvestingRequest,
    AutoInvestingResponse,
    FinancialScreenResult,
)
from backend.services.financial_data_service import normalize_financials
from backend.services.financial_screening_service import screen_financials
from backend.services.finnhub_service import FinnhubService, finnhub_service
from backend.services.stock_universe_service import StockUniverseService, stock_universe_service

logger = logging.getLogger(__name__)


class AutoInvestingService:
    def __init__(self, market_data: FinnhubService, universe: StockUniverseService):
        self.market_data = market_data
        self.universe = universe

    async def _analyze(self, ticker: str, supported: set[str], as_of: date):
        """Screen one supported US equity using filings up to the given date.

        Unsupported tickers return invalid without a lookup. Data or analysis
        errors return provider_error with a code and a safe message.
        """
        if ticker not in supported:
            return FinancialScreenResult(
                ticker=ticker, status="invalid", reason="Ticker is not a supported US equity"
            )
        try:
            payload = await self.market_data.get_financials_reported(ticker)
            return screen_financials(normalize_financials(ticker, payload, as_of=as_of))
        except AppError as exc:
            return FinancialScreenResult(
                ticker=ticker,
                status="provider_error",
                error_code=exc.code,
                reason="Financial data unavailable",
            )
        except Exception:
            # Do not return exception text, URLs or provider credentials to the caller.
            logger.warning("Financial statement analysis failed ticker=%s", ticker)
            return FinancialScreenResult(
                ticker=ticker,
                status="provider_error",
                error_code="financial_analysis_error",
                reason="Financial statement analysis failed",
            )

    async def scan(self, request: AutoInvestingRequest) -> AutoInvestingResponse:
        """Screen explicit tickers or one page of equities and return results in order.

        A timeout loading the equity list stops the scan with HTTP 504. After
        that list loads, each unfinished ticker gets its own timeout result.
        Only a paged scan can return a next offset.
        """
        started = time.monotonic()
        created_at = datetime.now(UTC)
        try:
            universe = await asyncio.wait_for(
                self.universe.list_symbols(
                    asset_type="equity",
                    offset=0 if request.tickers is not None else request.offset,
                    limit=100_000 if request.tickers is not None else request.limit,
                ),
                timeout=settings.scan_timeout_seconds,
            )
        except TimeoutError as exc:
            raise AppError("universe_timeout", "Stock universe request timed out", 504) from exc
        supported = {item["ticker"] for item in universe["symbols"]}
        tickers = (
            request.tickers
            if request.tickers is not None
            else [item["ticker"] for item in universe["symbols"]]
        )
        semaphore = asyncio.Semaphore(settings.finnhub_max_concurrency)

        async def worker(ticker):
            async with semaphore:
                return await self._analyze(ticker, supported, created_at.date())

        tasks = [asyncio.create_task(worker(ticker)) for ticker in tickers]
        try:
            if tasks:
                await asyncio.wait(
                    tasks,
                    timeout=max(0, settings.scan_timeout_seconds - (time.monotonic() - started)),
                )
            results = [
                task.result()
                if task.done()
                else FinancialScreenResult(
                    ticker=ticker,
                    status="provider_error",
                    error_code="scan_timeout",
                    reason="Financial scan timed out",
                )
                for ticker, task in zip(tickers, tasks, strict=True)
            ]
        finally:
            for task in tasks:
                if not task.done():
                    task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
        next_offset = None
        if request.tickers is None and request.offset + len(tickers) < universe["total_available"]:
            next_offset = request.offset + len(tickers)
        return AutoInvestingResponse(
            created_at=created_at,
            request=request,
            total_available=universe["total_available"],
            processed_count=len(results),
            next_offset=next_offset,
            duration_seconds=round(time.monotonic() - started, 4),
            results=results,
        )


auto_investing_service = AutoInvestingService(finnhub_service, stock_universe_service)
