"""In-memory Windows sessions for the single-process desktop launcher."""

import secrets
import threading
import time
from dataclasses import dataclass


@dataclass(frozen=True)
class _Session:
    owner: str
    session_id: str
    until: float


_active: dict[str, _Session] = {}
_lock = threading.Lock()


def _expire() -> None:
    now = time.monotonic()
    for key in [key for key, session in _active.items() if session.until <= now]:
        del _active[key]


def begin_session(owner: str, minutes: int) -> tuple[str, str]:
    """Keep a tab's renewal code server-side for at most the access token lifetime."""
    session = _Session(owner, secrets.token_urlsafe(32), time.monotonic() + minutes * 60)
    code = secrets.token_urlsafe(32)
    with _lock:
        _expire()
        _active[code] = session
    return session.session_id, code


def take_session(code: str) -> str | None:
    """Revoke a session on logout or before a one-time reload exchange."""
    with _lock:
        _expire()
        session = _active.pop(code, None)
    return session.owner if session else None


def is_active(owner: str, session_id: str) -> bool:
    """Enforce logout and expiry for desktop tokens, including on ordinary API routes."""
    with _lock:
        _expire()
        return any(
            entry.owner == owner and entry.session_id == session_id for entry in _active.values()
        )


def has_active_session(owner: str) -> bool:
    with _lock:
        _expire()
        return any(entry.owner == owner for entry in _active.values())
