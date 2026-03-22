"""Pydantic v2 domain models for the pre-retrieve module."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel


class TransformedQuery(BaseModel, frozen=True):
    """A query that has been transformed by a pre-retrieval strategy."""

    original_text: str
    transformed_text: str
    strategy: str
    metadata: dict[str, Any] = {}


class TransformResult(BaseModel, frozen=True):
    """Result of running the pre-retrieval pipeline."""

    original_query: str
    queries: list[TransformedQuery]
    latency_ms: float
