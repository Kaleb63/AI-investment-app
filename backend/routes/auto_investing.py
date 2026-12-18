import asyncio
import uuid

from fastapi import APIRouter, Depends, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.database import get_db
from backend.dependencies import get_current_user
from backend.errors import AppError
from backend.models import ScanHistory, User
from backend.schemas.auto_investing import AutoInvestingRequest, AutoInvestingResponse
from backend.services.auto_investing_service import auto_investing_service

router = APIRouter(prefix="/auto-investing", tags=["financial screening"])


# Screen explicit tickers or a page of US equities. Save the results for the signed-in
# user and return them with a scan ID. Cancel pending work if the client disconnects.
@router.post("/scan", response_model=AutoInvestingResponse)
async def scan(
    payload: AutoInvestingRequest,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    task = asyncio.create_task(auto_investing_service.scan(payload))
    try:
        while not task.done():
            await asyncio.wait({task}, timeout=0.25)
            if await request.is_disconnected():
                raise AppError("scan_cancelled", "Client disconnected", 499)
        result = task.result()
    finally:
        if not task.done():
            task.cancel()
        await asyncio.gather(task, return_exceptions=True)
    result.scan_id = str(uuid.uuid4())
    db.add(
        ScanHistory(
            id=result.scan_id,
            user_id=user.id,
            criteria={
                "kind": "auto-investing",
                **payload.model_dump(mode="json", exclude_unset=True),
            },
            stocks_analyzed=sum(item.status != "provider_error" for item in result.results),
            matches=sum(item.financial_requirements_passed for item in result.results),
            failures=sum(
                item.status in {"missing", "stale", "invalid", "provider_error"}
                for item in result.results
            ),
            duration_seconds=result.duration_seconds,
            result_summary=result.model_dump(mode="json"),
        )
    )
    db.commit()
    return result


# Return the saved results without rerunning the scan. Return 404 unless the ID
# belongs to a financial scan owned by the signed-in user.
@router.get("/scans/{scan_id}", response_model=AutoInvestingResponse)
def saved_scan(
    scan_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    record = db.scalar(
        select(ScanHistory).where(
            ScanHistory.id == scan_id,
            ScanHistory.user_id == user.id,
        )
    )
    if record is None or record.criteria.get("kind") != "auto-investing":
        raise AppError("scan_not_found", "Financial scan was not found", 404)
    return record.result_summary
