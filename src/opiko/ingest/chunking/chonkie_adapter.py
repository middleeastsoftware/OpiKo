"""Chonkie-based chunker adapter."""

from __future__ import annotations

import asyncio
import hashlib
import uuid
from datetime import UTC, datetime
from typing import Any

from opentelemetry import trace

from opiko.ingest.chunking.base import BaseChunker
from opiko.ingest.models import Chunk, ChunkingConfig, Document
from opiko.shared.exceptions import ChunkerError

tracer = trace.get_tracer(__name__)

_STRATEGY_MAP: dict[str, str] = {
    "recursive": "RecursiveChunker",
    "semantic": "SemanticChunker",
    "fixed": "TokenChunker",
    "sentence": "SentenceChunker",
    "code": "CodeChunker",
}


class ChonkieChunker(BaseChunker):
    """Chunker backed by the Chonkie library."""

    def __init__(self, config: ChunkingConfig) -> None:
        if config.strategy not in _STRATEGY_MAP:
            msg = (
                f"Unknown chunking strategy: {config.strategy!r}. "
                f"Supported: {list(_STRATEGY_MAP)}"
            )
            raise ChunkerError(msg)
        self._config = config
        self._chunker = self._create_chunker(config)

    @staticmethod
    def _create_chunker(config: ChunkingConfig) -> Any:
        import chonkie

        cls_name = _STRATEGY_MAP[config.strategy]
        cls = getattr(chonkie, cls_name)

        kwargs: dict[str, Any] = {
            "chunk_size": config.chunk_size,
            "tokenizer": "character",
        }

        # TokenChunker and SentenceChunker support chunk_overlap directly
        if config.strategy in ("fixed", "sentence"):
            kwargs["chunk_overlap"] = config.chunk_overlap

        # SentenceChunker needs a min_characters_per_sentence
        if config.strategy == "sentence":
            kwargs["min_characters_per_sentence"] = 12

        # SemanticChunker uses embedding model, not overlap
        if config.strategy == "semantic":
            kwargs.pop("tokenizer", None)
            kwargs["min_characters_per_sentence"] = 12

        return cls(**kwargs)

    async def chunk(self, doc: Document) -> list[Chunk]:
        try:
            with tracer.start_as_current_span("ingest.chunk") as span:
                span.set_attribute("document.id", str(doc.id))
                span.set_attribute("strategy", self._config.strategy)

                raw_chunks = await asyncio.to_thread(self._chunker.chunk, doc.content)

                now = datetime.now(UTC)
                total = len(raw_chunks)
                span.set_attribute("chunks.count", total)

                return [
                    Chunk(
                        id=uuid.uuid4(),
                        document_id=doc.id,
                        content=rc.text,
                        chunk_index=i,
                        total_chunks=total,
                        content_hash=hashlib.sha256(
                            rc.text.encode("utf-8")
                        ).hexdigest(),
                        created_at=now,
                    )
                    for i, rc in enumerate(raw_chunks)
                ]
        except ChunkerError:
            raise
        except Exception as exc:
            raise ChunkerError(f"Chunking failed: {exc}") from exc
