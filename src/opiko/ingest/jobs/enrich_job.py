"""Background job for enriching pending chunks."""

from __future__ import annotations

import logging
from typing import Any

from loguru import logger
from opentelemetry import trace
from tenacity import (
    before_sleep_log,
    retry,
    stop_after_attempt,
    wait_exponential_jitter,
)

from opiko.ingest.db.pg_models import EnrichmentStatus
from opiko.ingest.enrichment.base import BaseEnricher
from opiko.ingest.models import Chunk, EnrichmentResult
from opiko.ingest.repositories.mongo_enrichment import MongoEnrichmentRepo
from opiko.ingest.repositories.pg_chunk import PgChunkRepo
from opiko.shared.config import OpiKoSettings
from opiko.shared.settings_resolver import SettingsResolver

tracer = trace.get_tracer(__name__)

_retry_logger = logging.getLogger("opiko.ingest.jobs.enrich_job")


class EnrichJob:
    """Polls pending chunks, enriches, and writes results to MongoDB."""

    def __init__(
        self,
        enrichers: list[BaseEnricher],
        chunk_repo: PgChunkRepo,
        enrichment_repo: MongoEnrichmentRepo,
        settings: OpiKoSettings | SettingsResolver,
    ) -> None:
        self._enrichers = enrichers
        self._chunk_repo = chunk_repo
        self._enrichment_repo = enrichment_repo
        self._settings = settings

    async def run(self, *, force: bool = False) -> int:
        """Enrich all pending chunks. Returns total enriched."""
        if force:
            count = await self._chunk_repo.reset_all_enrichment_status()
            logger.info(
                "Force mode: reset {count} chunks to pending enrichment",
                count=count,
            )

        total = 0
        batch_size = self._settings.enrichment_batch_size

        while True:
            chunks = await self._chunk_repo.get_pending_enrichment(
                limit=batch_size,
            )
            if not chunks:
                break

            enriched = await self._process_batch(chunks)
            total += enriched

        logger.info(
            "Enrich job complete: {total} chunks enriched",
            total=total,
        )
        return total

    async def _process_batch(self, chunks: list[Chunk]) -> int:
        """Enrich and upsert a batch of chunks."""
        ids = [c.id for c in chunks]

        with tracer.start_as_current_span(
            "ingest.enrich.batch",
        ) as span:
            span.set_attribute("batch.size", len(chunks))

            await self._chunk_repo.update_enrichment_status(
                ids,
                EnrichmentStatus.processing,
            )

            try:
                merged = await self._run_all_enrichers(chunks)

                mongo_docs = [
                    {
                        "chunk_id": str(r.chunk_id),
                        "document_id": str(r.document_id),
                        **({"summary": r.summary} if r.summary else {}),
                        **({"entities": r.entities} if r.entities else {}),
                        **({"keywords": r.keywords} if r.keywords else {}),
                        "enrichment_versions": r.enrichment_versions,
                    }
                    for r in merged.values()
                ]

                await self._enrichment_repo.bulk_upsert(mongo_docs)

                await self._chunk_repo.update_enrichment_status(
                    ids,
                    EnrichmentStatus.completed,
                )
                return len(chunks)

            except Exception:
                await self._chunk_repo.update_enrichment_status(
                    ids,
                    EnrichmentStatus.failed,
                )
                raise

    async def _run_all_enrichers(
        self,
        chunks: list[Chunk],
    ) -> dict[Any, EnrichmentResult]:
        """Run each enricher independently, merge results per chunk."""
        merged: dict[Any, EnrichmentResult] = {}

        for enricher in self._enrichers:
            try:
                results = await self._enrich_with_retry(
                    enricher,
                    chunks,
                )
                for result in results:
                    existing = merged.get(result.chunk_id)
                    if existing is None:
                        merged[result.chunk_id] = result
                    else:
                        merged[result.chunk_id] = _merge_results(
                            existing,
                            result,
                        )
            except Exception:
                logger.warning(
                    "Enricher {type} failed, skipping",
                    type=enricher.enrichment_type,
                    exc_info=True,
                )

        return merged

    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential_jitter(initial=1, max=10),
        before_sleep=before_sleep_log(
            _retry_logger,
            logging.WARNING,
        ),
        reraise=True,
    )
    async def _enrich_with_retry(
        self,
        enricher: BaseEnricher,
        chunks: list[Chunk],
    ) -> list[EnrichmentResult]:
        """Enrich chunks with retry on transient failures."""
        return await enricher.enrich(chunks)


def _merge_results(
    a: EnrichmentResult,
    b: EnrichmentResult,
) -> EnrichmentResult:
    """Merge two EnrichmentResult for the same chunk."""
    return EnrichmentResult(
        chunk_id=a.chunk_id,
        document_id=a.document_id,
        summary=b.summary or a.summary,
        entities=b.entities or a.entities,
        keywords=b.keywords or a.keywords,
        enrichment_versions={
            **a.enrichment_versions,
            **b.enrichment_versions,
        },
    )
