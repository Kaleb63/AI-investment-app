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


class NativeWindow:
    """One process-owned WebView. No launch file or browser-stored renewal token."""

    def __init__(self, owner: str):
        self.owner = owner
        # The shell remains usable in demo mode after the personal session closes.
        self._ui_key = secrets.token_urlsafe(32)
        self._proof = secrets.token_urlsafe(32)
        self._closing = False
        self._deadline = time.monotonic() + 90
        self._resume: str | None = None
        self._lock = threading.Lock()

    def authorize(self, supplied: str, owner: str, minutes: int) -> str | None:
        """Rotate the bearer session on reload. A closed or expired window stays signed out."""
        with self._lock:
            if (
                self._closing
                or not supplied.isascii()
                or not secrets.compare_digest(supplied, self._proof)
            ):
                return None
            if self.owner != owner or time.monotonic() >= self._deadline:
                self._revoke()
                return None
            if self._resume and take_session(self._resume) != self.owner:
                self._revoke()
                return None
            session_id, self._resume = begin_session(owner, minutes)
            self._proof = secrets.token_urlsafe(32)
            self._deadline = time.monotonic() + minutes * 60
            return session_id

    def _revoke(self) -> None:
        if self._resume:
            take_session(self._resume)
        self._resume = None
        self._closing = True
        self._deadline = 0
        self._proof = ""

    def close(self, supplied: str | None = None) -> None:
        with self._lock:
            if supplied is not None and (
                not supplied.isascii() or not secrets.compare_digest(supplied, self._proof)
            ):
                return
            self._revoke()

    def allows_ui(self, supplied: str) -> bool:
        return supplied.isascii() and secrets.compare_digest(supplied, self._ui_key)

    def attach(self, request, origin: str) -> None:
        """Only WebView2 can attach the proof. Never send it to a provider or another port."""
        if str(request.Method) in {"GET", "HEAD"} and str(request.Uri).startswith(origin + "/app/"):
            request.Headers.SetHeader("X-Aether-UI", self._ui_key)
            return
        endpoint = origin + "/auth/native-session"
        if str(request.Method) != "POST" or str(request.Uri) not in {endpoint, endpoint + "/end"}:
            return
        headers = request.Headers
        if not headers.Contains("Origin") or str(headers.GetHeader("Origin")) != origin:
            return
        with self._lock:
            if not self._closing:
                headers.SetHeader("X-Aether-Window", self._proof)
                # The WebView and API share this object. Revoke even if delivery fails.
                if str(request.Uri) == endpoint + "/end":
                    self._revoke()
