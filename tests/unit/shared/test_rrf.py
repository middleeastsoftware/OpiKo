"""Tests for Reciprocal Rank Fusion."""

from __future__ import annotations

import uuid

import pytest

from opiko.shared.rrf import reciprocal_rank_fusion


@pytest.fixture
def ids() -> list[uuid.UUID]:
    """Fixed UUIDs for deterministic tests."""
    return [uuid.UUID(int=i) for i in range(10)]


def test_single_list(ids: list[uuid.UUID]) -> None:
    """RRF of a single list preserves order."""
    ranked = [(ids[0], 0.9), (ids[1], 0.8), (ids[2], 0.7)]
    result = reciprocal_rank_fusion([ranked])
    result_ids = [item_id for item_id, _ in result]
    assert result_ids == [ids[0], ids[1], ids[2]]


def test_two_lists_same_order(ids: list[uuid.UUID]) -> None:
    """Items in both lists get higher RRF scores."""
    list1 = [(ids[0], 0.9), (ids[1], 0.8)]
    list2 = [(ids[0], 0.85), (ids[1], 0.7)]
    result = reciprocal_rank_fusion([list1, list2])
    result_ids = [item_id for item_id, _ in result]
    assert result_ids[0] == ids[0]
    assert result_ids[1] == ids[1]


def test_item_in_multiple_lists_scores_higher(ids: list[uuid.UUID]) -> None:
    """An item appearing in multiple lists accumulates RRF score."""
    # ids[2] appears at rank 0 in both lists
    list1 = [(ids[2], 0.9), (ids[0], 0.5)]
    list2 = [(ids[2], 0.8), (ids[1], 0.6)]
    result = reciprocal_rank_fusion([list1, list2], k=60)

    scores = dict(result)
    # ids[2] should have score = 2 * (1/(60+0+1)) = 2/61
    expected_score = 2.0 / 61.0
    assert abs(scores[ids[2]] - expected_score) < 1e-10

    # ids[0] appears only in list1 at rank 1: 1/(60+1+1) = 1/62
    assert abs(scores[ids[0]] - 1.0 / 62.0) < 1e-10


def test_rrf_math_known_values(ids: list[uuid.UUID]) -> None:
    """Verify exact RRF scores with k=60 (standard)."""
    list1 = [(ids[0], 0.9), (ids[1], 0.8), (ids[2], 0.7)]
    list2 = [(ids[1], 0.95), (ids[2], 0.85), (ids[3], 0.6)]

    result = reciprocal_rank_fusion([list1, list2], k=60)
    scores = dict(result)

    # ids[0]: rank 0 in list1 only => 1/61
    assert abs(scores[ids[0]] - 1.0 / 61.0) < 1e-10

    # ids[1]: rank 1 in list1 + rank 0 in list2 => 1/62 + 1/61
    assert abs(scores[ids[1]] - (1.0 / 62.0 + 1.0 / 61.0)) < 1e-10

    # ids[2]: rank 2 in list1 + rank 1 in list2 => 1/63 + 1/62
    assert abs(scores[ids[2]] - (1.0 / 63.0 + 1.0 / 62.0)) < 1e-10

    # ids[3]: rank 2 in list2 only => 1/63
    assert abs(scores[ids[3]] - 1.0 / 63.0) < 1e-10


def test_rrf_ordering(ids: list[uuid.UUID]) -> None:
    """Result is sorted by descending RRF score."""
    list1 = [(ids[0], 0.9), (ids[1], 0.8)]
    list2 = [(ids[1], 0.95), (ids[0], 0.7)]
    # ids[1] has ranks (1, 0), ids[0] has ranks (0, 1)
    # Both have score 1/61 + 1/62 => same score, but sorted stably
    result = reciprocal_rank_fusion([list1, list2])
    scores = [score for _, score in result]
    assert scores == sorted(scores, reverse=True)


def test_empty_lists() -> None:
    """RRF of empty input returns empty."""
    assert reciprocal_rank_fusion([]) == []
    assert reciprocal_rank_fusion([[]]) == []


def test_custom_k(ids: list[uuid.UUID]) -> None:
    """Different k values change the scores."""
    ranked = [(ids[0], 0.9)]
    result_default = reciprocal_rank_fusion([ranked], k=60)
    result_small_k = reciprocal_rank_fusion([ranked], k=1)

    score_default = result_default[0][1]
    score_small_k = result_small_k[0][1]

    # With k=1: 1/(1+0+1) = 0.5
    # With k=60: 1/(60+0+1) ~ 0.016
    assert score_small_k > score_default
    assert abs(score_small_k - 0.5) < 1e-10
    assert abs(score_default - 1.0 / 61.0) < 1e-10


def test_disjoint_lists(ids: list[uuid.UUID]) -> None:
    """Items only in one list get their single-list RRF score."""
    list1 = [(ids[0], 0.9)]
    list2 = [(ids[1], 0.9)]
    result = reciprocal_rank_fusion([list1, list2], k=60)
    scores = dict(result)
    # Both at rank 0 in their respective lists, so equal score
    assert abs(scores[ids[0]] - scores[ids[1]]) < 1e-10
