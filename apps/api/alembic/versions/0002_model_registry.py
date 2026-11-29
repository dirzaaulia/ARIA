"""Add centralized model_registry table for $0 LLM ecosystem.

Revision ID: 0002_model_registry
Revises: 0001_initial_schema
Create Date: 2026-11-29
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0002_model_registry"
down_revision: str | Sequence[str] | None = "0001_initial_schema"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "model_registry",
        sa.Column("id", sa.String(180), primary_key=True),
        sa.Column("provider", sa.String(64), nullable=False),
        sa.Column("gateway", sa.String(64), nullable=False, index=True),
        sa.Column("model_id", sa.String(140), nullable=False),
        sa.Column("display_name", sa.String(160), nullable=False),
        sa.Column("upstream_model", sa.String(140), nullable=True),
        sa.Column("access_type", sa.String(32), server_default="free-tier"),
        sa.Column("authentication", sa.String(32), server_default="api-key"),
        sa.Column("trust_tier", sa.String(32), server_default="trusted", index=True),
        sa.Column("capabilities", postgresql.JSONB(), server_default="[]"),
        sa.Column("context_window", sa.Integer(), nullable=True),
        sa.Column("max_output_tokens", sa.Integer(), nullable=True),
        sa.Column("quota", postgresql.JSONB(), server_default="{}"),
        sa.Column("pricing", postgresql.JSONB(), server_default="{}"),
        sa.Column("status", sa.String(24), server_default="unverified", index=True),
        sa.Column("health_score", sa.Float(), server_default="100.0"),
        sa.Column("benchmark_score", sa.Float(), server_default="0.0"),
        sa.Column("category_scores", postgresql.JSONB(), server_default="{}"),
        sa.Column("priority", sa.Integer(), server_default="50"),
        sa.Column("discovery_source", sa.String(160), server_default=""),
        sa.Column("last_verified", sa.DateTime(timezone=True), nullable=True),
        sa.Column("consecutive_failures", sa.Integer(), server_default="0"),
        sa.Column("avg_latency_ms", sa.Float(), server_default="0.0"),
        sa.Column("cooldown_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("model_registry")
