"""Temporary SQLite and Windows profiles only. No provider calls or personal data."""

import os
import sqlite3
from contextlib import closing
from datetime import date, timedelta
from pathlib import Path

import pytest
from cryptography.fernet import Fernet

from backend import desktop_storage as storage
from backend.services import windows_profile as windows

DAY = date(2026, 12, 24)


@pytest.fixture
def paths(tmp_path):
    project = tmp_path / "test project"
    project.mkdir()
    return project, tmp_path / "profile"


def rows(path):
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        return db.execute("SELECT ticker FROM research_scans ORDER BY id").fetchall()


def seed(db):
    db.execute("CREATE TABLE research_scans(id INTEGER PRIMARY KEY, ticker TEXT)")
    db.execute("INSERT INTO research_scans VALUES (1, 'AAPL')")
    db.commit()


def test_wal_migration_is_one_way_and_recoverable(paths):
    project, folder = paths
    source = project / storage.DATABASE
    with closing(sqlite3.connect(source)) as db:
        db.execute("PRAGMA journal_mode=WAL")
        seed(db)
        db.execute("INSERT INTO research_scans VALUES (2, 'pending')")
        current = storage.prepare_database(project, folder, DAY)
        assert rows(current) == [("AAPL",)]
        db.rollback()
    with closing(sqlite3.connect(current)) as db:
        db.execute("INSERT INTO research_scans VALUES (2, 'MSFT')")
        db.commit()
    assert storage.prepare_database(project, folder, DAY) == current
    assert rows(current) == [("AAPL",), ("MSFT",)]
    assert rows(source) == [("AAPL",)]
    assert rows(folder / "backups" / f"aether-{DAY}.db") == [("AAPL",)]
    storage.prepare_database(project, folder, DAY + timedelta(days=1))
    current.unlink()
    with pytest.raises(storage.StorageError, match="missing"):
        storage.prepare_database(project, folder, DAY)
    backup = folder / "backups" / f"aether-{DAY + timedelta(days=1)}.db"
    storage._snapshot(backup, current)
    assert rows(storage.prepare_database(project, folder, DAY)) == [("AAPL",), ("MSFT",)]


def test_broken_source_cannot_create_a_desktop_database(paths):
    project, folder = paths
    source = project / storage.DATABASE
    source.write_bytes(b"bad sqlite file" * 50)
    with pytest.raises(sqlite3.DatabaseError):
        storage.prepare_database(project, folder, DAY)
    assert not (folder / storage.DATABASE).exists()
    assert source.read_bytes() == b"bad sqlite file" * 50


def test_interrupted_migration_never_exposes_partial_file(paths, monkeypatch):
    project, folder = paths
    with closing(sqlite3.connect(project / storage.DATABASE)) as db:
        seed(db)

    def fail(*args):
        raise OSError("disk full")

    with monkeypatch.context() as patch:
        patch.setattr(storage, "_publish", fail)
        with pytest.raises(OSError, match="disk full"):
            storage.prepare_database(project, folder, DAY)
    assert not (folder / storage.DATABASE).exists()
    assert rows(storage.prepare_database(project, folder, DAY)) == [("AAPL",)]


def test_empty_install_and_backup_retention(paths):
    project, folder = paths
    current = storage.prepare_database(project, folder, DAY)
    assert not (project / storage.DATABASE).exists()
    with closing(sqlite3.connect(current)) as db:
        seed(db)
    other = folder / "backups" / "manual.db"
    other.write_text("keep")
    for day in range(1, 10):
        storage.prepare_database(project, folder, DAY + timedelta(days=day))
    copies = sorted((folder / "backups").glob("aether-*.db"))
    assert len(copies) == 7
    assert all(rows(copy) == [("AAPL",)] for copy in copies)
    assert other.read_text() == "keep"


def test_protected_settings_exclude_unknown_values_and_survive_restart(tmp_path, monkeypatch):
    if os.name != "nt":
        cipher = Fernet(Fernet.generate_key())
        monkeypatch.setattr(
            windows,
            "_windows_data",
            lambda data, protect: cipher.encrypt(data) if protect else cipher.decrypt(data),
        )
    profile = windows.WindowsProfile(tmp_path)
    prefs = storage.prepare_settings(
        profile,
        {
            "OPENAI_API_KEY": "test-provider-key",
            "MAX_SCAN_TICKERS": "12",
            "UNRELATED": "leave out",
        },
    )
    assert b"test-provider-key" not in profile.preferences.read_bytes()
    assert "UNRELATED" not in prefs
    assert storage.prepare_settings(profile, None) == prefs
    changed = storage.prepare_settings(profile, {"OPENAI_API_KEY": ""})
    assert changed["OPENAI_API_KEY"] == ""
    assert changed["PLAID_ENCRYPTION_KEY"] == prefs["PLAID_ENCRYPTION_KEY"]


