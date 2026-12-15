"""Reconcile the database schema with the ORM models (alembic check drift).

Earlier migrations created these columns as nullable while the ORM declares them
NOT NULL. Existing NULLs are backfilled with the column's own server default
first, so the ALTER only fails if a column without a default still holds NULLs.
Also stores webauthn_credentials.transports as JSONB, like every other JSON column.

Revision ID: 0007_schema_reconcile
Revises: 0006_scheduled_missions
Create Date: 2026-12-14
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0007_schema_reconcile"
down_revision: str | Sequence[str] | None = "0006_scheduled_missions"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

NOT_NULL_COLUMNS: dict[str, tuple[str, ...]] = {
    "acp_profiles": ("tier", "priority", "enabled", "status", "requests_count", "consecutive_failures"),
    "approvals": ("mission_id", "details", "risk_level", "status", "decision_note"),
    "conversation_messages": ("conversation_id", "content", "msg_meta"),
    "memories": ("tags", "verified"),
    "mission_events": ("mission_id", "payload"),
    "missions": ("plan_steps", "active_roles", "final_output"),
    "model_registry": (
        "access_type",
        "authentication",
        "trust_tier",
        "capabilities",
        "quota",
        "pricing",
        "status",
        "health_score",
        "benchmark_score",
        "category_scores",
        "priority",
        "discovery_source",
        "consecutive_failures",
        "avg_latency_ms",
    ),
    "otel_spans": ("status", "duration_ms", "attributes"),
    "workspaces": ("default_branch", "stack"),
}


def _set_nullable(nullable: bool) -> None:
    for table, columns in NOT_NULL_COLUMNS.items():
        for column in columns:
            if not nullable:
                # Identifiers come from the constant NOT_NULL_COLUMNS mapping, never user input.
                stmt = f'UPDATE "{table}" SET "{column}" = DEFAULT WHERE "{column}" IS NULL'  # noqa: S608
                op.execute(sa.text(stmt))
            op.alter_column(table, column, nullable=nullable)


def upgrade() -> None:
    _set_nullable(False)
    op.alter_column(
        "webauthn_credentials",
        "transports",
        type_=postgresql.JSONB(),
        existing_type=sa.JSON(),
        postgresql_using="transports::jsonb",
    )


def downgrade() -> None:
    op.alter_column(
        "webauthn_credentials",
        "transports",
        type_=sa.JSON(),
        existing_type=postgresql.JSONB(),
        postgresql_using="transports::json",
    )
    _set_nullable(True)
