"""Keep forward results separate from the original scoring evidence."""

import sqlalchemy as sa
from alembic import op

revision = "20261220_0003"
down_revision = "20261219_0002"


def upgrade() -> None:
    op.create_table(
        "research_outcomes",
        sa.Column("scan_id", sa.String(36), primary_key=True),
        sa.Column("ticker", sa.String(15), primary_key=True),
        sa.Column("evaluation_version", sa.String(64), primary_key=True),
        sa.Column("benchmark", sa.String(15), nullable=False),
        sa.Column("horizon_sessions", sa.Integer(), nullable=False),
        sa.Column("data_source", sa.String(128), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("entry_date", sa.Date(), nullable=False),
        sa.Column("exit_date", sa.Date(), nullable=False),
        sa.Column("entry_price", sa.Double()),
        sa.Column("exit_price", sa.Double()),
        sa.Column("benchmark_entry_price", sa.Double()),
        sa.Column("benchmark_exit_price", sa.Double()),
        sa.Column("stock_return", sa.Double()),
        sa.Column("benchmark_return", sa.Double()),
        sa.Column("excess_return", sa.Double()),
        sa.Column("direction", sa.String(4)),
        sa.Column("reason", sa.Text()),
        sa.Column("evaluated_at", sa.DateTime(timezone=True)),
        sa.ForeignKeyConstraint(
            ["scan_id", "ticker"],
            ["research_observations.scan_id", "research_observations.ticker"],
            ondelete="CASCADE",
        ),
        sa.CheckConstraint(
            "status IN ('pending', 'retry', 'completed', 'unavailable')",
            name="ck_research_outcome_status",
        ),
    )


def downgrade() -> None:
    op.drop_table("research_outcomes")
