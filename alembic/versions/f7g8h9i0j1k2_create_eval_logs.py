"""create eval_logs table

Revision ID: f7g8h9i0j1k2
Revises: e6f7g8h9i0j1
Create Date: 2026-03-17 22:00:00.000000

"""

from typing import Sequence, Union

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "f7g8h9i0j1k2"
down_revision: Union[str, None] = "e6f7g8h9i0j1"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "eval_logs",
        sa.Column("id", sa.Uuid(), nullable=False, default=sa.text("gen_random_uuid()")),
        sa.Column("query_text", sa.Text(), nullable=False),
        sa.Column("answer", sa.Text(), nullable=False),
        sa.Column("search_log_id", sa.Uuid(), nullable=True),
        sa.Column("refine_log_id", sa.Uuid(), nullable=True),
        sa.Column("faithfulness", sa.Float(), nullable=False),
        sa.Column("answer_relevancy", sa.Float(), nullable=False),
        sa.Column("context_precision", sa.Float(), nullable=False),
        sa.Column("context_recall", sa.Float(), nullable=False),
        sa.Column("hallucination", sa.Float(), nullable=False),
        sa.Column("citation_accuracy", sa.Float(), nullable=False),
        sa.Column("overall_score", sa.Float(), nullable=False),
        sa.Column("metrics_detail", postgresql.JSONB(), nullable=True),
        sa.Column("feedback_target", sa.String(50), nullable=True),
        sa.Column("feedback_reason", sa.Text(), nullable=True),
        sa.Column("needs_retry", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("judge_model", sa.String(100), nullable=False),
        sa.Column("ground_truth", sa.Text(), nullable=True),
        sa.Column("latency_ms", sa.Float(), nullable=True),
        sa.Column("metadata", postgresql.JSONB(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(
            ["search_log_id"], ["search_logs.id"], ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["refine_log_id"], ["refine_logs.id"], ondelete="SET NULL",
        ),
    )
    op.create_index("ix_eval_logs_created_at", "eval_logs", ["created_at"])
    op.create_index("ix_eval_logs_search_log_id", "eval_logs", ["search_log_id"])
    op.create_index("ix_eval_logs_refine_log_id", "eval_logs", ["refine_log_id"])
    op.create_index("ix_eval_logs_overall_score", "eval_logs", ["overall_score"])
    op.create_index("ix_eval_logs_feedback_target", "eval_logs", ["feedback_target"])


def downgrade() -> None:
    op.drop_index("ix_eval_logs_feedback_target", table_name="eval_logs")
    op.drop_index("ix_eval_logs_overall_score", table_name="eval_logs")
    op.drop_index("ix_eval_logs_refine_log_id", table_name="eval_logs")
    op.drop_index("ix_eval_logs_search_log_id", table_name="eval_logs")
    op.drop_index("ix_eval_logs_created_at", table_name="eval_logs")
    op.drop_table("eval_logs")
