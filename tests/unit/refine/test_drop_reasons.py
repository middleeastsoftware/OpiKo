"""Tests for refine drop-reason tracking (RefineResult.dropped).

These verify that the refine pipeline records *which* chunks each step
removed and *why*, additively — without changing ranked_chunks behaviour.
"""

from __future__ import annotations

import uuid

from opiko.refine.models import RefineConfig
from opiko.refine.pipeline import RefinePipeline
from opiko.shared.config import OpiKoSettings
from tests.unit.refine.conftest import make_enriched_result


def _make_settings(**overrides: object) -> OpiKoSettings:
    defaults = {
        "refine_filter_enabled": False,
        "refine_rerank_enabled": False,
        "refine_compress_enabled": False,
        "refine_merge_enabled": False,
        "refine_entity_boost_enabled": False,
    }
    defaults.update(overrides)
    return OpiKoSettings(**defaults)


class TestDropReasons:
    async def test_multiple_drop_reasons_in_one_run(self) -> None:
        """One refine call should surface min_length, a dedup, and top_n drops.

        Input set:
          - 1 too-short chunk          -> dropped reason "min_length"
          - 2 exact-hash duplicates    -> 1 dropped reason "hash_dedup"
          - 2 semantic near-dupes      -> 1 dropped reason "semantic_dedup"
          - several survivors so the   -> at least 1 dropped reason "top_n"
            final top_n cut removes some
        """
        short = make_enriched_result(
            content="x",  # 1 char -> below min_chunk_length=20
            content_hash="hash_short",
        )

        # Two identical content hashes -> hash dedup drops the second.
        dup_a = make_enriched_result(
            content="this is a long enough chunk A",
            content_hash="hash_dup",
            score=0.9,
        )
        dup_b = make_enriched_result(
            content="this is a long enough chunk A second copy",
            content_hash="hash_dup",
            score=0.8,
        )

        # Two near-identical embeddings -> semantic dedup drops the lower scored.
        sem_hi = make_enriched_result(
            content="semantically similar chunk high score",
            content_hash="hash_sem_hi",
            embedding=[1.0, 0.0, 0.0, 0.0],
            score=0.95,
        )
        sem_lo = make_enriched_result(
            content="semantically similar chunk low score",
            content_hash="hash_sem_lo",
            embedding=[1.0, 0.0001, 0.0, 0.0],
            score=0.85,
        )

        # Extra distinct survivors so top_n=3 has to cut. Embeddings are
        # mutually orthogonal so semantic dedup leaves them all in place.
        extra_embeddings = [
            [0.0, 1.0, 0.0, 0.0],
            [0.0, 0.0, 1.0, 0.0],
            [0.0, 0.0, 0.0, 1.0],
        ]
        extra = [
            make_enriched_result(
                content=f"distinct survivor chunk number {i}",
                content_hash=f"hash_extra_{i}",
                embedding=extra_embeddings[i],
                score=0.7 - i * 0.05,
            )
            for i in range(3)
        ]

        chunks = [short, dup_a, dup_b, sem_hi, sem_lo, *extra]

        cfg = RefineConfig(
            filter_enabled=True,
            dedup_hash=True,
            dedup_semantic=True,
            dedup_threshold=0.95,
            min_chunk_length=20,
            rerank_enabled=False,
            rerank_stages=None,
            top_n=3,
            compress_enabled=False,
        )

        settings = _make_settings()
        pipeline = RefinePipeline(settings=settings)
        result = await pipeline.refine("test query", chunks, config=cfg)

        # ranked_chunks behaviour is unchanged: top_n cut applies.
        assert result.output_count == 3
        assert len(result.ranked_chunks) == 3

        # dropped exists and carries reasons.
        reasons = {d.reason for d in result.dropped}
        assert "min_length" in reasons
        assert "hash_dedup" in reasons
        assert "semantic_dedup" in reasons
        assert "top_n" in reasons

        # The short chunk was dropped for min_length specifically.
        min_len_ids = {
            d.chunk_id for d in result.dropped if d.reason == "min_length"
        }
        assert short.chunk_id in min_len_ids

        # The dropped chunk_ids are exactly those not in ranked_chunks.
        ranked_ids = {rc.chunk_id for rc in result.ranked_chunks}
        dropped_ids = {d.chunk_id for d in result.dropped}
        input_ids = {c.chunk_id for c in chunks}

        assert dropped_ids == input_ids - ranked_ids
        # Each dropped id appears exactly once (no double-reporting).
        assert len(result.dropped) == len(dropped_ids)

    async def test_no_drops_when_everything_survives(self) -> None:
        """When nothing is filtered or cut, dropped is empty."""
        chunks = [
            make_enriched_result(
                content=f"a sufficiently long distinct chunk {i}",
                content_hash=f"hash_{i}",
                score=0.9 - i * 0.1,
            )
            for i in range(2)
        ]

        cfg = RefineConfig(
            filter_enabled=True,
            dedup_hash=True,
            dedup_semantic=True,
            min_chunk_length=5,
            rerank_enabled=False,
            rerank_stages=None,
            top_n=10,
            compress_enabled=False,
        )

        settings = _make_settings()
        pipeline = RefinePipeline(settings=settings)
        result = await pipeline.refine("q", chunks, config=cfg)

        assert result.output_count == 2
        assert result.dropped == []

    async def test_dropped_chunk_ids_are_uuids(self) -> None:
        """Dropped records carry uuid.UUID chunk_ids and str reasons."""
        chunks = [
            make_enriched_result(content="x", content_hash="h_short"),
            make_enriched_result(
                content="this is long enough to survive", content_hash="h_ok"
            ),
        ]
        cfg = RefineConfig(
            filter_enabled=True,
            min_chunk_length=20,
            rerank_enabled=False,
            rerank_stages=None,
            top_n=10,
            compress_enabled=False,
        )
        pipeline = RefinePipeline(settings=_make_settings())
        result = await pipeline.refine("q", chunks, config=cfg)

        assert len(result.dropped) == 1
        d = result.dropped[0]
        assert isinstance(d.chunk_id, uuid.UUID)
        assert isinstance(d.reason, str)
        assert d.reason == "min_length"
