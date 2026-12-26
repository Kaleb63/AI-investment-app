from typing import Annotated

from fastapi import APIRouter, Depends, Path
from pydantic import AfterValidator
from sqlalchemy.orm import Session

from backend.database import get_db
from backend.dependencies import get_optional_user
from backend.models import AnalysisHistory, User
from backend.schemas.common import normalize_ticker
from backend.schemas.stock import StockAnalysis
from backend.services.ai_service import ai_service
from backend.services.finnhub_service import finnhub_service
from backend.services.historical_service import historical_service
from backend.services.scoring_service import score_equity

router = APIRouter(tags=["stocks"])
DEMO_SHARES = {"AAPL": 5, "NVDA": 2, "TSLA": 3}
TickerPath = Annotated[str, Path(), AfterValidator(normalize_ticker)]


# Return the quote and current price. For demo tickers, include the example
# share count and its value at that price.
@router.get("/stock/{ticker}", summary="Get a current stock quote")
async def stock_quote(ticker: TickerPath):
    ticker = normalize_ticker(ticker)
    quote = await finnhub_service.get_quote(ticker)
    shares = DEMO_SHARES.get(ticker)
    result = {"ticker": ticker, "price": quote["c"], "quote": quote}
    if shares is not None:
        result.update({"shares": shares, "value": quote["c"] * shares})
    return result


# Return the ticker's metrics using Aether field names. Missing values remain null.
@router.get("/metrics/{ticker}", summary="Get normalized financial metrics")
async def stock_metrics(ticker: TickerPath):
    return await finnhub_service.get_clean_metrics(normalize_ticker(ticker))


# Score the ticker and return its metrics and score. Save both in history,
# attaching the user ID only for signed-in callers.
@router.get(
    "/analysis/{ticker}",
    response_model=StockAnalysis,
    summary="Run deterministic equity analysis",
)
async def stock_analysis(
    ticker: TickerPath,
    user: User = Depends(get_optional_user),
    db: Session = Depends(get_db),
):
    ticker = normalize_ticker(ticker)
    metrics = await finnhub_service.get_clean_metrics(ticker)
    score = score_equity(metrics)
    db.add(
        AnalysisHistory(
            user_id=user.id if user else None,
            ticker=ticker,
            metrics_snapshot=metrics,
            score_snapshot=score,
            overall_score=score["overall_score"],
        )
    )
    db.commit()
    return {"ticker": ticker, "metrics": metrics, "score": score}


# Return the ticker's metrics, calculated score and AI explanation together.
# An explanation error fails this request.
@router.get("/ai_analysis/{ticker}", summary="Explain deterministic stock analysis")
async def ai_stock_analysis(ticker: TickerPath):
    ticker = normalize_ticker(ticker)
    metrics = await finnhub_service.get_clean_metrics(ticker)
    score = score_equity(metrics)
    from backend.schemas.screen import MatchingStock, ScreeningCriteria

    stock = MatchingStock(
        ticker=ticker,
        metrics=metrics,
        score=score,
        passed_criteria=[],
    )
    explanation = await ai_service.explain_screen_match(stock, ScreeningCriteria())
    return {
        "ticker": ticker,
        "metrics": metrics,
        "score": score,
        "ai_explanation": explanation,
    }


# Return price indicators for the ticker. Too few closes leave individual indicators
# null, while a response with no closes yields 404.
@router.get(
    "/historical/{ticker}",
    summary="Get dated closes, historical returns, volatility, and moving averages",
)
async def historical_analysis(ticker: TickerPath):
    return await historical_service.analyze(normalize_ticker(ticker))
