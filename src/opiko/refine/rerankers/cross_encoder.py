"""Cross-encoder reranker using sentence-transformers."""

from __future__ import annotations

import asyncio
import math

from opentelemetry import trace
from sentence_transformers import CrossEncoder

from opiko.refine.rerankers.base import BaseReranker
from opiko.retrieve.models import EnrichedResult

tracer = trace.get_tracer(__name__)


def _sigmoid(x: float) -> float:
    """Normalize raw logit to [0, 1] range."""
    return 1.0 / (1.0 + math.exp(-x))


class CrossEncoderReranker(BaseReranker):
    """Rerank chunks using a local cross-encoder model.

    Model is loaded once at instantiation and reused across calls.
    """

    def __init__(
        self,
        model_name: str = "cross-encoder/ms-marco-MiniLM-L-6-v2",
    ) -> None:
        self._model = CrossEncoder(model_name)
        self._model_name = model_name

    async def rerank(
        self,
        query: str,
        chunks: list[EnrichedResult],
    ) -> list[tuple[EnrichedResult, float]]:
        with tracer.start_as_current_span("refine.rerank.cross_encoder") as span:
            span.set_attribute("query_length", len(query))
            span.set_attribute("input_count", len(chunks))
            span.set_attribute("model", self._model_name)

            pairs = [(query, c.content) for c in chunks]
            raw_scores = await asyncio.to_thread(self._model.predict, pairs)

            scored = [
                (chunk, _sigmoid(float(score)))
                for chunk, score in zip(chunks, raw_scores, strict=True)
            ]
            scored.sort(key=lambda x: x[1], reverse=True)
            return scored
