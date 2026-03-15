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
        )
    return ChonkieChunker(config)
