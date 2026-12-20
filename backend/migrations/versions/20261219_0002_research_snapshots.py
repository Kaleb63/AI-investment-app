"""Add per-ticker research snapshots without altering earlier scan summaries."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20261219_0002"
down_revision: str = "20260920_0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "research_scans",
        sa.Column("scan_id", sa.String(36), nullable=False),
        sa.Column("source", sa.String(16), nullable=False),
        sa.Column("model_version", sa.String(64), nullable=False),
        sa.Column("weights", sa.JSON(), nullable=False),
        sa.PrimaryKeyConstraint("scan_id"),
        sa.ForeignKeyConstraint(["scan_id"], ["scan_history.id"], ondelete="CASCADE"),
        sa.CheckConstraint("source IN ('screen', 'ai_screen')", name="ck_research_scan_source"),
    )
    op.create_table(
        "research_observations",
        sa.Column("scan_id", sa.String(36), nullable=False),
        sa.Column("ticker", sa.String(15), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("metrics", sa.JSON(none_as_null=True), nullable=True),
        sa.Column("score", sa.JSON(none_as_null=True), nullable=True),
        sa.Column("passed_criteria", sa.JSON(), nullable=False),
        sa.Column("failed_criteria", sa.JSON(), nullable=False),
        sa.Column("unevaluated_criteria", sa.JSON(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint("scan_id", "ticker"),
        sa.ForeignKeyConstraint(["scan_id"], ["research_scans.scan_id"], ondelete="CASCADE"),
        sa.UniqueConstraint("scan_id", "position", name="uq_research_observation_position"),
        sa.CheckConstraint("position >= 0", name="ck_research_observation_position"),
        sa.CheckConstraint(
            "status IN ('matched', 'rejected', 'insufficient_data', 'error')",
            name="ck_research_observation_status",
        ),
    )
    op.create_index("ix_research_observations_ticker", "research_observations", ["ticker"])


def downgrade() -> None:
    op.drop_table("research_observations")
    op.drop_table("research_scans")
