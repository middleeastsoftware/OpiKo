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
from opiko.shared.config import OpiKoSettings
from opiko.shared.settings_resolver import SettingsResolver

tracer = trace.get_tracer(__name__)


class ResultHydrator:
    """Fetches chunk content and enrichments to build EnrichedResult objects."""

    def __init__(
        self,
        chunk_repo: PgChunkRepo,
        enrichment_repo: MongoEnrichmentRepo,
        settings: OpiKoSettings | SettingsResolver | None = None,
    ) -> None:
        self._chunk_repo = chunk_repo
        self._enrichment_repo = enrichment_repo
        self._settings = settings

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

        # Parent expansion: attach parent chunk content when enabled
        parent_expansion = (
            self._settings is not None
            and self._settings.retrieve_parent_expansion
        )
        if parent_expansion and results:
            results = await self._expand_parents(results, pg_by_id)

        return results

    async def _expand_parents(
        self,
        results: list[EnrichedResult],
        pg_by_id: dict[uuid.UUID, dict[str, Any]],
    ) -> list[EnrichedResult]:
        """Fetch parent content and attach to results that have a parent_id."""
        parent_ids: set[uuid.UUID] = set()
        for result in results:
            pg_row = pg_by_id.get(result.chunk_id)
            if pg_row is not None:
                pid = pg_row.get("parent_id")
                if pid is not None:
                    parent_ids.add(pid)

        if not parent_ids:
            return results

        with tracer.start_as_current_span("retrieve.hydrate.parent_expand") as span:
            span.set_attribute("parent_count", len(parent_ids))
            parent_content = await self._chunk_repo.get_parents(
                list(parent_ids)
            )

        expanded: list[EnrichedResult] = []
        for result in results:
            pg_row = pg_by_id.get(result.chunk_id)
            pid = pg_row.get("parent_id") if pg_row else None
            if pid is not None and pid in parent_content:
                expanded.append(
                    result.model_copy(
                        update={"parent_content": parent_content[pid]}
                    )
                )
            else:
                expanded.append(result)

        return expanded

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
