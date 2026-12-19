import asyncio
from typing import Any

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.database import get_db
from backend.dependencies import get_current_user
from backend.errors import AppError
from backend.models import PlaidItem, User
from backend.schemas.plaid import PlaidConnectionResponse, PublicTokenRequest
from backend.services.plaid_connections import current_connections, is_robinhood
from backend.services.plaid_service import plaid_service
from backend.services.portfolio_service import portfolio_service
from backend.services.security_service import decrypt_secret, encrypt_secret

router = APIRouter(tags=["plaid and portfolios"])


async def _all_holdings(
    db: Session, user: User, *, retry_failed: bool,
) -> tuple[list[dict[str, Any]], int]:
    """Return available holdings and the number of missing connections.

    The desktop retries failed reads on refresh without requiring a new paid
    connection. A failed request must never look like a portfolio worth zero.
    """
    connections = current_connections(user)
    statuses = {"active", "error"} if retry_failed else {"active"}
    items = [item for item in connections if item.connection_status in statuses]
    if not items:
        raise AppError(
            "plaid_not_connected",
            "Connect a Plaid investment account first",
            400,
        )

    responses = await asyncio.gather(
        *(
            plaid_service.get_holdings(decrypt_secret(item.encrypted_access_token))
            for item in items
        ),
        return_exceptions=True,
    )
    holdings = []
    successful_responses = 0
    for item, response in zip(items, responses, strict=True):
        if isinstance(response, BaseException):
            if not isinstance(response, Exception):
                raise response
            item.connection_status = "error"
            continue
        successful_responses += 1
        item.connection_status = "active"
        institution = response.get("item") or {}
        item.institution_id = institution.get("institution_id") or item.institution_id
        item.institution_name = institution.get("institution_name") or item.institution_name
        holdings.extend(plaid_service.clean_holdings(response))
        item.account_metadata = [
            {
                "account_id": account.get("account_id"),
                "name": account.get("name"),
                "type": account.get("type"),
                "subtype": account.get("subtype"),
            }
            for account in response.get("accounts", [])
        ]
    db.commit()
    if successful_responses == 0:
        raise AppError(
            "plaid_holdings_unavailable",
            "Plaid could not retrieve your holdings. Try refreshing in a few minutes. "
            "If this continues, check the connection in Settings.",
            502,
        )
    return holdings, len(connections) - successful_responses


# Return a Link token for the signed-in user. Saving a connection requires a later exchange.
@router.post("/create_link_token", summary="Create a Plaid Link token")
async def create_link_token(
    robinhood: bool = Query(default=False), user: User = Depends(get_current_user),
):
    """For the Robinhood shortcut, verify production coverage before launching Link."""
    if robinhood:
        institution_ids = await plaid_service.check_robinhood()
        if any(
            is_robinhood(item) or item.institution_id in institution_ids
            for item in current_connections(user)
        ):
            raise AppError(
                "robinhood_connected",
                "Robinhood is already linked. Choose Use connected portfolio in Settings.",
                409,
            )
        return {
            "link_token": await plaid_service.create_link_token(user.id),
            "institution_ids": institution_ids,
        }
    return {"link_token": await plaid_service.create_link_token(user.id)}


# Give signed-in callers a test public token. Return 403 outside Plaid's sandbox.
@router.post("/sandbox_public_token", summary="Create a Plaid sandbox public token")
async def sandbox_public_token(_user: User = Depends(get_current_user)):
    return {"public_token": await plaid_service.create_sandbox_public_token()}


# Exchange the public token, save the encrypted access token and return connection details.
# Reject an item linked to another user with 409.
@router.post(
    "/exchange_public_token",
    response_model=PlaidConnectionResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Exchange and securely store a Plaid public token",
)
async def exchange_public_token(
    request: PublicTokenRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    exchanged = await plaid_service.exchange_public_token(request.public_token)
    existing = db.scalar(select(PlaidItem).where(PlaidItem.plaid_item_id == exchanged["item_id"]))
    if existing is not None and existing.user_id != user.id:
        raise AppError("plaid_item_conflict", "Plaid item is already connected", 409)

    item = existing or PlaidItem(
        user_id=user.id,
        plaid_item_id=exchanged["item_id"],
        encrypted_access_token="",
    )
    item.encrypted_access_token = encrypt_secret(exchanged["access_token"])
    item.institution_id = request.institution_id
    item.institution_name = request.institution_name
    item.connection_status = "active"
    db.add(item)
    db.commit()
    db.refresh(item)
    return {
        "id": item.id,
        "item_id": item.plaid_item_id,
        "institution_id": item.institution_id,
        "institution_name": item.institution_name,
        "connection_status": item.connection_status,
    }


# List all of the user's connections, including failed ones, without exposing access tokens.
@router.get(
    "/plaid/connections",
    response_model=list[PlaidConnectionResponse],
    summary="List the signed-in user's Plaid connections",
)
def list_connections(
    user: User = Depends(get_current_user),
):
    return [
        {
            "id": item.id,
            "item_id": item.plaid_item_id,
            "institution_id": item.institution_id,
            "institution_name": item.institution_name,
            "connection_status": item.connection_status,
        }
        for item in current_connections(user)
    ]


# The desktop explicitly requests revocation. Keep the token if Plaid fails so it can retry.
@router.delete("/plaid/connections/{connection_id}", status_code=204)
async def remove_connection(
    connection_id: str,
    revoke: bool = Query(default=False),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    item = next((row for row in current_connections(user) if row.id == connection_id), None)
    if item is None:
        raise AppError("plaid_item_not_found", "Plaid connection was not found", 404)
    if revoke:
        await plaid_service.remove_item(decrypt_secret(item.encrypted_access_token))
    db.delete(item)
    db.commit()


# Both paths return the user's available holdings and flag incomplete results.
@router.get("/holdings", summary="Retrieve cleaned Plaid holdings")
@router.get("/plaid_portfolio", summary="Retrieve the user's Plaid portfolio")
async def holdings(
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rows, failed = await _all_holdings(db, user, retry_failed=request.app.state.desktop)
    return {"portfolio": rows, "failed_connections": failed}


# Analyze the user's available holdings. If an optional AI explanation fails,
# return the portfolio metrics with a null explanation.
@router.get("/portfolio", summary="Calculate portfolio allocations and concentration")
@router.get("/portfolio_analysis", summary="Analyze the signed-in user's portfolio")
async def portfolio_analysis(
    request: Request,
    include_ai: bool = Query(default=False),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    holdings_data, failed = await _all_holdings(db, user, retry_failed=request.app.state.desktop)
    return await portfolio_service.analyze(
        holdings_data,
        include_ai=include_ai,
        failed_connections=failed,
    )
