"""create search_logs table

Revision ID: c4d5e6f7g8h9
Revises: a2b3c4d5e6f7
Create Date: 2026-03-15 18:00:00.000000

"""

from typing import Sequence, Union

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "c4d5e6f7g8h9"
down_revision: Union[str, None] = "a2b3c4d5e6f7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "search_logs",
        sa.Column("id", sa.Uuid(), nullable=False, default=sa.text("gen_random_uuid()")),
        sa.Column("query_id", sa.Uuid(), nullable=False),
        sa.Column("query_text", sa.Text(), nullable=False),
        sa.Column("strategy", sa.String(50), nullable=False),
        sa.Column("collection", sa.String(200), nullable=True),
        sa.Column("top_k", sa.Integer(), nullable=False),
        sa.Column("score_threshold", sa.Float(), nullable=False),
        sa.Column("results_count", sa.Integer(), nullable=False),
        sa.Column("result_chunk_ids", postgresql.ARRAY(sa.Uuid()), nullable=True),
        sa.Column("result_scores", postgresql.ARRAY(sa.Float()), nullable=True),
        sa.Column("latency_ms", sa.Float(), nullable=True),
        sa.Column("filters_applied", postgresql.JSONB(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_search_logs_created_at", "search_logs", ["created_at"])
    op.create_index("ix_search_logs_query_id", "search_logs", ["query_id"])


def downgrade() -> None:
    op.drop_index("ix_search_logs_query_id", table_name="search_logs")
    op.drop_index("ix_search_logs_created_at", table_name="search_logs")
    op.drop_table("search_logs")
