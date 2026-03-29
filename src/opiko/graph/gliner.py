"""GLiNER-based entity linker for Knowledge Graph integration."""

from __future__ import annotations

import asyncio
import functools
from typing import NamedTuple

from loguru import logger

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

NEO4J_ENTITY_LABELS: list[str] = [
    "person",
    "organization",
    "location",
    "concept",
    "event",
    "product",
    "document",
]

LABEL_TO_NODE_TYPE: dict[str, str] = {
    "person": "Person",
    "organization": "Organization",
    "location": "Location",
    "concept": "Concept",
    "event": "Event",
    "product": "Product",
    "document": "Document",
}

_MAX_CHUNK_CHARS = 1500


# ---------------------------------------------------------------------------
# Model loader (cached — loaded once per process)
# ---------------------------------------------------------------------------


@functools.lru_cache(maxsize=1)
def _load_model(model_name: str):  # noqa: ANN201
    """Load and cache the GLiNER model."""
    from gliner import GLiNER

    logger.info("Loading GLiNER model: {}", model_name)
    model = GLiNER.from_pretrained(model_name)
    logger.info("GLiNER model loaded successfully")
    return model


# ---------------------------------------------------------------------------
# Data structures
# ---------------------------------------------------------------------------


class DetectedEntity(NamedTuple):
    """An entity detected by GLiNER and mapped to a Neo4j node type."""

    text: str
    node_type: str
    score: float


# ---------------------------------------------------------------------------
# Text splitting
# ---------------------------------------------------------------------------


def _split_text(text: str) -> list[str]:
    """Split *text* into chunks of at most ~1500 characters on sentence boundaries.

    Splits on ". " to avoid truncating mid-sentence. If a single sentence
    exceeds the limit it is kept whole — never truncated.
    """
    if len(text) <= _MAX_CHUNK_CHARS:
        return [text]

    sentences = text.split(". ")
    chunks: list[str] = []
    current: list[str] = []
    current_len = 0

    for sentence in sentences:
        # +2 accounts for the ". " delimiter that will be rejoined
        addition = len(sentence) + (2 if current else 0)

        if current and current_len + addition > _MAX_CHUNK_CHARS:
            chunks.append(". ".join(current) + ".")
            current = [sentence]
            current_len = len(sentence)
        else:
            current.append(sentence)
            current_len += addition

    if current:
        trailing = ". ".join(current)
        # Only add the period back if the original text didn't end mid-sentence
        if not trailing.endswith("."):
            trailing += "."
        chunks.append(trailing)

    return chunks


# ---------------------------------------------------------------------------
# GLiNERLinker
# ---------------------------------------------------------------------------


class GLiNERLinker:
    """Detect and classify entities using a GLiNER model.

    Parameters
    ----------
    model_name:
        HuggingFace model identifier. Downloaded on first use.
    threshold:
        Minimum GLiNER confidence to accept a prediction.
    labels:
        Lowercase entity labels passed to GLiNER. Defaults to
        :data:`NEO4J_ENTITY_LABELS`.
    """

    def __init__(
        self,
        model_name: str = "urchade/gliner_multi-v2.1",
        threshold: float = 0.5,
        labels: list[str] | None = None,
    ) -> None:
        self._model_name = model_name
        self._threshold = threshold
        self._labels = labels or list(NEO4J_ENTITY_LABELS)

    def detect(self, text: str) -> list[DetectedEntity]:
        """Detect entities in *text* (synchronous, CPU-bound).

        Returns a deduplicated list sorted by score descending.
        """
        if not text or not text.strip():
            return []

        model = _load_model(self._model_name)
        chunks = _split_text(text)

        # Collect raw predictions across all chunks
        raw: list[DetectedEntity] = []
        for chunk in chunks:
            predictions = model.predict_entities(
                chunk, self._labels, threshold=self._threshold
            )
            for pred in predictions:
                node_type = LABEL_TO_NODE_TYPE.get(pred["label"])
                if node_type is None:
                    # Unknown label — silently skip
                    continue
                raw.append(
                    DetectedEntity(
                        text=pred["text"],
                        node_type=node_type,
                        score=pred["score"],
                    )
                )

        # Deduplicate by lowercased name — keep highest score
        best: dict[str, DetectedEntity] = {}
        for entity in raw:
            key = entity.text.lower()
            existing = best.get(key)
            if existing is None or entity.score > existing.score:
                best[key] = entity

        return sorted(best.values(), key=lambda e: e.score, reverse=True)

    async def detect_async(self, text: str) -> list[DetectedEntity]:
        """Async wrapper around :meth:`detect`.

        Runs the CPU-bound GLiNER call in a thread pool executor so it
        does not block the event loop.
        """
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(None, self.detect, text)
