"""SearchEngine — main orchestrator for the retrieve module."""

from __future__ import annotations

import time
import uuid

from loguru import logger
from opentelemetry import trace

from opiko.ingest.embeddings.base import BaseEmbedder
from opiko.ingest.repositories.vector_store import BaseVectorStore
from opiko.retrieve.filters import FilterBuilder
from opiko.retrieve.hydrator import ResultHydrator
from opiko.retrieve.logger import SearchLogger
from opiko.retrieve.models import SearchQuery, SearchResponse
from opiko.shared.config import OpiKoSettings, qdrant_collection_name
from opiko.shared.exceptions import RetrieveError
from opiko.shared.settings_resolver import SettingsResolver

tracer = trace.get_tracer(__name__)


class SearchEngine:
    """Orchestrates query embedding, vector search, and result hydration."""

    def __init__(
        self,
        embedder: BaseEmbedder,
        vector_store: BaseVectorStore,
        filter_builder: FilterBuilder,
        hydrator: ResultHydrator,
        search_logger: SearchLogger,
        settings: OpiKoSettings | SettingsResolver,
    ) -> None:
        self._embedder = embedder
        self._vector_store = vector_store
        self._filter_builder = filter_builder
        self._hydrator = hydrator
        self._search_logger = search_logger
        self._settings = settings

    async def search(self, query: SearchQuery) -> SearchResponse:
        """Execute a full search pipeline.

        1. Embed query text
        2. Build filters (pre-query PG/Mongo)
        3. Vector search in Qdrant
        4. Hydrate results from PG + Mongo
        5. Log search result
        """
        start = time.perf_counter()

        top_k = query.top_k or self._settings.retrieve_top_k
        score_threshold = (
            query.score_threshold
            if query.score_threshold is not None
            else self._settings.retrieve_score_threshold
        )

        # Physical Qdrant collection (always model-derived)
        qdrant_col = qdrant_collection_name(self._embedder.model_name)

        # Logical collection filter (None = all)
        user_collection = query.collection or self._settings.retrieve_collection

        try:
            # 1. Embed query
            with tracer.start_as_current_span("retrieve.embed_query") as span:
                span.set_attribute("query.length", len(query.text))
                try:
                    vectors = await self._embedder.embed([query.text])
                except Exception as exc:
                    raise RetrieveError(f"Query embedding failed: {exc}") from exc
                query_vector = vectors[0]

            # 2. Build filters
            try:
                qdrant_filters = await self._filter_builder.build(query.filters)
            except Exception as exc:
                raise RetrieveError(f"Filter resolution failed: {exc}") from exc

            # Add logical collection filter to Qdrant filters
            if user_collection:
                if qdrant_filters is None:
                    qdrant_filters = {}
                qdrant_filters["collection"] = user_collection

            # Short-circuit if filters match nothing
            if (
                qdrant_filters is not None
                and "document_ids" in qdrant_filters
                and not qdrant_filters["document_ids"]
            ):
                elapsed = (time.perf_counter() - start) * 1000
                response = SearchResponse(
                    query_id=query.id,
                    query_text=query.text,
                    results=[],
                    total_results=0,
                    latency_ms=elapsed,
                    collection=user_collection or "all",
                    top_k=top_k,
                    score_threshold=score_threshold,
                )
                await self._search_logger.log(query, response)
                return response

            # 3. Vector search (always uses physical Qdrant collection)
            with tracer.start_as_current_span("retrieve.vector_search") as span:
                span.set_attribute("top_k", top_k)
                span.set_attribute("collection", qdrant_col)
                raw_hits = await self._vector_store.search(
                    vector=query_vector,
                    collection_name=qdrant_col,
                    top_k=top_k,
                    filters=qdrant_filters if qdrant_filters else None,
                    score_threshold=score_threshold,
                )

            # 4. Parse hits and hydrate
            hits: list[tuple[uuid.UUID, float]] = []
            for hit in raw_hits:
                chunk_id = hit.get("chunk_id")
                if chunk_id is None:
                    continue
                hits.append((uuid.UUID(chunk_id), hit["score"]))

            try:
                enriched = await self._hydrator.hydrate(hits)
            except Exception as exc:
                raise RetrieveError(f"Result hydration failed: {exc}") from exc

            elapsed = (time.perf_counter() - start) * 1000
            response = SearchResponse(
                query_id=query.id,
                query_text=query.text,
                results=enriched,
                total_results=len(enriched),
                latency_ms=elapsed,
                collection=user_collection or "all",
                top_k=top_k,
                score_threshold=score_threshold,
            )

            logger.info(
                "Search completed: {count} results in {ms:.1f}ms",
                count=len(enriched),
                ms=elapsed,
            )

        except RetrieveError:
            raise
        except Exception as exc:
            raise RetrieveError(f"Search failed: {exc}") from exc

        # Log search — never let logging failures propagate
        try:
            await self._search_logger.log(query, response)
        except Exception:
            logger.opt(exception=True).warning(
                "Failed to log search for query {query_id}",
                query_id=query.id,
            )

        return response
