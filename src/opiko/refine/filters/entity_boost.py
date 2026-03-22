"""Entity and keyword score boosting for the refine pipeline."""

from __future__ import annotations

from opiko.retrieve.models import EnrichedResult


class EntityBooster:
    """Boost chunk scores based on entity/keyword overlap with the query.

    Entities matching a query word receive ``boost_weight`` per match.
    Keywords receive half that boost.  Results are re-sorted by the
    adjusted score in descending order.
    """

    def __init__(self, query_text: str, boost_weight: float = 0.1) -> None:
        self._query_words = set(query_text.lower().split())
        self._boost_weight = boost_weight

    def __call__(self, chunks: list[EnrichedResult]) -> list[EnrichedResult]:
        boosted: list[EnrichedResult] = []
        for chunk in chunks:
            boost = 0.0
            if chunk.entities:
                matching = sum(
                    1
                    for e in chunk.entities
                    if e.lower() in self._query_words
                    or any(w in e.lower() for w in self._query_words)
                )
                boost = matching * self._boost_weight
            if chunk.keywords:
                matching = sum(
                    1
                    for k in chunk.keywords
                    if k.lower() in self._query_words
                    or any(w in k.lower() for w in self._query_words)
                )
                boost += matching * self._boost_weight * 0.5
            boosted.append(chunk.model_copy(update={"score": chunk.score + boost}))
        return sorted(boosted, key=lambda c: c.score, reverse=True)
