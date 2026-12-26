"""Prepare the native Windows workspace before importing the SQLAlchemy engine."""

import logging
import os
import secrets
import sqlite3
import sys
import tempfile
import time
from contextlib import closing
from datetime import date
from logging.handlers import RotatingFileHandler
from pathlib import Path

from cryptography.fernet import Fernet
from dotenv import dotenv_values
from sqlalchemy.engine import make_url

from backend.services.windows_profile import WindowsProfile, profile_directory

DATABASE = "investment_app.db"
# Only these app preferences and credentials may enter the encrypted profile.
# Never persist session codes, environment overrides or an arbitrary dotenv file.
PREFERENCES = {
    "SECRET_KEY",
    "PLAID_ENCRYPTION_KEY",
    "FINNHUB_API_KEY",
    "TIINGO_API_KEY",
    "PLAID_CLIENT_ID",
    "PLAID_SECRET",
    "PLAID_ENV",
    "OPENAI_API_KEY",
    "OPENAI_MODEL",
    "FINNHUB_MAX_CONCURRENCY",
    "FINNHUB_MAX_RETRIES",
    "FINNHUB_TIMEOUT_SECONDS",
    "METRICS_CACHE_TTL_SECONDS",
    "AUTO_INVESTING_MAX_BATCH_SIZE",
    "FINANCIAL_STATEMENT_MAX_AGE_DAYS",
    "FINANCIAL_STATEMENT_REQUESTS_PER_MINUTE",
    "MAX_SCAN_TICKERS",
    "SCAN_TIMEOUT_SECONDS",
    "DEMO_MODE",
    "RATE_LIMIT_PER_MINUTE",
    "ACCESS_TOKEN_EXPIRE_MINUTES",
}


class StorageError(Exception):
    """A safe, actionable message for the native launch dialog."""


def _verify(db: sqlite3.Connection) -> None:
    if db.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
        raise StorageError("SQLite integrity check failed. Keep the database and inspect backups.")


def _publish(pending: Path, target: Path) -> None:
    # Windows rename is atomic and refuses to replace an existing target.
    if os.name == "nt":
        pending.rename(target)
    else:
        os.link(pending, target)


def _snapshot(source: Path | None, target: Path) -> None:
    """Include committed WAL changes and publish only a complete, verified new file."""
    deadline = time.monotonic() + 30

    def progress(status, remaining, total):
        if status in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED) and time.monotonic() > deadline:
            raise StorageError("The database is busy. Close other Aether sessions and retry.")

    with tempfile.TemporaryDirectory(dir=target.parent) as staging:
        pending = Path(staging) / "snapshot.db"
        with closing(sqlite3.connect(pending)) as dest:
            if source is None:
                dest.execute("PRAGMA user_version = 0")
            else:
                if source.stat().st_size == 0:
                    raise StorageError("The database is empty. Check the original and backups.")
                with closing(sqlite3.connect(source.as_uri() + "?mode=ro", uri=True)) as src:
                    src.backup(dest, pages=256, progress=progress)
            _verify(dest)
        _publish(pending, target)


def prepare_database(project: Path, directory: Path, today: date) -> Path:
    """One-way import. Never silently restore stale project data after migration."""
    original = project / DATABASE
    current = directory / DATABASE
    backups = directory / "backups"
    backups.mkdir(parents=True, exist_ok=True)
    marker = directory / "storage-v1"
    if not current.exists():
        if marker.exists() or any(backups.glob("*.db")) or any(directory.glob(DATABASE + "-*")):
            raise StorageError(
                "Desktop database missing. Restore a verified backup before opening."
            )
        if not original.exists() and any(project.glob(DATABASE + "-*")):
            raise StorageError("Original SQLite files are incomplete. Check the project database.")
        if original.exists():
            _snapshot(original, current)
        else:
            _snapshot(None, current)
    elif current.stat().st_size == 0:
        raise StorageError("Desktop database is empty. Inspect the backups before opening.")

    backup = backups / f"aether-{today.isoformat()}.db"
    if not backup.exists():
        _snapshot(current, backup)
    else:
        with closing(sqlite3.connect(current.as_uri() + "?mode=ro", uri=True)) as db:
            _verify(db)
    if not marker.exists():
        marker.touch(exist_ok=False)
    # Only rotate snapshots created by this app. The original project DB is never pruned.
    snapshots = []
    for file in backups.glob("aether-????-??-??.db"):
        try:
            day = date.fromisoformat(file.stem.removeprefix("aether-"))
        except ValueError:
            continue
        if file.name == f"aether-{day.isoformat()}.db" and day <= today:
            snapshots.append(file)
    for old in sorted(snapshots)[:-7]:
        old.unlink()
    return current


