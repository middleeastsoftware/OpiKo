"""Deduplication filters for refine pipeline."""

from __future__ import annotations

import numpy as np
from opentelemetry import trace

from opiko.refine.models import DroppedChunk
from opiko.retrieve.models import EnrichedResult

tracer = trace.get_tracer(__name__)


class HashDedup:
    """Remove exact-duplicate chunks by content_hash. O(1) set lookup."""

    def apply(
        self, chunks: list[EnrichedResult]
    ) -> tuple[list[EnrichedResult], list[DroppedChunk]]:
        """Dedup by hash, returning ``(survivors, dropped)``."""
        with tracer.start_as_current_span("refine.filter.hash_dedup") as span:
            seen: set[str] = set()
            result: list[EnrichedResult] = []
            dropped: list[DroppedChunk] = []
            for chunk in chunks:
                if chunk.content_hash not in seen:
                    seen.add(chunk.content_hash)
                    result.append(chunk)
                else:
                    dropped.append(
                        DroppedChunk(chunk_id=chunk.chunk_id, reason="hash_dedup")
                    )
            span.set_attribute("input_count", len(chunks))
            span.set_attribute("output_count", len(result))
            span.set_attribute("removed_count", len(chunks) - len(result))
            return result, dropped

    def __call__(self, chunks: list[EnrichedResult]) -> list[EnrichedResult]:
        return self.apply(chunks)[0]


class SemanticDedup:
    """Remove near-duplicate chunks by embedding cosine similarity."""

    def __init__(self, threshold: float = 0.95) -> None:
        self._threshold = threshold

    def apply(
        self, chunks: list[EnrichedResult]
    ) -> tuple[list[EnrichedResult], list[DroppedChunk]]:
        """Dedup by cosine similarity, returning ``(survivors, dropped)``."""
        with tracer.start_as_current_span("refine.filter.semantic_dedup") as span:
            span.set_attribute("input_count", len(chunks))
            span.set_attribute("threshold", self._threshold)

            # Separate chunks with/without embeddings
            indexed: list[tuple[int, EnrichedResult]] = []
            no_emb: list[EnrichedResult] = []
            for i, chunk in enumerate(chunks):
                if chunk.embedding is not None:
                    indexed.append((i, chunk))
                else:
                    no_emb.append(chunk)

            if len(indexed) < 2:
                span.set_attribute("output_count", len(chunks))
                return list(chunks), []

            # Pairwise cosine similarity
            embeddings = np.array([c.embedding for _, c in indexed])
            norms = np.linalg.norm(embeddings, axis=1, keepdims=True)
            norms = np.where(norms == 0, 1.0, norms)
            normalized = embeddings / norms
            sim_matrix = normalized @ normalized.T

            # NOTE: For N > 100 chunks, TurboQuant inner product estimation
            # could replace full cosine similarity. Currently using numpy
            # which is fast enough for typical refine batch sizes (5-20 chunks).

            # For each pair above threshold, drop the lower-scored chunk
            drop: set[int] = set()
            for i in range(len(indexed)):
                if i in drop:
                    continue
                for j in range(i + 1, len(indexed)):
                    if j in drop:
                        continue
                    if sim_matrix[i, j] >= self._threshold:
                        if indexed[i][1].score >= indexed[j][1].score:
                            drop.add(j)
                        else:
                            drop.add(i)
                            break

            kept = [c for idx, (_, c) in enumerate(indexed) if idx not in drop]
            dropped = [
                DroppedChunk(chunk_id=c.chunk_id, reason="semantic_dedup")
                for idx, (_, c) in enumerate(indexed)
                if idx in drop
            ]
            result = no_emb + kept

            span.set_attribute("output_count", len(result))
            return result, dropped

    def __call__(self, chunks: list[EnrichedResult]) -> list[EnrichedResult]:
        return self.apply(chunks)[0]
