"""Async Neo4j client for Knowledge Graph queries."""

from __future__ import annotations

import asyncio
import time

from loguru import logger
from neo4j import AsyncDriver

from opiko.graph.models import GraphRelation

# ---------------------------------------------------------------------------
# Cypher templates (from 00_kg_reference.md — do not modify)
# ---------------------------------------------------------------------------

_FULLTEXT_SEARCH = """
CALL db.index.fulltext.queryNodes('entity_name_fulltext', $search_term)
YIELD node, score
WHERE NOT node:EpisodicNode
AND node.trust_score >= $trust_score_min
RETURN node.id AS id,
       COALESCE(node.entity_type, labels(node)[0]) AS label,
       node.name AS name,
       node.description AS description,
       node.trust_score AS trust_score,
       node.source_doc AS source_doc
LIMIT $limit
"""

_FULLTEXT_SEARCH_TYPED = """
CALL db.index.fulltext.queryNodes('entity_name_fulltext', $search_term)
YIELD node, score
WHERE NOT node:EpisodicNode
AND node.trust_score >= $trust_score_min
AND labels(node)[0] = $node_type
RETURN node.id AS id,
       COALESCE(node.entity_type, labels(node)[0]) AS label,
       node.name AS name,
       node.description AS description,
       node.trust_score AS trust_score,
       node.source_doc AS source_doc
LIMIT $limit
"""

_FALLBACK_SEARCH = """
MATCH (n)
WHERE NOT n:EpisodicNode
AND toLower(n.name) CONTAINS toLower($name)
AND n.trust_score >= $trust_score_min
RETURN n.id AS id,
       COALESCE(n.entity_type, labels(n)[0]) AS label,
       n.name AS name,
       n.description AS description,
       n.trust_score AS trust_score,
       n.source_doc AS source_doc
LIMIT $limit
"""

_FALLBACK_SEARCH_TYPED = """
MATCH (n)
WHERE NOT n:EpisodicNode
AND toLower(n.name) CONTAINS toLower($name)
AND n.trust_score >= $trust_score_min
AND labels(n)[0] = $node_type
RETURN n.id AS id,
       COALESCE(n.entity_type, labels(n)[0]) AS label,
       n.name AS name,
       n.description AS description,
       n.trust_score AS trust_score,
       n.source_doc AS source_doc
LIMIT $limit
"""

_ENTITY_RELATIONS = """
MATCH (a {id: $id})-[r]-(b)
WHERE type(r) <> 'MENTIONS'
AND r.expired_at IS NULL
AND r.trust_score >= $trust_score_min
RETURN a.name AS from_name,
       type(r) AS relation_type,
       b.name AS to_name,
       r.trust_score AS trust_score,
       r.evidence_text AS evidence_text,
       r.description AS description
LIMIT $limit
"""

_HEALTH_CHECK = "RETURN 1 AS ok"


# ---------------------------------------------------------------------------
# GraphClient
# ---------------------------------------------------------------------------


