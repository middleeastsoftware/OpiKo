"""Reciprocal Rank Fusion for merging multiple ranked result lists."""

from __future__ import annotations

import uuid


def reciprocal_rank_fusion(
    ranked_lists: list[list[tuple[uuid.UUID, float]]],
    k: int = 60,
) -> list[tuple[uuid.UUID, float]]:
    """Merge multiple ranked lists using Reciprocal Rank Fusion.

    Each input list is a sequence of ``(item_id, original_score)`` tuples
    ordered by descending relevance.  The RRF score for an item is the sum
    of ``1 / (k + rank + 1)`` across all lists in which it appears (rank
    is 0-based).

    Returns a single merged list sorted by descending RRF score.
    """
    scores: dict[uuid.UUID, float] = {}
    for ranked_list in ranked_lists:
        for rank, (item_id, _) in enumerate(ranked_list):
            scores[item_id] = scores.get(item_id, 0.0) + 1.0 / (k + rank + 1)
    return sorted(scores.items(), key=lambda x: x[1], reverse=True)
