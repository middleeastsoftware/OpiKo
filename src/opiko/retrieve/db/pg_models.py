"""SQLAlchemy 2.0 model for search logs."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import Float, Index, Integer, String, Text
from sqlalchemy import Uuid as SAUuid
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.sql import func

from opiko.ingest.db.pg_models import Base


class SearchLogModel(Base):
    """Persisted search log entry."""

    __tablename__ = "search_logs"

    id: Mapped[uuid.UUID] = mapped_column(SAUuid, primary_key=True, default=uuid.uuid4)
    query_id: Mapped[uuid.UUID] = mapped_column(SAUuid, nullable=False)
    query_text: Mapped[str] = mapped_column(Text, nullable=False)
    strategy: Mapped[str] = mapped_column(String(50), nullable=False)
    collection: Mapped[str | None] = mapped_column(String(200))
    top_k: Mapped[int] = mapped_column(Integer, nullable=False)
    score_threshold: Mapped[float] = mapped_column(Float, nullable=False)
    results_count: Mapped[int] = mapped_column(Integer, nullable=False)
    result_chunk_ids: Mapped[list[uuid.UUID] | None] = mapped_column(ARRAY(SAUuid))
    result_scores: Mapped[list[float] | None] = mapped_column(ARRAY(Float))
    latency_ms: Mapped[float | None] = mapped_column(Float)
    filters_applied: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())

    session_id: Mapped[uuid.UUID | None] = mapped_column(
        SAUuid, nullable=True, default=None
    )

    __table_args__ = (
        Index("ix_search_logs_created_at", "created_at"),
        Index("ix_search_logs_query_id", "query_id"),
        Index("ix_search_logs_session_id", "session_id"),
    )


__all__ = ["SearchLogModel"]
