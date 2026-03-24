"""Persists search results to PostgreSQL."""

from __future__ import annotations

import uuid

from loguru import logger

from opiko.retrieve.db.pg_models import SearchLogModel
from opiko.retrieve.models import SearchQuery, SearchResponse
from opiko.retrieve.repository import PgSearchLogRepo


class SearchLogger:
    """Logs search queries and results to the database."""

    def __init__(self, log_repo: PgSearchLogRepo) -> None:
        self._log_repo = log_repo

    async def log(
        self,
        query: SearchQuery,
        response: SearchResponse,
        *,
        session_id: uuid.UUID | None = None,
    ) -> None:
        """Persist a search log entry. Never propagates errors."""
        try:
            entry = SearchLogModel(
                query_id=query.id,
                query_text=query.text,
                strategy="dense",
                collection=response.collection,
                top_k=response.top_k,
                score_threshold=response.score_threshold,
                results_count=response.total_results,
                result_chunk_ids=[r.chunk_id for r in response.results],
                result_scores=[r.score for r in response.results],
                latency_ms=response.latency_ms,
                filters_applied=(
                    query.filters.model_dump(exclude_none=True)
                    if query.filters
                    else None
                ),
                session_id=session_id,
            )
            await self._log_repo.create(entry)
        except Exception:
            logger.warning(
                "Failed to log search result for query {query_id}",
                query_id=query.id,
            )
