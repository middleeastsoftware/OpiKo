"""Quality filters for refine pipeline."""

from __future__ import annotations

from opiko.retrieve.models import EnrichedResult


class MinLengthFilter:
    """Drop chunks with content shorter than min_length."""

    def __init__(self, min_length: int = 20) -> None:
        self._min_length = min_length

    def __call__(self, chunks: list[EnrichedResult]) -> list[EnrichedResult]:
        return [c for c in chunks if len(c.content) >= self._min_length]


class ScoreFilter:
    """Drop chunks below a minimum original score threshold."""

    def __init__(self, min_score: float | None = None) -> None:
        self._min_score = min_score

    def __call__(self, chunks: list[EnrichedResult]) -> list[EnrichedResult]:
        if self._min_score is None:
            return list(chunks)
        return [c for c in chunks if c.score >= self._min_score]
