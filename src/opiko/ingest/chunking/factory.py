"""Factory for creating chunker instances."""

from __future__ import annotations

from opiko.ingest.chunking.base import BaseChunker
from opiko.ingest.chunking.chonkie_adapter import ChonkieChunker
from opiko.ingest.models import ChunkingConfig
from opiko.shared.config import OpiKoSettings


def get_chunker(
    config: ChunkingConfig | None = None,
    settings: OpiKoSettings | None = None,
) -> BaseChunker:
    """Create a chunker from config or settings defaults."""
    if config is None:
        s = settings or OpiKoSettings()
        config = ChunkingConfig(
            strategy=s.chunking_strategy,
            chunk_size=s.chunk_size,
            chunk_overlap=s.chunk_overlap,
            parent_child_enabled=s.chunking_parent_child_enabled,
            parent_size=s.chunking_parent_size,
            child_size=s.chunking_child_size,
            contextual_enabled=s.chunking_contextual_enabled,
            context_mode=s.chunking_context_mode,
        )
    return ChonkieChunker(config)
