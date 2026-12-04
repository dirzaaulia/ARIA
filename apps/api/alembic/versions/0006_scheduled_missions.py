"""Add scheduled_missions table for recurring automated missions.

Revision ID: 0006_scheduled_missions
Revises: 0005_webauthn_credentials
Create Date: 2026-12-04
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0006_scheduled_missions"
down_revision: str | Sequence[str] | None = "0005_webauthn_credentials"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "scheduled_missions",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("workspace_id", sa.String(64), nullable=False, index=True),
        sa.Column("prompt", sa.Text(), nullable=False),
        sa.Column("cron_expr", sa.String(64), nullable=False),
        sa.Column("mode", sa.String(24), nullable=False, server_default="mission"),
        sa.Column("engine", sa.String(24), nullable=False, server_default="auto"),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("last_status", sa.String(64), nullable=False, server_default=""),
        sa.Column("last_run_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("next_run_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("scheduled_missions")
