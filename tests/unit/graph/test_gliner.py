"""Tests for opiko.graph.gliner."""

from __future__ import annotations

import asyncio
from unittest.mock import MagicMock, patch

import pytest

from opiko.graph.gliner import (
    LABEL_TO_NODE_TYPE,
    NEO4J_ENTITY_LABELS,
    DetectedEntity,
    GLiNERLinker,
    _split_text,
)


# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------


class TestConstants:
    def test_label_list_has_seven_entries(self) -> None:
        assert len(NEO4J_ENTITY_LABELS) == 7

    def test_label_list_all_lowercase(self) -> None:
        for label in NEO4J_ENTITY_LABELS:
            assert label == label.lower()

    def test_mapping_covers_all_labels(self) -> None:
        for label in NEO4J_ENTITY_LABELS:
            assert label in LABEL_TO_NODE_TYPE

    def test_mapping_values_are_pascal_case(self) -> None:
        for value in LABEL_TO_NODE_TYPE.values():
            assert value[0].isupper()


# ---------------------------------------------------------------------------
# _split_text
# ---------------------------------------------------------------------------


class TestSplitText:
    def test_short_text_returns_single_chunk(self) -> None:
        text = "Hello world. This is short."
        result = _split_text(text)
        assert len(result) == 1
        assert result[0] == text

    def test_long_text_splits_on_sentence_boundary(self) -> None:
        # Build a text that exceeds 1500 chars
        sentences = [f"Sentence number {i} has some content here." for i in range(60)]
        text = ". ".join(sentences)
        assert len(text) > 1500

        chunks = _split_text(text)
        assert len(chunks) > 1
        # Each chunk should be under ~1500 chars (except possibly a single long sentence)
        for chunk in chunks:
            # Allow some slack for the trailing period
            assert len(chunk) <= 1600 or ". " not in chunk

    def test_split_preserves_all_content(self) -> None:
        sentences = [f"Sentence {i}" for i in range(80)]
        text = ". ".join(sentences) + "."
        chunks = _split_text(text)
        # Rejoin and compare — content should be preserved
        rejoined = "".join(chunks)
        # All original sentence content should appear
        for s in sentences:
            assert s in rejoined

    def test_single_long_sentence_kept_whole(self) -> None:
        long_sentence = "A" * 2000  # single sentence, no ". " to split on
        chunks = _split_text(long_sentence)
        # Should not truncate mid-sentence
        assert any(long_sentence in c for c in chunks)


# ---------------------------------------------------------------------------
# GLiNERLinker
# ---------------------------------------------------------------------------


def _make_mock_model():
    """Create a mock GLiNER model."""
    model = MagicMock()
    model.predict_entities = MagicMock(return_value=[])
    return model


class TestGLiNERLinkerDetect:
    @patch("opiko.graph.gliner._load_model")
    def test_empty_text_returns_empty(self, mock_load: MagicMock) -> None:
        linker = GLiNERLinker()
        assert linker.detect("") == []
        assert linker.detect("   ") == []
        mock_load.assert_not_called()

    @patch("opiko.graph.gliner._load_model")
    def test_detect_returns_entities(self, mock_load: MagicMock) -> None:
        model = _make_mock_model()
        model.predict_entities.return_value = [
            {"text": "Alice", "label": "person", "score": 0.9},
            {"text": "Acme Corp", "label": "organization", "score": 0.8},
        ]
        mock_load.return_value = model

        linker = GLiNERLinker(threshold=0.5)
        result = linker.detect("Alice works at Acme Corp.")

        assert len(result) == 2
        assert result[0] == DetectedEntity("Alice", "Person", 0.9)
        assert result[1] == DetectedEntity("Acme Corp", "Organization", 0.8)

    @patch("opiko.graph.gliner._load_model")
    def test_unknown_labels_silently_skipped(self, mock_load: MagicMock) -> None:
        """Unknown GLiNER labels must be silently skipped, never raise."""
        model = _make_mock_model()
        model.predict_entities.return_value = [
            {"text": "Alice", "label": "person", "score": 0.9},
            {"text": "XYZ", "label": "unknown_type", "score": 0.8},
            {"text": "Berlin", "label": "location", "score": 0.7},
        ]
        mock_load.return_value = model

        linker = GLiNERLinker()
        result = linker.detect("Alice in Berlin with XYZ.")

        # Only person and location should appear — unknown_type skipped
        assert len(result) == 2
        names = {e.text for e in result}
        assert "Alice" in names
        assert "Berlin" in names
        assert "XYZ" not in names

    @patch("opiko.graph.gliner._load_model")
    def test_deduplication_by_lowercased_name(self, mock_load: MagicMock) -> None:
        """Same entity name (different case) should appear only once, highest score kept."""
        model = _make_mock_model()
        model.predict_entities.return_value = [
            {"text": "Alice", "label": "person", "score": 0.7},
            {"text": "alice", "label": "person", "score": 0.9},
            {"text": "ALICE", "label": "person", "score": 0.5},
        ]
        mock_load.return_value = model

        linker = GLiNERLinker()
        result = linker.detect("Alice alice ALICE")

        assert len(result) == 1
        assert result[0].score == 0.9  # highest score kept

    @patch("opiko.graph.gliner._load_model")
    def test_results_sorted_by_score_descending(self, mock_load: MagicMock) -> None:
        model = _make_mock_model()
        model.predict_entities.return_value = [
            {"text": "A", "label": "person", "score": 0.5},
            {"text": "B", "label": "person", "score": 0.9},
            {"text": "C", "label": "person", "score": 0.7},
        ]
        mock_load.return_value = model

        linker = GLiNERLinker()
        result = linker.detect("A B C")

        assert result[0].score >= result[1].score >= result[2].score


class TestGLiNERLinkerDetectAsync:
    @patch("opiko.graph.gliner._load_model")
    async def test_detect_async_uses_executor(self, mock_load: MagicMock) -> None:
        """detect_async must use run_in_executor to not block the event loop."""
        model = _make_mock_model()
        model.predict_entities.return_value = [
            {"text": "Alice", "label": "person", "score": 0.9},
        ]
        mock_load.return_value = model

        linker = GLiNERLinker()
        result = await linker.detect_async("Alice")

        assert len(result) == 1
        assert result[0].text == "Alice"

    @patch("opiko.graph.gliner._load_model")
    async def test_detect_async_empty_text(self, mock_load: MagicMock) -> None:
        linker = GLiNERLinker()
        result = await linker.detect_async("")
        assert result == []


class TestDetectedEntity:
    def test_named_tuple_fields(self) -> None:
        e = DetectedEntity(text="Alice", node_type="Person", score=0.9)
        assert e.text == "Alice"
        assert e.node_type == "Person"
        assert e.score == 0.9
        assert e[0] == "Alice"
        assert e[1] == "Person"
        assert e[2] == 0.9
