from fastapi import Depends, Request
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session

from backend.database import get_db
from backend.errors import AppError
from backend.models import User
from backend.services.security_service import decode_access_token

oauth2_scheme = OAuth2PasswordBearer(
    tokenUrl="/auth/token", scheme_name="AccessToken", auto_error=False
)


def get_optional_user(
    request: Request,
    token: str | None = Depends(oauth2_scheme),
    db: Session = Depends(get_db),
) -> User | None:
    """Return None without a token, or the active account for a valid bearer token.

    The desktop requires a launcher-issued session. Invalid or expired tokens and
    unavailable accounts raise a 401 even on routes that also accept guests.
    """
    if not token:
        return None
    user_id = decode_access_token(token, require_desktop=request.app.state.desktop)
    user = db.get(User, user_id)
    if user is None or not user.is_active:
        raise AppError("invalid_token", "User is unavailable", 401)
    return user


def get_current_user(user: User | None = Depends(get_optional_user)) -> User:
    """Require an active account for a private route. Guests receive HTTP 401."""
    if user is None:
        raise AppError("authentication_required", "Authentication is required", 401)
    return user


def require_native_session(
    request: Request,
    token: str | None = Depends(oauth2_scheme),
    db: Session = Depends(get_db),
) -> None:
    """Only the native launcher restricts otherwise public provider-backed endpoints."""
    if getattr(request.app.state, "native", None) is not None:
        get_current_user(get_optional_user(request, token, db))
