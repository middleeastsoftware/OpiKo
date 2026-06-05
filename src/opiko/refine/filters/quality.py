"""Quality filters for refine pipeline."""

from __future__ import annotations

from opiko.refine.models import DroppedChunk
from opiko.retrieve.models import EnrichedResult


class MinLengthFilter:
    """Drop chunks with content shorter than min_length."""

    def __init__(self, min_length: int = 20) -> None:
        self._min_length = min_length

    def apply(
        self, chunks: list[EnrichedResult]
    ) -> tuple[list[EnrichedResult], list[DroppedChunk]]:
        """Filter chunks, returning ``(survivors, dropped)``."""
        survivors: list[EnrichedResult] = []
        dropped: list[DroppedChunk] = []
        for c in chunks:
            if len(c.content) >= self._min_length:
                survivors.append(c)
            else:
                dropped.append(
                    DroppedChunk(chunk_id=c.chunk_id, reason="min_length")
                )
        return survivors, dropped

    def __call__(self, chunks: list[EnrichedResult]) -> list[EnrichedResult]:
        return self.apply(chunks)[0]


class ScoreFilter:
    """Drop chunks below a minimum original score threshold."""

    def __init__(self, min_score: float | None = None) -> None:
        self._min_score = min_score

    def apply(
        self, chunks: list[EnrichedResult]
    ) -> tuple[list[EnrichedResult], list[DroppedChunk]]:
        """Filter chunks, returning ``(survivors, dropped)``."""
        if self._min_score is None:
            return list(chunks), []
        survivors: list[EnrichedResult] = []
        dropped: list[DroppedChunk] = []
        for c in chunks:
            if c.score >= self._min_score:
                survivors.append(c)
            else:
                dropped.append(DroppedChunk(chunk_id=c.chunk_id, reason="score"))
        return survivors, dropped

    def __call__(self, chunks: list[EnrichedResult]) -> list[EnrichedResult]:
        return self.apply(chunks)[0]
