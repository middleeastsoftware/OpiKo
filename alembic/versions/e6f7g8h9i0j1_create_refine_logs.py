"""create refine_logs table

Revision ID: e6f7g8h9i0j1
Revises: d5e6f7g8h9i0
Create Date: 2026-03-17 12:00:00.000000

"""

from typing import Sequence, Union

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "e6f7g8h9i0j1"
down_revision: Union[str, None] = "d5e6f7g8h9i0"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "refine_logs",
        sa.Column("id", sa.Uuid(), nullable=False, default=sa.text("gen_random_uuid()")),
        sa.Column("search_log_id", sa.Uuid(), nullable=True),
        sa.Column("query_text", sa.Text(), nullable=False),
        sa.Column("input_chunk_ids", postgresql.ARRAY(sa.Uuid()), nullable=True),
        sa.Column("input_scores", postgresql.ARRAY(sa.Float()), nullable=True),
        sa.Column("output_chunk_ids", postgresql.ARRAY(sa.Uuid()), nullable=True),
        sa.Column("output_rerank_scores", postgresql.ARRAY(sa.Float()), nullable=True),
        sa.Column("steps_applied", postgresql.ARRAY(sa.String(50)), nullable=True),
        sa.Column("rerank_provider", sa.String(50), nullable=True),
        sa.Column("input_count", sa.Integer(), nullable=False),
        sa.Column("output_count", sa.Integer(), nullable=False),
        sa.Column("latency_ms", sa.Float(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(
            ["search_log_id"], ["search_logs.id"], ondelete="SET NULL"
        ),
    )
    op.create_index("ix_refine_logs_created_at", "refine_logs", ["created_at"])
    op.create_index("ix_refine_logs_search_log_id", "refine_logs", ["search_log_id"])


def downgrade() -> None:
    op.drop_index("ix_refine_logs_search_log_id", table_name="refine_logs")
    op.drop_index("ix_refine_logs_created_at", table_name="refine_logs")
    op.drop_table("refine_logs")
