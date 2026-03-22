"""Pre-retrieval pipeline orchestration."""

from __future__ import annotations

import time

from opiko.pre_retrieve.base import BaseQueryTransformer
from opiko.pre_retrieve.models import TransformResult


class PreRetrievePipeline:
    """Runs a query through the configured transformer and records latency."""

    def __init__(self, transformer: BaseQueryTransformer) -> None:
        self._transformer = transformer

    async def run(self, query_text: str) -> TransformResult:
        start = time.perf_counter()
        queries = await self._transformer.transform(query_text)
        elapsed = (time.perf_counter() - start) * 1000
        return TransformResult(
            original_query=query_text,
            queries=queries,
            latency_ms=round(elapsed, 2),
        )
