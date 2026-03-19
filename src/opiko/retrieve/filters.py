"""Resolves SearchFilters into a document_id filter for Qdrant."""

from __future__ import annotations

import asyncio
import uuid
from typing import Any

from opiko.ingest.repositories.mongo_metadata import MongoMetadataRepo
from opiko.ingest.repositories.pg_document import PgDocumentRepo
from opiko.retrieve.models import SearchFilters


class FilterBuilder:
    """Translates SearchFilters into a Qdrant-compatible filter dict."""

    def __init__(
        self,
        doc_repo: PgDocumentRepo,
        metadata_repo: MongoMetadataRepo,
    ) -> None:
        self._doc_repo = doc_repo
        self._metadata_repo = metadata_repo

    async def build(self, filters: SearchFilters | None) -> dict[str, Any] | None:
        """Resolve filters to a document_id set.

        Returns:
            None if no filters applied.
            {"document_ids": [...]} with matching IDs (may be empty).
        """
        if filters is None:
            return None

        has_pg_filters = any(
            [
                filters.source,
                filters.file_type,
                filters.date_from,
                filters.date_to,
            ]
        )
        has_mongo_filters = bool(filters.custom_tags or filters.metadata)

        if not has_pg_filters and not has_mongo_filters:
            return None

        id_sets: list[set[uuid.UUID]] = []

        # Run PG and Mongo queries in parallel
        tasks: list[Any] = []
        if has_pg_filters:
            tasks.append(self._resolve_pg(filters))
        if has_mongo_filters:
            tasks.append(self._resolve_mongo(filters))

        results = await asyncio.gather(*tasks)
        for result in results:
            id_sets.append(result)

        # Intersect all sets
        if not id_sets:
            return None

        final = id_sets[0]
        for s in id_sets[1:]:
            final = final & s

        return {"document_ids": [str(did) for did in final]}

    async def _resolve_pg(self, filters: SearchFilters) -> set[uuid.UUID]:
        """Query PG for document IDs matching source/file_type/date filters."""
        ids = await self._doc_repo.get_ids_by_filters(
            source=filters.source,
            file_type=filters.file_type,
            date_from=filters.date_from,
            date_to=filters.date_to,
        )
        return set(ids)

    async def _resolve_mongo(self, filters: SearchFilters) -> set[uuid.UUID]:
        """Query Mongo for document IDs matching tag/metadata filters."""
        doc_ids: set[uuid.UUID] | None = None

        if filters.custom_tags:
            results = await self._metadata_repo.search_by_tags(
                filters.custom_tags,
            )
            tag_ids = {
                uuid.UUID(r["document_id"]) for r in results if "document_id" in r
            }
            doc_ids = tag_ids if doc_ids is None else doc_ids & tag_ids

        if filters.metadata:
            results = await self._metadata_repo.search_by_metadata(
                filters.metadata,
            )
            meta_ids = {
                uuid.UUID(r["document_id"]) for r in results if "document_id" in r
            }
            doc_ids = meta_ids if doc_ids is None else doc_ids & meta_ids

        return doc_ids or set()
