"""Tests for EnrichJob background worker."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock

import pytest
from tenacity import wait_none

from opiko.ingest.db.pg_models import EnrichmentStatus
from opiko.ingest.jobs.enrich_job import EnrichJob, _merge_results
from opiko.ingest.models import Chunk, EnrichmentResult
from opiko.shared.config import OpiKoSettings


def _make_chunk(idx: int = 0) -> Chunk:
    return Chunk(
        id=uuid.uuid4(),
        document_id=uuid.uuid4(),
        content=f"chunk content {idx}",
        chunk_index=idx,
        total_chunks=1,
        content_hash="c" * 64,
        created_at=datetime.now(UTC),
    )


def _make_settings() -> OpiKoSettings:
    return OpiKoSettings(
        enrichment_batch_size=10,
        pg_password="test",
    )


def _make_enricher(
    enrichment_type: str = "summary",
    results: list[EnrichmentResult] | None = None,
) -> MagicMock:
    enricher = MagicMock()
    enricher.enrichment_type = enrichment_type
    enricher.enrich = AsyncMock(return_value=results or [])
    return enricher


class TestEnrichJob:
    @pytest.mark.asyncio
    async def test_no_pending_returns_zero(self) -> None:
        enricher = _make_enricher()
        chunk_repo = AsyncMock()
        chunk_repo.get_pending_enrichment = AsyncMock(
            return_value=[],
        )
        enrichment_repo = AsyncMock()

        job = EnrichJob(
            [enricher],
            chunk_repo,
            enrichment_repo,
            _make_settings(),
        )
        result = await job.run()

        assert result == 0
        enricher.enrich.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_single_batch_success(self) -> None:
        chunks = [_make_chunk(0), _make_chunk(1)]
        results = [
            EnrichmentResult(
                chunk_id=c.id,
                document_id=c.document_id,
                summary=f"summary {i}",
            )
            for i, c in enumerate(chunks)
        ]
        enricher = _make_enricher(results=results)

        chunk_repo = AsyncMock()
        chunk_repo.get_pending_enrichment = AsyncMock(
            side_effect=[chunks, []],
        )
        chunk_repo.update_enrichment_status = AsyncMock()
        enrichment_repo = AsyncMock()

        job = EnrichJob(
            [enricher],
            chunk_repo,
            enrichment_repo,
            _make_settings(),
        )
        total = await job.run()

        assert total == 2
        enrichment_repo.bulk_upsert.assert_awaited_once()
        assert chunk_repo.update_enrichment_status.await_count == 2

    @pytest.mark.asyncio
    async def test_force_resets_status(self) -> None:
        chunk_repo = AsyncMock()
        chunk_repo.reset_all_enrichment_status = AsyncMock(
            return_value=5,
        )
        chunk_repo.get_pending_enrichment = AsyncMock(
            return_value=[],
        )
        enricher = _make_enricher()
        enrichment_repo = AsyncMock()

        job = EnrichJob(
            [enricher],
            chunk_repo,
            enrichment_repo,
            _make_settings(),
        )
        await job.run(force=True)

        chunk_repo.reset_all_enrichment_status.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_enricher_failure_skips_gracefully(self) -> None:
        chunks = [_make_chunk()]
        failing = _make_enricher(enrichment_type="summary")
        failing.enrich = AsyncMock(
            side_effect=RuntimeError("API error"),
        )

        chunk_repo = AsyncMock()
        chunk_repo.get_pending_enrichment = AsyncMock(
            side_effect=[chunks, []],
        )
        chunk_repo.update_enrichment_status = AsyncMock()
        enrichment_repo = AsyncMock()

        job = EnrichJob(
            [failing],
            chunk_repo,
            enrichment_repo,
            _make_settings(),
        )
        job._enrich_with_retry.retry.wait = wait_none()

        # The batch should still complete — enricher failure
        # is logged and skipped at _run_all_enrichers level,
        # but since ALL enrichers failed, merged is empty,
        # and bulk_upsert gets an empty list (which is fine).
        total = await job.run()
        assert total == 1  # 1 chunk processed (even if enrichers failed)

    @pytest.mark.asyncio
    async def test_multiple_enrichers_merge(self) -> None:
        chunks = [_make_chunk()]
        cid = chunks[0].id
        did = chunks[0].document_id

        summary_result = EnrichmentResult(
            chunk_id=cid,
            document_id=did,
            summary="a summary",
            enrichment_versions={
                "summary": {"provider": "openai"},
            },
        )
        keyword_result = EnrichmentResult(
            chunk_id=cid,
            document_id=did,
            keywords=["kw1", "kw2"],
            enrichment_versions={
                "keywords": {"provider": "keybert"},
            },
        )

        enricher1 = _make_enricher(
            enrichment_type="summary",
            results=[summary_result],
        )
        enricher2 = _make_enricher(
            enrichment_type="keywords",
            results=[keyword_result],
        )

        chunk_repo = AsyncMock()
        chunk_repo.get_pending_enrichment = AsyncMock(
            side_effect=[chunks, []],
        )
        chunk_repo.update_enrichment_status = AsyncMock()
        enrichment_repo = AsyncMock()

        job = EnrichJob(
            [enricher1, enricher2],
            chunk_repo,
            enrichment_repo,
            _make_settings(),
        )
        await job.run()

        call_args = enrichment_repo.bulk_upsert.call_args
        docs = call_args.args[0]
        assert len(docs) == 1
        assert docs[0]["summary"] == "a summary"
        assert docs[0]["keywords"] == ["kw1", "kw2"]

    @pytest.mark.asyncio
    async def test_batch_failure_marks_failed(self) -> None:
        chunks = [_make_chunk()]
        enricher = _make_enricher()
        # Make bulk_upsert fail after enrichment succeeds
        chunk_repo = AsyncMock()
        chunk_repo.get_pending_enrichment = AsyncMock(
            return_value=chunks,
        )
        chunk_repo.update_enrichment_status = AsyncMock()

        enrichment_repo = AsyncMock()
        enrichment_repo.bulk_upsert = AsyncMock(
            side_effect=RuntimeError("Mongo error"),
        )

        job = EnrichJob(
            [enricher],
            chunk_repo,
            enrichment_repo,
            _make_settings(),
        )

        with pytest.raises(RuntimeError, match="Mongo error"):
            await job.run()

        calls = chunk_repo.update_enrichment_status.call_args_list
        assert calls[0].args[1] == EnrichmentStatus.processing
        assert calls[1].args[1] == EnrichmentStatus.failed


class TestMergeResults:
    def test_merge_summary_and_keywords(self) -> None:
        cid = uuid.uuid4()
        did = uuid.uuid4()
        a = EnrichmentResult(
            chunk_id=cid,
            document_id=did,
            summary="s",
        )
        b = EnrichmentResult(
            chunk_id=cid,
            document_id=did,
            keywords=["k"],
        )
        merged = _merge_results(a, b)
        assert merged.summary == "s"
        assert merged.keywords == ["k"]

    def test_later_result_wins_on_overlap(self) -> None:
        cid = uuid.uuid4()
        did = uuid.uuid4()
        a = EnrichmentResult(
            chunk_id=cid,
            document_id=did,
            summary="old",
        )
        b = EnrichmentResult(
            chunk_id=cid,
            document_id=did,
            summary="new",
        )
        merged = _merge_results(a, b)
        assert merged.summary == "new"
