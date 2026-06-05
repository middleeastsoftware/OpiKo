"""SQLAlchemy 2.0 model for pipeline run headers.

Only the lightweight, queryable header fields of a :class:`PipelineRun` are
persisted here. The heavy per-stage payloads (``stages``) live in MongoDB and
are written by a separate task.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, Float, Index, String, Text
from sqlalchemy import Uuid as SAUuid
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.sql import func

from opiko.ingest.db.pg_models import Base


class PipelineRunModel(Base):
    """Persisted header for a single end-to-end pipeline run."""

    __tablename__ = "pipeline_runs"

    id: Mapped[uuid.UUID] = mapped_column(SAUuid, primary_key=True, default=uuid.uuid4)
    query: Mapped[str] = mapped_column(Text, nullable=False)
    collection: Mapped[str | None] = mapped_column(String(100))
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    total_latency_ms: Mapped[float] = mapped_column(Float, nullable=False)
    config: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default="{}"
    )
    # Loose cross-module references — no hard FK constraints by design.
    search_log_id: Mapped[uuid.UUID | None] = mapped_column(SAUuid)
    refine_log_id: Mapped[uuid.UUID | None] = mapped_column(SAUuid)

    __table_args__ = (
        Index("ix_pipeline_runs_created_at", "created_at"),
        Index("ix_pipeline_runs_collection", "collection"),
    )


__all__ = ["PipelineRunModel"]
