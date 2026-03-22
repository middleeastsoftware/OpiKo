"""Pydantic v2 domain models for the route module."""

from __future__ import annotations

from pydantic import BaseModel


class RouteDecision(BaseModel, frozen=True):
    """Result of query classification / routing."""

    strategy: str  # "vector" | "keyword" | "hybrid"
    confidence: float
    collection: str | None = None
    reasoning: str = ""
