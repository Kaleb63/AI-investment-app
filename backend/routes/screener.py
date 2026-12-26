import asyncio
from typing import Literal

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from backend.database import get_db
from backend.dependencies import get_current_user, get_optional_user
from backend.errors import AppError
from backend.models import (
    ResearchObservation,
    ResearchOutcome,
    ResearchScan,
    SavedScreen,
    ScanHistory,
    User,
)
from backend.schemas.research_performance import Decision, ResearchPerformance
from backend.schemas.screen import (
    AIScreenRequest,
    AIScreenResponse,
    ResearchResult,
    SavedScreenCreate,
    SavedScreenResponse,
    ScanSnapshot,
    ScreenRequest,
    ScreenResponse,
)
from backend.services.ai_service import ai_service
from backend.services.research_outcomes import VERSION, evaluate_scan, get_outcomes
from backend.services.research_performance import summarize
from backend.services.scan_history_service import load_snapshot, save_scan, scan_time
from backend.services.screening_service import screening_service
from backend.services.stock_universe_service import stock_universe_service

router = APIRouter(tags=["screening"])


# Save a private snapshot for profile scans. Guests keep only the regular scan summary.
@router.post(
    "/screen",
    response_model=ScreenResponse,
    summary="Screen stocks using deterministic financial rules",
)
async def screen_stocks(
    request: ScreenRequest,
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
):
    result = await screening_service.screen(request)
    result.scan_id = save_scan(db, user, request, result, "screen")
    return result


# Filter by exchange, asset type and search text. Return a page sorted by ticker
# and the total number of symbols matching the filters before pagination.
@router.get("/stock_universe", summary="List supported U.S. equities and ETFs")
async def stock_universe(
    exchange: str = Query(default="US", min_length=1, max_length=10),
    asset_type: Literal["equity", "etf"] | None = None,
    search: str | None = Query(default=None, max_length=100),
    limit: int = Query(default=1000, ge=1, le=5000),
    offset: int = Query(default=0, ge=0),
):
    return await stock_universe_service.list_symbols(
        exchange=exchange,
        asset_type=asset_type,
        search=search,
        limit=limit,
        offset=offset,
    )


# Translate the query into rules, screen the supplied tickers or a page of equities,
# and save the deterministic evidence before requesting any optional explanations.
@router.post(
    "/ai_screen",
    response_model=AIScreenResponse,
    summary="Translate natural language into deterministic screening criteria",
)
async def ai_screen(
    request: AIScreenRequest,
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
):
    criteria = await ai_service.parse_screening_query(request.query)
    tickers = request.tickers
    if tickers is None:
        universe = await stock_universe_service.list_symbols(
            asset_type="equity", limit=request.universe_limit
        )
        tickers = [item["ticker"] for item in universe["symbols"]]
    if not tickers:
        raise AppError("empty_universe", "No stocks were available to screen", 503)

    screen_request = ScreenRequest(
        tickers=tickers,
        weights=request.weights,
        **criteria.model_dump(exclude_none=True),
    )
    result = await screening_service.screen(screen_request)
    result.scan_id = save_scan(db, user, screen_request, result, "ai_screen")
    explanation_errors = {}
    if request.include_explanations and result.matching_stocks:
        explanation_tasks = [
            ai_service.explain_screen_match(stock, criteria) for stock in result.matching_stocks
        ]
        explanations = await asyncio.gather(*explanation_tasks, return_exceptions=True)
        for stock, explanation in zip(result.matching_stocks, explanations, strict=True):
            if isinstance(explanation, Exception):
                explanation_errors[stock.ticker] = "AI explanation unavailable"
            else:
                stock.ai_explanation = explanation

    return AIScreenResponse(
        query=request.query,
        interpreted_criteria=criteria,
        number_of_stocks_searched=len(tickers),
        results=result,
        explanation_errors=explanation_errors,
    )


