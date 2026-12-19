"""Single-user desktop storage. Only the local launcher can issue a launch code."""

import ctypes
import hashlib
import json
import os
import secrets
import tempfile
import time
import uuid
from pathlib import Path

from backend.config import PROJECT_ROOT, settings
from backend.errors import AppError


class _Blob(ctypes.Structure):
    _fields_ = [("size", ctypes.c_uint32), ("data", ctypes.c_void_p)]


def _windows_data(data: bytes, *, protect: bool) -> bytes:
    """Apply Windows DPAPI for the current account without displaying a prompt."""
    source = ctypes.create_string_buffer(data)
    raw = _Blob(len(data), ctypes.cast(source, ctypes.c_void_p))
    result = _Blob()
    dll = ctypes.windll.crypt32
    operation = dll.CryptProtectData if protect else dll.CryptUnprotectData
    # CRYPTPROTECT_UI_FORBIDDEN. Never use the machine-wide protection flag.
    if not operation(ctypes.byref(raw), None, None, None, None, 1, ctypes.byref(result)):
        raise ctypes.WinError()
    try:
        return ctypes.string_at(result.data, result.size)
    finally:
        ctypes.windll.kernel32.LocalFree(ctypes.c_void_p(result.data))


def desktop_available() -> bool:
    """A deployed API or nonlocal database must never offer desktop sign-in."""
    return (
        os.name == "nt"
        and settings.environment == "development"
        and settings.database_url.startswith("sqlite:///")
        and bool(os.environ.get("LOCALAPPDATA"))
    )


def _fingerprint(code: str) -> str:
    return hashlib.sha256(code.encode()).hexdigest()


class WindowsProfile:
    def __init__(self, directory: Path):
        self.directory = directory
        self.identity = directory / "profile.dat"
        self.holdings = directory / "holdings.dat"

    def _save(self, path: Path, payload: dict) -> None:
        """Encrypt before writing. Preserve the previous snapshot if replacement fails."""
        sealed = _windows_data(json.dumps(payload).encode(), protect=True)
        with tempfile.NamedTemporaryFile(dir=self.directory, delete=False) as stream:
            temporary = Path(stream.name)
            try:
                stream.write(sealed)
                stream.flush()
            except OSError:
                stream.close()
                temporary.unlink(missing_ok=True)
                raise
        try:
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)

    def _read(self, path: Path) -> dict:
        """Fail closed on corrupt files and data encrypted under another Windows account."""
        try:
            return json.loads(_windows_data(path.read_bytes(), protect=False))
        except (OSError, ValueError) as exc:
            raise AppError(
                "profile_locked", "Cannot read this Windows profile. Reopen Aether Desktop.", 403
            ) from exc

    def user_id(self) -> str:
        return str(uuid.UUID(self._read(self.identity)["profile_id"]))

    def launch(self) -> str:
        """Create the Windows identity once and issue a 90-second one-use desktop code."""
        self.directory.mkdir(parents=True, exist_ok=True)
        if not self.identity.exists():
            if self.holdings.exists():
                raise RuntimeError("Saved holdings have no matching Windows profile.")
            self._save(self.identity, {"profile_id": str(uuid.uuid4())})
        user_id = self.user_id()
        # Replace an unused launch when the owner opens Aether again.
        code = secrets.token_urlsafe(32)
        self._save(self.directory / "launch.dat", {
            "user": user_id, "digest": _fingerprint(code), "expires": time.time() + 90,
        })
        return code

    def consume(self, code: str) -> str | None:
        """Require possession of the launcher code. Never authenticate by IP alone."""
        path = self.directory / "launch.dat"
        if not path.exists():
            return None
        ticket = self._read(path)
        if not secrets.compare_digest(ticket["digest"], _fingerprint(code)):
            return None
        try:
            path.unlink()
        except FileNotFoundError:
            return None
        if ticket["expires"] < time.time() or ticket["user"] != self.user_id():
            return None
        return ticket["user"]

    def load_snapshot(self, user_id: str) -> dict | None:
        """Load a single confirmed snapshot for its owner. Never load an activity report."""
        if not self.holdings.exists():
            return None
        record = self._read(self.holdings)
        if record.get("owner") != user_id:
            raise AppError("profile_mismatch", "This snapshot belongs to another profile.", 403)
        return record["snapshot"]

    def save_snapshot(self, user_id: str, snapshot: dict) -> None:
        self._save(self.holdings, {"owner": user_id, "snapshot": snapshot})


def windows_profile() -> WindowsProfile:
    """Use per-user storage outside the source tree, separated by project location."""
    if not desktop_available():
        raise AppError("desktop_unavailable", "Windows personal mode is unavailable.", 403)
    directory = Path(os.environ["LOCALAPPDATA"]) / "Aether" / _fingerprint(
        str(PROJECT_ROOT).casefold()
    )[:16]
    return WindowsProfile(directory)