class GraphClient:
    """Async Neo4j reader for Knowledge Graph entity and relation lookups."""

    def __init__(self, driver: AsyncDriver, trust_score_min: float = 0.6) -> None:
        self._driver = driver
        self._trust_score_min = trust_score_min

    # ------------------------------------------------------------------
    # search_entities
    # ------------------------------------------------------------------

    async def search_entities(
        self,
        entity_name: str,
        node_type: str | None = None,
        limit: int = 5,
    ) -> list[dict]:
        """Find Neo4j entities by name.

        Tries the fulltext index first; falls back to a CONTAINS scan on
        any exception or empty result.
        """
        # Escape quotes for the fulltext query string
        safe_name = entity_name.replace('"', '\\"').replace("'", "\\'")
        search_term = f"{safe_name}*"

        params: dict = {
            "search_term": search_term,
            "limit": limit,
            "trust_score_min": self._trust_score_min,
        }
        if node_type is not None:
            params["node_type"] = node_type

        # --- fulltext index attempt ---
        try:
            query = _FULLTEXT_SEARCH_TYPED if node_type else _FULLTEXT_SEARCH
            async with self._driver.session() as session:
                result = await session.run(query, params)
                records = [dict(record) async for record in result]

            if records:
                return records
        except Exception:
            logger.debug(
                "Fulltext index query failed for '{}', falling back to CONTAINS",
                entity_name,
            )

        # --- fallback: CONTAINS scan ---
        fallback_params: dict = {
            "name": entity_name,
            "limit": limit,
            "trust_score_min": self._trust_score_min,
        }
        if node_type is not None:
            fallback_params["node_type"] = node_type

        query = _FALLBACK_SEARCH_TYPED if node_type else _FALLBACK_SEARCH
        async with self._driver.session() as session:
            result = await session.run(query, fallback_params)
            return [dict(record) async for record in result]

    # ------------------------------------------------------------------
    # get_entity_relations
    # ------------------------------------------------------------------

    async def get_entity_relations(
        self,
        entity_id: str,
        hops: int = 2,
    ) -> list[GraphRelation]:
        """Retrieve relations for a known entity ID.

        *hops* controls the result limit (20 per hop, capped at 3).
        """
        hops = min(hops, 3)
        limit = 20 * hops

        async with self._driver.session() as session:
            result = await session.run(
                _ENTITY_RELATIONS, {"id": entity_id, "limit": limit, "trust_score_min": self._trust_score_min}
            )
            relations: list[GraphRelation] = []
            async for record in result:
                from_name = record.get("from_name")
                to_name = record.get("to_name")
                if not from_name or not to_name:
                    continue
                relations.append(
                    GraphRelation(
                        from_entity=from_name,
                        relation_type=record["relation_type"],
                        to_entity=to_name,
                        trust_score=record.get("trust_score"),
                        evidence_text=record.get("evidence_text"),
                        description=record.get("description"),
                    )
                )
            return relations

    # ------------------------------------------------------------------
    # get_context_for_entities
    # ------------------------------------------------------------------

    async def get_context_for_entities(
        self,
        entities: list[tuple[str, str]],
        hops: int = 2,
    ) -> tuple[list[dict], list[GraphRelation]]:
        """Search entities and collect their relations in one pass.

        Parameters
        ----------
        entities:
            List of ``(entity_name, node_type)`` pairs from GLiNER.
        hops:
            Traversal depth passed to :meth:`get_entity_relations`.

        Returns
        -------
        tuple:
            ``(found_entities, all_relations)``
        """
        t0 = time.perf_counter()

        # Phase 1: search all entities concurrently
        search_tasks = [
            self.search_entities(name, node_type=ntype)
            for name, ntype in entities
        ]
        search_results = await asyncio.gather(*search_tasks, return_exceptions=True)

        # Deduplicate by entity ID
        found_entities: list[dict] = []
        seen_ids: set[str] = set()
        for result in search_results:
            if isinstance(result, BaseException):
                logger.warning("Entity search failed: {}", result)
                continue
            for entity in result:
                eid = entity["id"]
                if eid not in seen_ids:
                    seen_ids.add(eid)
                    found_entities.append(entity)

        # Phase 2: fetch relations for all unique entities concurrently
        relation_tasks = [
            self.get_entity_relations(ent["id"], hops=hops)
            for ent in found_entities
        ]
        relation_results = await asyncio.gather(*relation_tasks, return_exceptions=True)

        all_relations: list[GraphRelation] = []
        for result in relation_results:
            if isinstance(result, BaseException):
                logger.warning("Relation fetch failed: {}", result)
                continue
            all_relations.extend(result)

        elapsed_ms = (time.perf_counter() - t0) * 1000
        logger.debug(
            "get_context_for_entities: {} entities, {} relations in {:.1f}ms",
            len(found_entities),
            len(all_relations),
            elapsed_ms,
        )
        return found_entities, all_relations

    # ------------------------------------------------------------------
    # health_check
    # ------------------------------------------------------------------

    async def health_check(self) -> bool:
        """Return ``True`` if Neo4j is reachable, ``False`` otherwise."""
        try:
            async with self._driver.session() as session:
                await session.run(_HEALTH_CHECK)
            return True
        except Exception:
            return False
