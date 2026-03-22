"""SQLAlchemy model for eval_logs table."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, Float, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from opiko.ingest.db.pg_models import Base


class EvalLogModel(Base):
    __tablename__ = "eval_logs"

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True,
        default=uuid.uuid4,
    )
    query_text: Mapped[str] = mapped_column(Text, nullable=False)
    answer: Mapped[str] = mapped_column(Text, nullable=False)
    search_log_id: Mapped[uuid.UUID | None] = mapped_column(default=None)
    refine_log_id: Mapped[uuid.UUID | None] = mapped_column(default=None)
    faithfulness: Mapped[float] = mapped_column(Float, nullable=False)
    answer_relevancy: Mapped[float] = mapped_column(Float, nullable=False)
    context_precision: Mapped[float] = mapped_column(Float, nullable=False)
    context_recall: Mapped[float] = mapped_column(Float, nullable=False)
    hallucination: Mapped[float] = mapped_column(Float, nullable=False)
    citation_accuracy: Mapped[float] = mapped_column(Float, nullable=False)
    overall_score: Mapped[float] = mapped_column(Float, nullable=False)
    metrics_detail: Mapped[dict[str, Any] | None] = mapped_column(
        JSONB,
        default=None,
    )
    feedback_target: Mapped[str | None] = mapped_column(
        String(50),
        default=None,
    )
    feedback_reason: Mapped[str | None] = mapped_column(Text, default=None)
    needs_retry: Mapped[bool] = mapped_column(default=False)
    judge_model: Mapped[str] = mapped_column(String(100), nullable=False)
    ground_truth: Mapped[str | None] = mapped_column(Text, default=None)
    latency_ms: Mapped[float | None] = mapped_column(Float, default=None)
    metadata_: Mapped[dict[str, Any] | None] = mapped_column(
        "metadata",
        JSONB,
        default=None,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
