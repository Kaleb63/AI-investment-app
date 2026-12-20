"""Check the real Alembic upgrade against an isolated database with existing history."""

from dataclasses import replace
from datetime import UTC, datetime

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, select

from backend.config import PROJECT_ROOT, settings
from backend.models import ResearchObservation, ResearchScan, ScanHistory


def test_upgrade_preserves_pre_snapshot_history(tmp_path, monkeypatch):
    url = f"sqlite:///{(tmp_path / 'migration.db').as_posix()}"
    monkeypatch.setattr("backend.config.settings", replace(settings, database_url=url))
    config = Config()
    config.set_main_option("script_location", str(PROJECT_ROOT / "backend" / "migrations"))
    command.upgrade(config, "20260920_0001")
    engine = create_engine(url)
    try:
        with engine.begin() as db:
            db.execute(
                ScanHistory.__table__.insert(),
                {
                    "id": "legacy",
                    "criteria": {"min_score": 0},
                    "duration_seconds": 1.0,
                    "created_at": datetime.now(UTC),
                    "result_summary": {"matched": 0},
                },
            )
        command.upgrade(config, "head")
        command.check(config)
        inspector = inspect(engine)
        assert inspector.has_table(ResearchScan.__tablename__)
        assert inspector.has_table(ResearchObservation.__tablename__)
        with engine.connect() as db:
            assert db.scalar(select(ScanHistory.criteria)) == {"min_score": 0}
            assert db.scalar(select(ResearchScan.scan_id)) is None
            assert db.scalar(select(ResearchObservation.ticker)) is None
    finally:
        engine.dispose()
