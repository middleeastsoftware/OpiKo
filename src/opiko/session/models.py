"""Pydantic v2 domain models for session management."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class SessionCreate(BaseModel, frozen=True):
    """Request to create a new conversation session."""

    collection: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)
    ttl_minutes: int | None = None


class SessionInfo(BaseModel, frozen=True):
    """Summary of a session (no turns)."""

    id: uuid.UUID
    status: str
    collection: str | None
    turn_count: int
    created_at: datetime
    updated_at: datetime
    expires_at: datetime | None
    metadata: dict[str, Any]


class SessionTurn(BaseModel, frozen=True):
    """A single query-response turn within a session."""

    turn_index: int
    query_text: str
    rewritten_query: str | None
    result_summary: str | None
    result_chunk_ids: list[uuid.UUID] | None
    created_at: datetime


class SessionDetail(SessionInfo, frozen=True):
    """Full session with recent turns."""

    turns: list[SessionTurn] = Field(default_factory=list)
