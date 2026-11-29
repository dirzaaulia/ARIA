"""Add acp_profiles table for multi-account Antigravity Pro/Plus round-robin pool.

Revision ID: 0003_acp_profiles
Revises: 0002_model_registry
Create Date: 2026-11-29
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003_acp_profiles"
down_revision: str | Sequence[str] | None = "0002_model_registry"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "acp_profiles",
        sa.Column("id", sa.String(80), primary_key=True),
        sa.Column("label", sa.String(120), nullable=False),
        sa.Column("tier", sa.String(24), server_default="pro", index=True),
        sa.Column("app_data_dir", sa.String(180), nullable=False),
        sa.Column("priority", sa.Integer(), server_default="50"),
        sa.Column("enabled", sa.Boolean(), server_default=sa.text("true"), index=True),
        sa.Column("status", sa.String(32), server_default="active", index=True),
        sa.Column("requests_count", sa.Integer(), server_default="0"),
        sa.Column("consecutive_failures", sa.Integer(), server_default="0"),
        sa.Column("cooldown_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("acp_profiles")