# Save and return the signed-in user's named criteria without running a scan.
@router.post(
    "/saved_screens",
    response_model=SavedScreenResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Save screening criteria",
)
def save_screen(
    request: SavedScreenCreate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    saved = SavedScreen(
        user_id=user.id,
        name=request.name.strip(),
        criteria=request.criteria.model_dump(exclude_none=True),
    )
    db.add(saved)
    db.commit()
    db.refresh(saved)
    return saved


# Return the signed-in user's saved criteria, newest first.
@router.get(
    "/saved_screens",
    response_model=list[SavedScreenResponse],
    summary="List the signed-in user's saved screens",
)
def list_saved_screens(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return list(
        db.scalars(
            select(SavedScreen)
            .where(SavedScreen.user_id == user.id)
            .order_by(SavedScreen.created_at.desc())
        )
    )


# Delete the signed-in user's saved screen. Return 404 if the user has no screen with that ID.
@router.delete("/saved_screens/{screen_id}", status_code=204)
def delete_saved_screen(
    screen_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    saved = db.scalar(
        select(SavedScreen).where(
            SavedScreen.id == screen_id,
            SavedScreen.user_id == user.id,
        )
    )
    if saved is None:
        raise AppError("saved_screen_not_found", "Saved screen was not found", 404)
    db.delete(saved)
    db.commit()


# Return up to 100 of the signed-in user's most recent scans, newest first.
@router.get("/scan_history", summary="List the signed-in user's scan history")
def scan_history(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    records = db.execute(
        select(ScanHistory, ResearchScan.scan_id)
        .outerjoin(ResearchScan)
        .where(ScanHistory.user_id == user.id)
        .order_by(ScanHistory.created_at.desc())
        .limit(100)
    )
    return [
        {
            "id": record.id,
            "criteria": record.criteria,
            "stocks_analyzed": record.stocks_analyzed,
            "matches": record.matches,
            "failures": record.failures,
            "duration_seconds": record.duration_seconds,
            "summary": record.result_summary,
            "created_at": scan_time(record.created_at).isoformat().replace("+00:00", "Z"),
            "has_snapshot": snapshot_id is not None,
        }
        for record, snapshot_id in records
    ]


# Reopen a profile scan without rerunning it. Return 404 for other users or summary-only rows.
@router.get("/scan_history/{scan_id}", response_model=ScanSnapshot)
def scan_snapshot(
    scan_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return load_snapshot(db, user, scan_id)


@router.get("/scan_history/{scan_id}/outcomes", response_model=list[ResearchResult])
def scan_outcomes(
    scan_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Read the owner's stored outcomes without contacting a price provider."""
    return get_outcomes(db, user, scan_id)


@router.post("/scan_history/{scan_id}/outcomes", response_model=list[ResearchResult])
async def refresh_scan_outcomes(
    scan_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Evaluate due observations without rescoring the original screen."""
    return await evaluate_scan(db, user, scan_id, timeout=45)


@router.get("/research/performance", response_model=ResearchPerformance)
def research_performance(
    decision: Decision | None = None,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Compare saved decisions with SPY over 21 sessions without refreshing prices.

    Omit decision to include both matches and rejections. The total, insufficient_data
    and errors counts always cover all observations in the authenticated profile.
    """
    observation, outcome = ResearchObservation, ResearchOutcome
    query = (
        select(
            ResearchScan.model_version,
            ResearchScan.weights,
            observation.status.label("decision"),
            observation.score["overall_score"].label("overall_score"),
            outcome.status,
            outcome.entry_date,
            outcome.exit_date,
            outcome.stock_return,
            outcome.benchmark_return,
            outcome.excess_return,
        )
        .select_from(ScanHistory)
        .join(ResearchScan)
        .join(observation)
        # Keep observations pending when no compatible evaluation exists.
        .outerjoin(
            outcome,
            and_(
                outcome.scan_id == observation.scan_id,
                outcome.ticker == observation.ticker,
                outcome.evaluation_version == VERSION,
                outcome.benchmark == "SPY",
                outcome.horizon_sessions == 21,
            ),
        )
        .where(ScanHistory.user_id == user.id)
        .execution_options(yield_per=1000)
    )
    return summarize(db.execute(query).mappings(), decision=decision)
