"""Hydrates vector search hits with PG content and Mongo enrichments."""

from __future__ import annotations

import asyncio
import uuid
from typing import Any

from loguru import logger
from opentelemetry import trace

from opiko.ingest.repositories.mongo_enrichment import MongoEnrichmentRepo
from opiko.ingest.repositories.pg_chunk import PgChunkRepo
from opiko.retrieve.models import EnrichedResult

tracer = trace.get_tracer(__name__)


class ResultHydrator:
    """Fetches chunk content and enrichments to build EnrichedResult objects."""

    def __init__(
        self,
        chunk_repo: PgChunkRepo,
        enrichment_repo: MongoEnrichmentRepo,
    ) -> None:
        self._chunk_repo = chunk_repo
        self._enrichment_repo = enrichment_repo

    async def hydrate(
        self,
        hits: list[tuple[uuid.UUID, float]],
    ) -> list[EnrichedResult]:
        """Hydrate vector search hits into enriched results.

        Args:
            hits: List of (chunk_id, score) tuples from vector search.

        Returns:
            List of EnrichedResult preserving the original hit order.
        """
        if not hits:
            return []

        chunk_ids = [cid for cid, _ in hits]

        # Parallel fetch from PG and Mongo
        async with asyncio.TaskGroup() as tg:
            pg_task = tg.create_task(self._fetch_pg(chunk_ids))
            mongo_task = tg.create_task(self._fetch_mongo(chunk_ids))

        pg_rows = pg_task.result()
        mongo_enrichments = mongo_task.result()

        # Index PG rows by chunk_id
        pg_by_id = {row["id"]: row for row in pg_rows}

        # Build results preserving hit order
        results: list[EnrichedResult] = []
        for chunk_id, score in hits:
            pg_row = pg_by_id.get(chunk_id)
            if pg_row is None:
                logger.warning(
                    "Chunk {chunk_id} not found in PG, skipping",
                    chunk_id=chunk_id,
                )
                continue

            enrichment = mongo_enrichments.get(str(chunk_id), {})

            results.append(
                EnrichedResult(
                    chunk_id=chunk_id,
                    document_id=pg_row["document_id"],
                    score=score,
                    content=pg_row["content"],
                    chunk_index=pg_row["chunk_index"],
                    section_title=pg_row.get("section_title"),
                    page_number=pg_row.get("page_number"),
                    source=pg_row["source"],
                    file_type=str(pg_row["file_type"]),
                    content_hash=pg_row["content_hash"],
                    summary=enrichment.get("summary"),
                    entities=enrichment.get("entities"),
                    keywords=enrichment.get("keywords"),
                )
            )

        return results

    async def _fetch_pg(
        self, chunk_ids: list[uuid.UUID]
    ) -> list[dict[str, Any]]:
        with tracer.start_as_current_span("retrieve.hydrate.pg_fetch") as span:
            span.set_attribute("chunk_count", len(chunk_ids))
            return await self._chunk_repo.get_by_ids_with_documents(chunk_ids)

    async def _fetch_mongo(
        self, chunk_ids: list[uuid.UUID]
    ) -> dict[str, dict[str, Any]]:
        with tracer.start_as_current_span("retrieve.hydrate.mongo_fetch") as span:
            span.set_attribute("chunk_count", len(chunk_ids))
            return await self._enrichment_repo.get_by_chunk_ids(chunk_ids)
