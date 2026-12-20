import uuid
from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    ForeignKeyConstraint,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.database import Base


def utc_now() -> datetime:
    return datetime.now(UTC)


def new_id() -> str:
    return str(uuid.uuid4())


class User(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    email: Mapped[str] = mapped_column(String(320), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)

    plaid_items: Mapped[list["PlaidItem"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )
    watchlist_entries: Mapped[list["WatchlistEntry"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )


class PlaidItem(Base):
    __tablename__ = "plaid_items"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    plaid_item_id: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    encrypted_access_token: Mapped[str] = mapped_column(Text)
    institution_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    institution_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    account_metadata: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    connection_status: Mapped[str] = mapped_column(String(32), default="active")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now
    )

    user: Mapped[User] = relationship(back_populates="plaid_items")


class SavedScreen(Base):
    __tablename__ = "saved_screens"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    criteria: Mapped[dict[str, Any]] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class WatchlistEntry(Base):
    __tablename__ = "watchlist_entries"
    __table_args__ = (UniqueConstraint("user_id", "ticker", name="uq_watchlist_user_ticker"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    ticker: Mapped[str] = mapped_column(String(15), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)

    user: Mapped[User] = relationship(back_populates="watchlist_entries")


class AnalysisHistory(Base):
    __tablename__ = "analysis_history"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    user_id: Mapped[str | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    ticker: Mapped[str] = mapped_column(String(15), index=True)
    metrics_snapshot: Mapped[dict[str, Any]] = mapped_column(JSON)
    score_snapshot: Mapped[dict[str, Any]] = mapped_column(JSON)
    overall_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, index=True
    )


class ScanHistory(Base):
    __tablename__ = "scan_history"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    user_id: Mapped[str | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    criteria: Mapped[dict[str, Any]] = mapped_column(JSON)
    stocks_analyzed: Mapped[int] = mapped_column(default=0)
    matches: Mapped[int] = mapped_column(default=0)
    failures: Mapped[int] = mapped_column(default=0)
    duration_seconds: Mapped[float] = mapped_column(Float)
    result_summary: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, index=True
    )


class ResearchScan(Base):
    """Freeze the research model and weights for a scan. ScanHistory owns the record."""

    __tablename__ = "research_scans"
    __table_args__ = (
        CheckConstraint("source IN ('screen', 'ai_screen')", name="ck_research_scan_source"),
    )

    scan_id: Mapped[str] = mapped_column(
        ForeignKey("scan_history.id", ondelete="CASCADE"), primary_key=True
    )
    source: Mapped[str] = mapped_column(String(16))
    model_version: Mapped[str] = mapped_column(String(64))
    weights: Mapped[dict[str, float]] = mapped_column(JSON)


class ResearchObservation(Base):
    """Record one ticker's original evidence in request order, including missing data."""

    __tablename__ = "research_observations"
    __table_args__ = (
        UniqueConstraint("scan_id", "position", name="uq_research_observation_position"),
        CheckConstraint("position >= 0", name="ck_research_observation_position"),
        CheckConstraint(
            "status IN ('matched', 'rejected', 'insufficient_data', 'error')",
            name="ck_research_observation_status",
        ),
    )

    scan_id: Mapped[str] = mapped_column(
        ForeignKey("research_scans.scan_id", ondelete="CASCADE"), primary_key=True
    )
    ticker: Mapped[str] = mapped_column(String(15), primary_key=True, index=True)
    position: Mapped[int]
    status: Mapped[str] = mapped_column(String(24))
    metrics: Mapped[dict[str, Any] | None] = mapped_column(JSON(none_as_null=True))
    score: Mapped[dict[str, Any] | None] = mapped_column(JSON(none_as_null=True))
    passed_criteria: Mapped[list[str]] = mapped_column(JSON, default=list)
    failed_criteria: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    unevaluated_criteria: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    reason: Mapped[str | None] = mapped_column(Text)


class ResearchOutcome(Base):
    __tablename__ = "research_outcomes"
    __table_args__ = (
        ForeignKeyConstraint(
            ["scan_id", "ticker"],
            ["research_observations.scan_id", "research_observations.ticker"],
            ondelete="CASCADE",
        ),
        CheckConstraint(
            "status IN ('pending', 'retry', 'completed', 'unavailable')",
            name="ck_research_outcome_status",
        ),
    )

    scan_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    ticker: Mapped[str] = mapped_column(String(15), primary_key=True)
    evaluation_version: Mapped[str] = mapped_column(String(64), primary_key=True)
    benchmark: Mapped[str] = mapped_column(String(15))
    horizon_sessions: Mapped[int]
    data_source: Mapped[str] = mapped_column(String(128))
    status: Mapped[str] = mapped_column(String(16))
    entry_date: Mapped[date]
    exit_date: Mapped[date]
    entry_price: Mapped[float | None]
    exit_price: Mapped[float | None]
    benchmark_entry_price: Mapped[float | None]
    benchmark_exit_price: Mapped[float | None]
    stock_return: Mapped[float | None]
    benchmark_return: Mapped[float | None]
    excess_return: Mapped[float | None]
    direction: Mapped[str | None] = mapped_column(String(4))
    reason: Mapped[str | None] = mapped_column(Text)
    evaluated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
