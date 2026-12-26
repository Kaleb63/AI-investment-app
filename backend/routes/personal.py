"""Local Windows profile and offline, user-reviewed holdings. No broker operations."""

import secrets
import threading
import time
from datetime import date
from decimal import Decimal, localcontext
from typing import Annotated, Literal

from fastapi import APIRouter, BackgroundTasks, Depends, Request, Response
from pydantic import BaseModel, ConfigDict, Field, StrictBool
from sqlalchemy.orm import Session

from backend.config import settings
from backend.database import get_db
from backend.dependencies import oauth2_scheme
from backend.errors import AppError
from backend.models import User
from backend.schemas.auth import UserResponse
from backend.services.desktop_session import NativeWindow, begin_session, take_session
from backend.services.holdings_import import parse_holdings_csv
from backend.services.plaid_connections import current_connections, is_robinhood
from backend.services.research_runner import start_research_runner
from backend.services.security_service import (
    create_access_token,
    decode_access_token,
    hash_password,
)
from backend.services.windows_profile import WindowsProfile, windows_profile

_exchange_lock = threading.Lock()


def _local_request(request: Request) -> None:
    """The launcher uses fixed IPv4 loopback origins. Reject all other browser origins."""
    origin = request.headers.get("origin")
    # Browsers omit Origin on same-origin reads. Require browser fetch metadata instead.
    local_read = (
        origin is None and request.method == "GET"
        and request.headers.get("sec-fetch-site") == "same-origin"
    )
    if (
        not request.client or request.client.host != "127.0.0.1"
        or request.headers.get("host") != "127.0.0.1:8000"
        or (not local_read and origin not in {"http://127.0.0.1:3000", "http://127.0.0.1:8000"})
    ):
        raise AppError("local_only", "Open this profile from Aether Desktop.", 403)


router = APIRouter(tags=["Windows personal workspace"], dependencies=[Depends(_local_request)])
Profile = Annotated[WindowsProfile, Depends(windows_profile)]
Database = Annotated[Session, Depends(get_db)]


