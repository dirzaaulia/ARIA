"""Initial A.R.I.A. PostgreSQL + pgvector schema.

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-11-27
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from pgvector.sqlalchemy import Vector
from sqlalchemy.dialects import postgresql

revision: str = "0001_initial_schema"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.execute("CREATE EXTENSION IF NOT EXISTS pgcrypto")

    op.create_table(
        "workspaces",
        sa.Column("id", sa.String(80), primary_key=True),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("path", sa.Text(), nullable=False, unique=True),
        sa.Column("default_branch", sa.String(64), server_default="main"),
        sa.Column("stack", sa.String(64), server_default="auto"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "conversations",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("workspace_id", sa.String(80), nullable=False, index=True),
        sa.Column("title", sa.String(160), nullable=False),
        sa.Column("worktree_path", sa.Text(), nullable=True),
        sa.Column("worktree_branch", sa.String(128), nullable=True),
        sa.Column("acp_session_id", sa.String(128), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "conversation_messages",
        sa.Column("seq", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column(
            "conversation_id",
            sa.String(64),
            sa.ForeignKey("conversations.id", ondelete="CASCADE"),
            index=True,
        ),
        sa.Column("mission_id", sa.String(64), nullable=True),
        sa.Column("role", sa.String(32), nullable=False),
        sa.Column("content", sa.Text(), server_default=""),
        sa.Column("msg_meta", postgresql.JSONB(), server_default="{}"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "missions",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("workspace_id", sa.String(80), nullable=False, index=True),
        sa.Column("conversation_id", sa.String(64), nullable=True, index=True),
        sa.Column("objective", sa.Text(), nullable=False),
        sa.Column("mode", sa.String(24), nullable=False),
        sa.Column("status", sa.String(32), nullable=False, index=True),
        sa.Column("plan_steps", postgresql.JSONB(), server_default="[]"),
        sa.Column("active_roles", postgresql.JSONB(), server_default="[]"),
        sa.Column("worktree_path", sa.Text(), nullable=True),
        sa.Column("worktree_branch", sa.String(128), nullable=True),
        sa.Column("final_output", sa.Text(), server_default=""),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "mission_events",
        sa.Column("seq", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("mission_id", sa.String(64), sa.ForeignKey("missions.id", ondelete="CASCADE"), index=True),
        sa.Column("kind", sa.String(48), nullable=False),
        sa.Column("agent_role", sa.String(48), nullable=True),
        sa.Column("payload", postgresql.JSONB(), server_default="{}"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "approvals",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("mission_id", sa.String(64), sa.ForeignKey("missions.id", ondelete="CASCADE"), index=True),
        sa.Column("action_type", sa.String(64), nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("details", postgresql.JSONB(), server_default="{}"),
        sa.Column("risk_level", sa.String(24), server_default="high"),
        sa.Column("status", sa.String(24), server_default="pending", index=True),
        sa.Column("decision_note", sa.Text(), server_default=""),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "memories",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("workspace_id", sa.String(80), nullable=False, index=True),
        sa.Column("title", sa.String(240), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("tags", postgresql.JSONB(), server_default="[]"),
        sa.Column("verified", sa.Boolean(), server_default=sa.text("true")),
        sa.Column("embedding", Vector(384), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index(
        "ix_memories_embedding_hnsw",
        "memories",
        ["embedding"],
        postgresql_using="hnsw",
        postgresql_ops={"embedding": "vector_cosine_ops"},
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_memories_fts ON memories "
        "USING GIN (to_tsvector('english', title || ' ' || content))"
    )
    op.create_table(
        "otel_spans",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("mission_id", sa.String(64), nullable=False, index=True),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("status", sa.String(24), server_default="ok"),
        sa.Column("duration_ms", sa.Integer(), server_default="0"),
        sa.Column("attributes", postgresql.JSONB(), server_default="{}"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade() -> None:
    for tbl in (
        "otel_spans",
        "memories",
        "approvals",
        "mission_events",
        "missions",
        "conversation_messages",
        "conversations",
        "workspaces",
    ):
        op.drop_table(tbl)
