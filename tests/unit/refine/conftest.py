"""Shared fixtures for refine unit tests."""

from __future__ import annotations

import uuid

from opiko.retrieve.models import EnrichedResult


def make_enriched_result(
    chunk_id: uuid.UUID | None = None,
    document_id: uuid.UUID | None = None,
    score: float = 0.9,
    content: str = "test content for refine module",
    content_hash: str = "a" * 64,
    embedding: list[float] | None = None,
    **kwargs: object,
) -> EnrichedResult:
    defaults: dict[str, object] = dict(
        chunk_id=chunk_id or uuid.uuid4(),
        document_id=document_id or uuid.uuid4(),
        score=score,
        content=content,
        chunk_index=0,
        source="/test.pdf",
        file_type="pdf",
        content_hash=content_hash,
        embedding=embedding,
    )
    defaults.update(kwargs)
    return EnrichedResult(**defaults)
