"""Create session and session_turns tables, add session_id to search_logs.

Revision ID: m4n5o6p7q8r9
Revises: l3m4n5o6p7q8
Create Date: 2026-03-23

"""

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB, UUID

from alembic import op

revision = "m4n5o6p7q8r9"
down_revision = "l3m4n5o6p7q8"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "sessions",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("collection", sa.String(200), nullable=True),
        sa.Column("status", sa.String(20), nullable=False, server_default="active"),
        sa.Column("turn_count", sa.Integer, nullable=False, server_default="0"),
        sa.Column("metadata", JSONB, nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_sessions_status", "sessions", ["status"])
    op.create_index("ix_sessions_collection", "sessions", ["collection"])

    op.create_table(
        "session_turns",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "session_id",
            UUID(as_uuid=True),
            sa.ForeignKey("sessions.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("turn_index", sa.Integer, nullable=False),
        sa.Column("query_text", sa.Text, nullable=False),
        sa.Column("rewritten_query", sa.Text, nullable=True),
        sa.Column("search_log_id", UUID(as_uuid=True), nullable=True),
        sa.Column("result_summary", sa.Text, nullable=True),
        sa.Column("result_chunk_ids", sa.ARRAY(UUID(as_uuid=True)), nullable=True),
        sa.Column("metadata", JSONB, nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )
    op.create_index("ix_session_turns_session_id", "session_turns", ["session_id"])
    op.create_unique_constraint(
        "uq_session_turns_session_turn", "session_turns", ["session_id", "turn_index"]
    )

    # Extend search_logs with session tracking
    op.add_column(
        "search_logs",
        sa.Column("session_id", UUID(as_uuid=True), nullable=True),
    )
    op.create_index("ix_search_logs_session_id", "search_logs", ["session_id"])


def downgrade() -> None:
    op.drop_index("ix_search_logs_session_id", table_name="search_logs")
    op.drop_column("search_logs", "session_id")
    op.drop_table("session_turns")
    op.drop_table("sessions")
