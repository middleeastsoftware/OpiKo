"""Tests for the rule-based query router."""

from __future__ import annotations

import pytest

from opiko.route.rule_router import RuleRouter


@pytest.fixture
def router() -> RuleRouter:
    return RuleRouter()


async def test_quoted_string_routes_to_keyword(router: RuleRouter) -> None:
    decision = await router.route('find "exact phrase" in documents')
    assert decision.strategy == "keyword"
    assert decision.confidence == 0.8
    assert decision.reasoning == "quoted term"


async def test_question_mark_routes_to_vector(router: RuleRouter) -> None:
    decision = await router.route("What are the main findings?")
    assert decision.strategy == "vector"
    assert decision.confidence == 0.7
    assert decision.reasoning == "question form"


async def test_question_word_routes_to_vector(router: RuleRouter) -> None:
    for word in ("what", "how", "why", "when", "where", "who"):
        decision = await router.route(f"{word} is the answer")
        assert decision.strategy == "vector", f"Failed for '{word}'"
        assert decision.reasoning == "question form"


async def test_plain_query_routes_to_hybrid(router: RuleRouter) -> None:
    decision = await router.route("machine learning applications")
    assert decision.strategy == "hybrid"
    assert decision.confidence == 0.5
    assert decision.reasoning == "default"


async def test_question_ending_with_question_mark(router: RuleRouter) -> None:
    decision = await router.route("Tell me about this?")
    assert decision.strategy == "vector"
    assert decision.reasoning == "question form"


async def test_quoted_takes_precedence_over_question(router: RuleRouter) -> None:
    """Quoted term check runs first, so it takes priority."""
    decision = await router.route('What is "machine learning"?')
    assert decision.strategy == "keyword"
    assert decision.reasoning == "quoted term"


async def test_collection_is_none_by_default(router: RuleRouter) -> None:
    decision = await router.route("some query")
    assert decision.collection is None


async def test_decision_is_frozen(router: RuleRouter) -> None:
    decision = await router.route("some query")
    with pytest.raises(Exception):  # noqa: B017
        decision.strategy = "other"  # type: ignore[misc]