@pytest.mark.skipif(os.name != "nt", reason="Windows native startup")
def test_desktop_bootstrap_uses_relative_default_and_safe_logs(paths, monkeypatch):
    project, folder = paths
    monkeypatch.setenv("LOCALAPPDATA", str(folder))
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("DATABASE_URL", "sqlite:///./investment_app.db")
    for key in storage.PREFERENCES:
        monkeypatch.setenv(key, "process-override")
    (project / ".env").write_text("OPENAI_API_KEY=test-only-marker")
    with closing(sqlite3.connect(project / storage.DATABASE)) as db:
        seed(db)
    storage.prepare_desktop(project)
    target = windows.profile_directory(project)
    assert rows(target / storage.DATABASE) == [("AAPL",)]
    assert Path(storage.make_url(os.environ["DATABASE_URL"]).database) == target / storage.DATABASE
    assert os.environ["OPENAI_API_KEY"] == "process-override"
    log = (target / "logs" / "desktop.log").read_text()
    assert "test-only-marker" not in log and "process-override" not in log
    assert "verified" in log


def test_frozen_profile_is_stable_and_reuses_only_matching_source(paths, monkeypatch):
    project, folder = paths
    monkeypatch.setenv("LOCALAPPDATA", str(folder))
    source = windows.profile_directory(project)
    desktop = folder / "Aether" / "Desktop"
    unpack = project / "_MEI1"
    other = project / "_MEI2"
    unpack.mkdir()
    other.mkdir()
    monkeypatch.setattr(windows.sys, "frozen", True, raising=False)
    assert windows.profile_directory(unpack) == desktop
    for location in (unpack, other):
        (location / "profile-id.txt").write_text(source.name + "\n", encoding="utf-8")
        assert windows.profile_directory(location) == desktop
    source.mkdir(parents=True)
    assert windows.profile_directory(unpack) == windows.profile_directory(other) == source
    (unpack / "profile-id.txt").write_text("../", encoding="utf-8")
    assert windows.profile_directory(unpack) == desktop
    desktop.mkdir()
    assert windows.profile_directory(other) == desktop


@pytest.mark.skipif(os.name != "nt", reason="Windows native startup")
def test_frozen_startup_loads_profile_settings_across_extractions(paths, monkeypatch):
    project, folder = paths
    monkeypatch.setattr(windows.sys, "frozen", True, raising=False)
    monkeypatch.setenv("LOCALAPPDATA", str(folder))
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("DATABASE_URL", "sqlite:///investment_app.db")
    for key in storage.PREFERENCES:
        monkeypatch.setenv(key, "unrelated")
    monkeypatch.delenv("OPENAI_API_KEY")
    monkeypatch.delenv("MAX_SCAN_TICKERS")
    desktop = folder / "Aether" / "Desktop"
    desktop.mkdir(parents=True)
    override = desktop / ".env"
    override.write_text("OPENAI_API_KEY=test-only-marker")
    (project / ".env").write_text("OPENAI_API_KEY=ignored")
    monkeypatch.chdir(project)
    storage.prepare_desktop(project)
    assert os.environ["OPENAI_API_KEY"] == "test-only-marker"
    profile = windows.WindowsProfile(desktop)
    identity = profile.user_id()
    with closing(sqlite3.connect(desktop / storage.DATABASE)) as db:
        seed(db)
    second = project / "_MEI2"
    second.mkdir()
    override.write_text("MAX_SCAN_TICKERS=29")
    monkeypatch.delenv("OPENAI_API_KEY")
    storage.prepare_desktop(second)
    assert os.environ["OPENAI_API_KEY"] == "test-only-marker"
    assert os.environ["MAX_SCAN_TICKERS"] == "29"
    assert profile.user_id() == identity
    assert rows(Path(storage.make_url(os.environ["DATABASE_URL"]).database)) == [("AAPL",)]
    assert not (second / storage.DATABASE).exists()
