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

                if self._config.parent_child_enabled:
                    chunks = await self._chunk_parent_child(doc, span)
                    if self._config.contextual_enabled:
                        chunks = self._inject_context(chunks, doc)
                    return chunks

                raw_chunks = await asyncio.to_thread(self._chunker.chunk, doc.content)

                now = datetime.now(UTC)
                total = len(raw_chunks)
                span.set_attribute("chunks.count", total)

                chunks = [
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

                if self._config.contextual_enabled:
                    chunks = self._inject_context(chunks, doc)

                return chunks
        except ChunkerError:
            raise
        except Exception as exc:
            raise ChunkerError(f"Chunking failed: {exc}") from exc

    def _inject_context(
        self, chunks: list[Chunk], document: Document
    ) -> list[Chunk]:
        """Prepend document context to each chunk's content."""
        from pathlib import Path

        doc_name = Path(document.source).stem if document.source else "Unknown"
        prefix = f"Document: {doc_name}\n\n"
        return [
            chunk.model_copy(
                update={
                    "content": prefix + chunk.content,
                    "content_hash": hashlib.sha256(
                        (prefix + chunk.content).encode("utf-8")
                    ).hexdigest(),
                }
            )
            for chunk in chunks
        ]

    async def _chunk_parent_child(
        self, doc: Document, span: Any
    ) -> list[Chunk]:
        """Two-pass chunking: large parents, then small children per parent."""
        now = datetime.now(UTC)

        # Pass 1: chunk with parent_size
        parent_chunker = self._create_chunker(
            self._config.model_copy(
                update={"chunk_size": self._config.parent_size}
            )
        )
        raw_parents = await asyncio.to_thread(parent_chunker.chunk, doc.content)

        # Pass 2: for each parent, chunk with child_size
        child_chunker = self._create_chunker(
            self._config.model_copy(
                update={"chunk_size": self._config.child_size}
            )
        )

        all_chunks: list[Chunk] = []
        global_index = 0

        for raw_parent in raw_parents:
            parent_id = uuid.uuid4()
            parent_chunk = Chunk(
                id=parent_id,
                document_id=doc.id,
                content=raw_parent.text,
                chunk_index=global_index,
                total_chunks=0,  # Will be updated after all chunks are created
                content_hash=hashlib.sha256(
                    raw_parent.text.encode("utf-8")
                ).hexdigest(),
                created_at=now,
            )
            all_chunks.append(parent_chunk)
            global_index += 1

            # Sub-chunk the parent's content
            raw_children = await asyncio.to_thread(
                child_chunker.chunk, raw_parent.text
            )
            for raw_child in raw_children:
                child_chunk = Chunk(
                    id=uuid.uuid4(),
                    document_id=doc.id,
                    content=raw_child.text,
                    chunk_index=global_index,
                    total_chunks=0,
                    content_hash=hashlib.sha256(
                        raw_child.text.encode("utf-8")
                    ).hexdigest(),
                    parent_id=parent_id,
                    created_at=now,
                )
                all_chunks.append(child_chunk)
                global_index += 1

        # Update total_chunks on all chunks
        total = len(all_chunks)
        all_chunks = [
            c.model_copy(update={"total_chunks": total}) for c in all_chunks
        ]

        span.set_attribute("chunks.count", total)
        span.set_attribute("chunks.parents", len(raw_parents))
        span.set_attribute(
            "chunks.children", total - len(raw_parents)
        )

        return all_chunks