def prepare_settings(profile: WindowsProfile, values: dict[str, str] | None) -> dict[str, str]:
    stored = profile.load_settings()
    selected = (
        stored.copy()
        if values is None
        else {key: value for key, value in values.items() if key in PREFERENCES}
    )
    # Keep the encryption key paired with existing linked accounts across restarts.
    for key, generate in (
        ("SECRET_KEY", lambda: secrets.token_urlsafe(48)),
        ("PLAID_ENCRYPTION_KEY", lambda: Fernet.generate_key().decode("ascii")),
    ):
        selected[key] = stored.get(key) or selected.get(key) or generate()
    if selected != stored:
        profile.save_settings(selected)
    return selected


def prepare_desktop(project: Path) -> None:
    """Run once under the exclusive desktop port reservation, before backend.config."""
    if os.name != "nt" or not os.environ.get("LOCALAPPDATA"):
        raise StorageError("Aether requires a Windows user profile.")
    directory = profile_directory(project)
    # The packaged application keeps optional overrides alongside its protected
    # profile. Never depend on the shortcut's working directory or extraction path.
    frozen = getattr(sys, "frozen", False)
    env = (directory if frozen else project) / ".env"
    values = {k: v for k, v in dotenv_values(env).items() if v is not None} if env.exists() else {}
    options = values | os.environ
    if options.get("APP_ENV", "development").lower() != "development":
        raise StorageError("Aether Desktop requires development mode and local SQLite.")
    url = make_url(options.get("DATABASE_URL", "sqlite:///investment_app.db"))
    if url.drivername != "sqlite" or not url.database or url.database == ":memory:":
        raise StorageError("Aether Desktop requires file-based SQLite.")
    logs = directory / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    # Record lifecycle events only. Never attach a file handler to provider or HTTP loggers.
    with closing(RotatingFileHandler(logs / "desktop.log", maxBytes=131072, backupCount=2)) as log:
        log.setFormatter(logging.Formatter("%(asctime)s %(message)s"))
        logger = logging.Logger("aether.storage")
        logger.addHandler(log)
        try:
            profile = WindowsProfile(directory)
            if (directory / "storage-v1").exists() and not profile.identity.exists():
                raise StorageError("Missing Windows profile. Restore profile.dat before opening.")
            profile.ensure_identity()
            if frozen or (
                (project / url.database).resolve() == project / DATABASE and not url.query
            ):
                path = prepare_database(project, directory, date.today())
                os.environ["DATABASE_URL"] = "sqlite:///" + path.as_posix()
                logger.info("Desktop SQLite verified and daily backup checked")
            else:
                logger.info("Using explicitly configured SQLite location without migration")
            if frozen and env.exists():
                # Apply only explicit updates. To clear a saved provider key, set KEY=.
                values = profile.load_settings() | values
            prefs = prepare_settings(profile, values if env.exists() else None)
            for key in PREFERENCES & prefs.keys():
                os.environ.setdefault(key, prefs[key])
            logger.info("Windows profile settings ready")
        except Exception as exc:
            logger.error("Storage setup failed (%s)", type(exc).__name__)
            raise
