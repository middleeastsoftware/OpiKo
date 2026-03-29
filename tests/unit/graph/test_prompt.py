"""Tests for opiko.graph.prompt."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from opiko.graph.models import GraphRelation
from opiko.graph.prompt import (
    SYSTEM_PROMPT,
    build_context_string,
    build_llm_messages,
)


# ---------------------------------------------------------------------------
# build_context_string
# ---------------------------------------------------------------------------


class TestBuildContextString:
    def test_empty_inputs_returns_empty_string(self) -> None:
        """build_context_string must return empty string for empty inputs — never None."""
        result = build_context_string([], [])
        assert result == ""
        assert isinstance(result, str)

    def test_entities_only(self) -> None:
        entities = [
            {"name": "Alice", "label": "Person", "description": "A researcher", "source_doc": "doc.pdf"},
        ]
        result = build_context_string(entities, [])
        assert "Entities:" in result
        assert "Alice (Person): A researcher [source: doc.pdf]" in result
        assert "Relations:" not in result

    def test_relations_only(self) -> None:
        relations = [
            GraphRelation(from_entity="Alice", relation_type="WORKS_AT", to_entity="Acme"),
        ]
        result = build_context_string([], relations)
        assert "Relations:" in result
        assert "Alice WORKS_AT Acme" in result
        assert "Entities:" not in result

    def test_entities_and_relations(self) -> None:
        entities = [{"name": "Alice", "label": "Person"}]
        relations = [
            GraphRelation(from_entity="Alice", relation_type="WORKS_AT", to_entity="Acme"),
        ]
        result = build_context_string(entities, relations)
        assert "Entities:" in result
        assert "Relations:" in result

    def test_evidence_truncated_at_200_chars(self) -> None:
        """Evidence text must be truncated at 200 characters."""
        long_evidence = "A" * 300
        relations = [
            GraphRelation(
                from_entity="A", relation_type="R", to_entity="B",
                evidence_text=long_evidence,
            ),
        ]
        result = build_context_string([], relations)
        # Should contain truncated evidence with "..."
        assert "A" * 200 + "..." in result
        assert "A" * 201 not in result.split("...")[0] + "..."

    def test_evidence_not_truncated_when_short(self) -> None:
        short_evidence = "Alice joined in 2020."
        relations = [
            GraphRelation(
                from_entity="A", relation_type="R", to_entity="B",
                evidence_text=short_evidence,
            ),
        ]
        result = build_context_string([], relations)
        assert short_evidence in result
        assert "..." not in result

    def test_description_included(self) -> None:
        relations = [
            GraphRelation(
                from_entity="A", relation_type="R", to_entity="B",
                description="Employment relationship",
            ),
        ]
        result = build_context_string([], relations)
        assert "(Employment relationship)" in result

    def test_entity_without_label(self) -> None:
        entities = [{"name": "Alice"}]
        result = build_context_string(entities, [])
        assert "- Alice" in result
        assert "()" not in result

    def test_entity_without_description(self) -> None:
        entities = [{"name": "Alice", "label": "Person"}]
        result = build_context_string(entities, [])
        assert "- Alice (Person)" in result
        assert ": " not in result.split("- Alice (Person)")[1].split("\n")[0]

    def test_entity_without_source(self) -> None:
        entities = [{"name": "Alice", "label": "Person", "description": "A person"}]
        result = build_context_string(entities, [])
        assert "[source:" not in result


# ---------------------------------------------------------------------------
# build_llm_messages
# ---------------------------------------------------------------------------


def _make_chunk(
    content: str = "chunk text",
    source: str = "doc.pdf",
    section_title: str | None = None,
    page_number: int | None = None,
    graph_context: str | None = None,
) -> MagicMock:
    chunk = MagicMock()
    chunk.content = content
    chunk.source = source
    chunk.section_title = section_title
    chunk.page_number = page_number
    chunk.graph_context = graph_context
    return chunk


class TestBuildLlmMessages:
    def test_system_prompt_is_first(self) -> None:
        messages = build_llm_messages("query", [])
        assert messages[0]["role"] == "system"
        assert messages[0]["content"] == SYSTEM_PROMPT

    def test_user_query_is_last(self) -> None:
        messages = build_llm_messages("my question", [_make_chunk()])
        assert messages[-1]["role"] == "user"
        assert messages[-1]["content"] == "my question"

    def test_graph_context_before_chunks(self) -> None:
        """Query graph context must be a user+assistant pair BEFORE chunks."""
        messages = build_llm_messages(
            "query",
            [_make_chunk()],
            query_graph_context="graph info here",
        )
        # Find the graph context message
        graph_idx = next(
            i for i, m in enumerate(messages)
            if "Knowledge graph context" in m["content"]
        )
        # Next message should be assistant ack
        assert messages[graph_idx + 1]["role"] == "assistant"
        # Chunk message should come after
        chunk_idx = next(
            i for i, m in enumerate(messages)
            if m["role"] == "user" and "Source:" in m["content"]
        )
        assert chunk_idx > graph_idx + 1

    def test_no_graph_context_when_none(self) -> None:
        messages = build_llm_messages("query", [_make_chunk()])
        contents = [m["content"] for m in messages]
        assert not any("Knowledge graph context" in c for c in contents)

    def test_no_graph_context_when_empty_string(self) -> None:
        messages = build_llm_messages("query", [_make_chunk()], query_graph_context="")
        contents = [m["content"] for m in messages]
        assert not any("Knowledge graph context" in c for c in contents)

    def test_conversation_history_capped_at_10(self) -> None:
        """Conversation history must be capped at last 10 messages."""
        history = [
            {"role": "user" if i % 2 == 0 else "assistant", "content": f"msg {i}"}
            for i in range(20)
        ]
        messages = build_llm_messages("query", [], conversation_history=history)
        # Count history messages (not system, not final query)
        history_msgs = [m for m in messages[1:-1] if m["content"].startswith("msg ")]
        assert len(history_msgs) == 10
        # Should be the last 10
        assert history_msgs[0]["content"] == "msg 10"

    def test_history_filters_non_user_assistant(self) -> None:
        history = [
            {"role": "user", "content": "hi"},
            {"role": "system", "content": "should be skipped"},
            {"role": "assistant", "content": "hello"},
        ]
        messages = build_llm_messages("query", [], conversation_history=history)
        contents = [m["content"] for m in messages]
        assert "should be skipped" not in contents

    def test_chunk_block_includes_graph_context(self) -> None:
        """Chunk graph context must be inline within each chunk's text block."""
        chunk = _make_chunk(graph_context="Alice WORKS_AT Acme")
        messages = build_llm_messages("query", [chunk])
        chunk_msg = next(
            m for m in messages if m["role"] == "user" and "Source:" in m["content"]
        )
        assert "Graph context:" in chunk_msg["content"]
        assert "Alice WORKS_AT Acme" in chunk_msg["content"]

    def test_chunk_without_graph_context(self) -> None:
        chunk = _make_chunk(graph_context=None)
        messages = build_llm_messages("query", [chunk])
        chunk_msg = next(
            m for m in messages if m["role"] == "user" and "Source:" in m["content"]
        )
        assert "Graph context:" not in chunk_msg["content"]

    def test_max_context_chars_omits_trailing_chunks(self) -> None:
        """Trailing chunks must be omitted when max_context_chars exceeded."""
        chunks = [_make_chunk(content="A" * 5000) for _ in range(5)]
        messages = build_llm_messages("query", chunks, max_context_chars=8000)
        chunk_msg = next(
            m for m in messages if m["role"] == "user" and "Source:" in m["content"]
        )
        assert "chunks omitted" in chunk_msg["content"]

    def test_max_context_chars_default_is_12000(self) -> None:
        import inspect
        sig = inspect.signature(build_llm_messages)
        assert sig.parameters["max_context_chars"].default == 12000

    def test_chunks_separated_by_dashes(self) -> None:
        chunks = [_make_chunk(content=f"chunk {i}") for i in range(3)]
        messages = build_llm_messages("query", chunks)
        chunk_msg = next(
            m for m in messages if m["role"] == "user" and "Source:" in m["content"]
        )
        assert "---" in chunk_msg["content"]

    def test_chunks_ack_after_chunk_block(self) -> None:
        messages = build_llm_messages("query", [_make_chunk()])
        # Find chunks user message, next should be assistant ack
        chunk_idx = next(
            i for i, m in enumerate(messages)
            if m["role"] == "user" and "Source:" in m["content"]
        )
        assert messages[chunk_idx + 1]["role"] == "assistant"
        assert "reviewed" in messages[chunk_idx + 1]["content"].lower()

    def test_message_order_complete(self) -> None:
        """Full message order: system, graph ctx, ack, history, chunks, ack, query."""
        history = [{"role": "user", "content": "prev"}]
        messages = build_llm_messages(
            "my query",
            [_make_chunk()],
            query_graph_context="graph ctx",
            conversation_history=history,
        )
        roles = [m["role"] for m in messages]
        assert roles[0] == "system"
        assert roles[1] == "user"  # graph context
        assert roles[2] == "assistant"  # graph ack
        assert roles[3] == "user"  # history
        assert roles[4] == "user"  # chunks
        assert roles[5] == "assistant"  # chunks ack
        assert roles[6] == "user"  # query

    def test_section_title_and_page_included(self) -> None:
        chunk = _make_chunk(section_title="Introduction", page_number=5)
        messages = build_llm_messages("query", [chunk])
        chunk_msg = next(
            m for m in messages if m["role"] == "user" and "Source:" in m["content"]
        )
        assert "Section: Introduction" in chunk_msg["content"]
        assert "Page: 5" in chunk_msg["content"]


class TestSystemPrompt:
    def test_is_string(self) -> None:
        assert isinstance(SYSTEM_PROMPT, str)

    def test_mentions_knowledge_graph(self) -> None:
        assert "knowledge graph" in SYSTEM_PROMPT.lower()

    def test_forbids_inventing(self) -> None:
        assert "invent" in SYSTEM_PROMPT.lower()

    def test_mentions_source_citation(self) -> None:
        assert "[source:" in SYSTEM_PROMPT