class SessionCode(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: str = Field(pattern=r"^[A-Za-z0-9_-]{43}$")


@router.post("/auth/windows-session")
def open_session(
    payload: SessionCode, profile: Profile, db: Database, request: Request, tasks: BackgroundTasks,
):
    """Consume a local launch or tab reload code. Never accept an email or user ID."""
    if getattr(request.app.state, "native", None):
        raise AppError("local_only", "Use the native Windows session.", 403)
    with _exchange_lock:
        owner = take_session(payload.code) or profile.consume(payload.code)
        if not owner or owner != profile.user_id():
            raise AppError("launch_expired", "Reopen Aether Desktop to load your profile.", 401)
        data = _profile_data(owner, db, request, tasks)
        data.pop("profile")  # Keep the existing development client's response unchanged.
        session_id, resume_code = begin_session(owner, settings.access_token_expire_minutes)
        return {
            **data,
            "access_token": create_access_token(owner, desktop_session=session_id),
            "resume_code": resume_code,
        }


def _profile_data(owner: str, db: Session, request: Request, tasks: BackgroundTasks):
    email = f"{owner}@windows.aether.invalid"
    user = db.get(User, owner)
    if not user:
        # The Windows identity is independent of all existing email/password accounts.
        user = User(
            id=owner, email=email, password_hash=hash_password(secrets.token_urlsafe(48))
        )
        db.add(user)
        db.commit()
    if not user.is_active or user.email != email:
        raise AppError("profile_locked", "This Windows profile is unavailable.", 403)
    # Only a linked production profile opens connected holdings automatically.
    # A broken Plaid key must not lock the user out of their offline snapshot.
    connected = []
    if settings.plaid_environment == "production":
        try:
            connected = current_connections(user)
        except AppError as error:
            if error.code not in {"invalid_encryption_key", "decryption_failed"}:
                raise
            # Keep the connected view reachable so it can show the key error.
            connected = user.plaid_items
    if settings.tiingo_api_key and settings.environment != "testing":
        tasks.add_task(start_research_runner, request.app.state, owner)
    return {
        "profile": UserResponse.model_validate(user),
        "plaid_environment": settings.plaid_environment,
        "plaid_connected": bool(connected),
        "plaid_robinhood_connected": any(map(is_robinhood, connected)),
    }


def _native_window(request: Request) -> NativeWindow | None:
    if request.headers.get("origin") != "http://127.0.0.1:8000":
        raise AppError("local_only", "Open this profile from Aether Desktop.", 403)
    return getattr(request.app.state, "native", None)


@router.post("/auth/native-session", include_in_schema=False)
def open_native_session(request: Request, profile: Profile, db: Database, tasks: BackgroundTasks):
    """Browser visits stay in demo. Only the app's own window can open its Windows account."""
    native = _native_window(request)
    proof = request.headers.get("x-aether-window")
    if not native or not proof:
        return Response(status_code=204)
    with _exchange_lock:
        owner = profile.user_id()
        expires_at = int(time.time()) + settings.access_token_expire_minutes * 60
        session_id = native.authorize(proof, owner, settings.access_token_expire_minutes)
        if not session_id:
            raise AppError("desktop_expired", "Reopen Aether Desktop to resume your session.", 401)
        try:
            return {
                **_profile_data(owner, db, request, tasks),
                "expires_at": expires_at,
                "access_token": create_access_token(owner, desktop_session=session_id),
            }
        except Exception:
            native.close()
            raise


@router.post("/auth/native-session/end", status_code=204, include_in_schema=False)
def end_native_session(request: Request):
    native = _native_window(request)
    if native:
        with _exchange_lock:
            native.close(request.headers.get("x-aether-window", ""))


@router.post("/auth/windows-session/end", status_code=204)
def end_session(payload: SessionCode, profile: Profile):
    """Revoke a single tab even when the client already dropped its bearer token."""
    take_session(payload.code)


def _owner(
    profile: Profile, db: Database, token: Annotated[str | None, Depends(oauth2_scheme)],
) -> str:
    """Accept only the current Windows user's active, launcher-issued session."""
    if not token:
        raise AppError("desktop_required", "Reopen Aether Desktop.", 401)
    owner = decode_access_token(token, require_desktop=True)
    user = db.get(User, owner)
    if not user or not user.is_active or owner != profile.user_id():
        raise AppError("profile_locked", "This Windows profile is unavailable.", 403)
    return owner


Owner = Annotated[str, Depends(_owner)]


class ImportRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    csv: str = Field(min_length=1, max_length=1048576)
    as_of: date
    confirm_activity: StrictBool = False


class Position(BaseModel):
    ticker: str
    shares: str
    price: str | None
    value: str | None


class Snapshot(BaseModel):
    as_of: date
    source: Literal["activity", "snapshot"]
    holdings: list[Position]
    total_value: str | None


def _preview(payload: ImportRequest) -> Snapshot:
    """Calculate only priced positions. Never imply a complete value for a partial list."""
    if payload.as_of > date.today():
        raise AppError("future_snapshot", "Choose today or an earlier date.", 422)
    if len(payload.csv.encode("utf-8")) > 1048576:
        raise AppError("oversized_file", "Choose a CSV no larger than 1 MB.", 422)
    result = parse_holdings_csv(payload.csv, as_of=payload.as_of)
    holdings = []
    with localcontext() as context:
        context.prec = 56
        total = Decimal(0)
        for item in result["holdings"]:
            price = item["price"]
            value = None
            if price is not None:
                amount = Decimal(item["shares"]) * Decimal(price)
                total += amount
                value = format(amount, "f")
            holdings.append(Position(**item, value=value))
        complete = bool(holdings) and all(row.value is not None for row in holdings)
        return Snapshot(
            as_of=payload.as_of, source=result["source"], holdings=holdings,
            total_value=format(total, "f") if complete else None,
        )


@router.get("/personal/holdings", response_model=Snapshot)
def get_holdings(profile: Profile, owner: Owner):
    """Return the Windows-encrypted snapshot or 204 for a new profile."""
    snapshot = profile.load_snapshot(owner)
    return snapshot if snapshot is not None else Response(status_code=204)


@router.post("/personal/holdings/preview")
def preview_holdings(payload: ImportRequest, owner: Owner) -> Snapshot:
    """Validate without writing the CSV, positions or transaction history to disk."""
    return _preview(payload)


@router.post("/personal/holdings")
def save_holdings(payload: ImportRequest, profile: Profile, owner: Owner) -> Snapshot:
    """Replace one snapshot after local review. Activity imports require explicit confirmation."""
    snapshot = _preview(payload)
    if snapshot.source == "activity" and not payload.confirm_activity:
        raise AppError("review_required", "Confirm your full history and share counts first.", 422)
    profile.save_snapshot(owner, snapshot.model_dump(mode="json"))
    return snapshot


@router.delete("/personal/holdings", status_code=204)
def remove_holdings(profile: Profile, owner: Owner):
    """Remove only the saved positions for this profile, leaving the original file alone."""
    if profile.load_snapshot(owner) is not None:
        profile.holdings.unlink(missing_ok=True)
