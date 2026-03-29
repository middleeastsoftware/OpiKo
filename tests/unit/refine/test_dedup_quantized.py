"""Test SemanticDedup with TurboQuant acceleration."""
import uuid

import numpy as np
import pytest

from opiko.refine.filters.dedup import SemanticDedup
from opiko.retrieve.models import EnrichedResult


def _make_result(embedding: list[float], score: float = 0.9) -> EnrichedResult:
    return EnrichedResult(
        chunk_id=uuid.uuid4(),
        document_id=uuid.uuid4(),
        score=score,
        content="test",
        chunk_index=0,
        section_title=None,
        page_number=None,
        source="test.txt",
        file_type="txt",
        content_hash=str(uuid.uuid4()),
        embedding=embedding,
    )


class TestSemanticDedupQuantized:
    def test_removes_near_duplicates_with_quantization(self):
        rng = np.random.default_rng(42)
        base = rng.standard_normal(64)
        base /= np.linalg.norm(base)
        dup = base + rng.standard_normal(64) * 0.01
        dup /= np.linalg.norm(dup)
        other = rng.standard_normal(64)
        other /= np.linalg.norm(other)

        chunks = [
            _make_result(base.tolist(), score=0.9),
            _make_result(dup.tolist(), score=0.8),
            _make_result(other.tolist(), score=0.7),
        ]
        dedup = SemanticDedup(threshold=0.95)
        result = dedup(chunks)
        assert len(result) <= 2
