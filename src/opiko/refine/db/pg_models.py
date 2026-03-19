"""SQLAlchemy 2.0 model for refine logs."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import Float, ForeignKey, Index, Integer, String, Text
from sqlalchemy import Uuid as SAUuid
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.sql import func

from opiko.ingest.db.pg_models import Base


class RefineLogModel(Base):
    """Persisted refine log entry."""

    __tablename__ = "refine_logs"

    id: Mapped[uuid.UUID] = mapped_column(
        SAUuid, primary_key=True, default=uuid.uuid4
    )
    search_log_id: Mapped[uuid.UUID | None] = mapped_column(
        SAUuid, ForeignKey("search_logs.id", ondelete="SET NULL"), nullable=True
    )
    query_text: Mapped[str] = mapped_column(Text, nullable=False)
    input_chunk_ids: Mapped[list[uuid.UUID] | None] = mapped_column(
        ARRAY(SAUuid)
    )
    input_scores: Mapped[list[float] | None] = mapped_column(ARRAY(Float))
    output_chunk_ids: Mapped[list[uuid.UUID] | None] = mapped_column(
        ARRAY(SAUuid)
    )
    output_rerank_scores: Mapped[list[float] | None] = mapped_column(
        ARRAY(Float)
    )
    steps_applied: Mapped[list[str] | None] = mapped_column(
        ARRAY(String(50))
    )
    rerank_provider: Mapped[str | None] = mapped_column(String(50))
    input_count: Mapped[int] = mapped_column(Integer, nullable=False)
    output_count: Mapped[int] = mapped_column(Integer, nullable=False)
    latency_ms: Mapped[float | None] = mapped_column(Float)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())

    __table_args__ = (
        Index("ix_refine_logs_created_at", "created_at"),
        Index("ix_refine_logs_search_log_id", "search_log_id"),
    )


__all__ = ["RefineLogModel"]
