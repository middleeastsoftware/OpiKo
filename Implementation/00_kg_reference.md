# 13 — Knowledge Graph Project Reference

This file is a self-contained reference extracted directly from the Knowledge Graph project source code.
Claude Code does **not** need to open the Knowledge Graph project to implement steps 01–12.
All critical schema, query, and API information is documented here.

---

## Knowledge Graph API

The Knowledge Graph project runs as a separate service.

| Property | Value |
|---|---|
| Default base URL | `http://localhost:8000` |
| Auth header | `X-API-Key: <value>` |
| Admin header | `X-Admin-Key: <value>` |
| Default port (docker) | `8000` (mapped from container port 8000) |

The Opiko setting `OPIKO_KG_API_BASE_URL` and `OPIKO_KG_API_KEY` must match the running KG service.

---

## Ingest Endpoint (Used by the Opiko Hook)

The Opiko ingest hook (`src/opiko/graph/hook.py`) calls this endpoint:

```
POST /ingest
Headers: X-API-Key: <kg_api_key>
Body:
{
  "type": "text",          // "text" | "pdf" | "url"
  "content": "<text>",     // raw text string
  "filename": "<name>"     // optional display name
}
Response:
{
  "task_id": "<uuid>"
}
```

The KG project processes the document asynchronously via Celery. Opiko does not poll the status — it fires and forgets. The KG project handles entity extraction, relation extraction, trust scoring, and Neo4j writing internally.

---

## Neo4j Schema

### Node Labels and Constraints

The following labels have dedicated constraints and indexes:

| Label | Has Unique ID Constraint | Has Name Index | Has Vector Index |
|---|---|---|---|
| `Person` | Yes | Yes | Yes (`entity_embeddings`) |
| `Organization` | Yes | Yes | Yes (`entity_embeddings_org`) |
| `Location` | Yes | Yes | Yes (`entity_embeddings_location`) |
| `Concept` | Yes | Yes | Yes (`entity_embeddings_concept`) |
| `Event` | Yes | Yes | Yes (`entity_embeddings_event`) |
| `Product` | Yes | Yes | Yes (`entity_embeddings_product`) |
| `Document` | Yes | No | No |
| `Entity` | Yes | Yes | Yes (`entity_embeddings_generic`) |

**`Entity` label** is used for custom domain-specific types (e.g. `Disease`, `Gene`, `Law`, `Treaty`, `Chemical`, `Animal`) that do not fit the standard labels. These nodes carry `entity_type` as a property to preserve the original type string.

**`VALID_LABELS`** (source: `writer.py`):
```python
{"Person", "Organization", "Location", "Concept", "Document", "Event", "Product"}
```
Any type outside this set is stored under the generic `Entity` label with `entity_type` property set to the original string.

### Special Node Labels (Never Query These)

The following labels are infrastructure nodes — never include them in entity queries:

| Label | Purpose |
|---|---|
| `EpisodicNode` | Raw chunk episodes — source text, not semantic entities |
| `FeatureStore` | Pipeline tuning parameters |
| `AuditLog` | Internal audit trail |
| `RelationRegistry` | Tracks all relation types seen |
| `EntityTypeRegistry` | Tracks all entity types seen |
| `SourceReliability` | Per-source trust scoring |
| `AliasRegistry` | Entity merge decisions |
| `AliasDecision` / `AliasDecisionLog` | Merge history |
| `CommunityNode` | Graph community summaries |

Always filter with `WHERE NOT node:EpisodicNode` or `WHERE NOT n:EpisodicNode` in queries.

### Node Properties

Every entity node (Person, Organization, Location, etc.) has these properties:

| Property | Type | Description |
|---|---|---|
| `id` | string | Unique UUID identifier |
| `name` | string | Entity name (normalized) |
| `entity_type` | string | Original type string (e.g. `"Person"`, `"Disease"`) |
| `description` | string | 1–2 sentence description from extraction |
| `trust_score` | float | Confidence score 0.0–1.0; minimum for storage is `0.6` |
| `low_confidence` | bool | True when trust_score is borderline |
| `source_doc` | string | Source document filename |
| `source_document` | string | Full source document path (same value as source_doc in most cases) |
| `source_url` | string | Source URL if ingested from web |
| `chunk_id` | string | ID of the chunk this entity was extracted from |
| `extracted_at` | string | ISO8601 timestamp of extraction |
| `ingested_at` | string | ISO8601 timestamp of ingestion |
| `embedding` | list[float] | 1536-dimensional vector (OpenAI `text-embedding-3-small`) |

**Trust score rule:** `trust_score >= 0.6` is the minimum for Neo4j storage. Entities below this threshold go to the review queue and are not in the graph. Always filter with `trust_score >= 0.6` in Cypher queries to be consistent.

### Relation Properties

Every relationship edge has these properties:

| Property | Type | Description |
|---|---|---|
| `trust_score` | float | Confidence score 0.0–1.0 |
| `evidence_text` | string | Exact or paraphrased sentence from source supporting this relation |
| `description` | string | 1-sentence explanation of the relation |
| `source_doc` | string | Source document filename |
| `source_document` | string | Full source document path |
| `source_url` | string | Source URL if from web |
| `chunk_id` | string | ID of the chunk this relation was extracted from |
| `extracted_at` | string | ISO8601 timestamp |
| `ingested_at` | string | ISO8601 timestamp |
| `valid_at` | string \| null | When the fact became true in the real world (ISO8601) |
| `invalid_at` | string \| null | When the fact stopped being true |
| `expired_at` | string \| null | When a newer contradicting relation superseded this one |
| `is_emergent` | bool | True when relation is inferred from multiple sources |
| `support_count` | int | Number of distinct sources that mention this relation |

**Active relation filter:** `r.expired_at IS NULL` — always apply this to exclude superseded relations.

### Special Relation Types (Exclude from Context)

| Relation | Meaning |
|---|---|
| `MENTIONS` | Structural link from EpisodicNode to entity. Not semantic — always exclude with `type(r) <> 'MENTIONS'` |

All other relation types are domain-specific UPPER_SNAKE_CASE strings extracted by the LLM. Common examples: `WORKS_AT`, `FOUNDED_BY`, `LOCATED_IN`, `PART_OF`, `RELATED_TO`, `INFLUENCED`, `COLLABORATED_WITH`, `CEO_OF`, `ACQUIRED_BY`.

The relation type vocabulary grows dynamically — there is no fixed allowlist. The `RelationRegistry` node tracks all types seen.

---

## Fulltext Search Index

**Index name:** `entity_name_fulltext` (created in migration v008)

**Covers:** `Person | Organization | Location | Concept | Event | Product | Entity`

**Does not cover:** `Document` nodes (no name index in fulltext)

**Query pattern:**
```cypher
CALL db.index.fulltext.queryNodes('entity_name_fulltext', $search_term)
YIELD node, score
WHERE NOT node:EpisodicNode
AND node.trust_score >= 0.6
RETURN node.id AS id,
       COALESCE(node.entity_type, labels(node)[0]) AS label,
       node.name AS name,
       node.description AS description,
       node.trust_score AS trust_score,
       node.source_doc AS source_doc
LIMIT $limit
```

Use `search_term = f"{entity_name}*"` for prefix matching (appending `*`).
Escape quotes in `entity_name` before passing: replace `"` with `\"` and `'` with `\'`.

**Fallback** (when index does not exist yet):
```cypher
MATCH (n)
WHERE NOT n:EpisodicNode
AND toLower(n.name) CONTAINS toLower($name)
AND n.trust_score >= 0.6
RETURN n.id AS id,
       COALESCE(n.entity_type, labels(n)[0]) AS label,
       n.name AS name,
       n.description AS description,
       n.trust_score AS trust_score,
       n.source_doc AS source_doc
LIMIT $limit
```

---

## Entity Relations Query Pattern

Used by `GraphClient.get_entity_relations`. Matches both directions (undirected):

```cypher
MATCH (a {id: $id})-[r]-(b)
WHERE type(r) <> 'MENTIONS'
AND r.expired_at IS NULL
AND r.trust_score >= 0.6
RETURN a.name AS from_name,
       type(r) AS relation_type,
       b.name AS to_name,
       r.trust_score AS trust_score,
       r.evidence_text AS evidence_text,
       r.description AS description
LIMIT $limit
```

Use `LIMIT 20 * hops` — 20 per hop depth. Cap hops at 3 (`min(hops, 3)`).

---

## N-Hop BFS Traversal Pattern (Reference)

Used in the KG project's `get_neighborhood`. For reference — `GraphClient` implements its own version:

```cypher
MATCH (start {id: $id})-[r*1..{hops}]-(neighbor)
WHERE NOT neighbor:EpisodicNode AND NOT start:EpisodicNode
UNWIND r AS rel
WITH neighbor, rel
WHERE type(rel) <> 'MENTIONS' AND rel.expired_at IS NULL
RETURN DISTINCT neighbor.id AS id,
       labels(neighbor)[0] AS label,
       neighbor.name AS name,
       neighbor.description AS description,
       neighbor.trust_score AS trust_score,
       neighbor.source_doc AS source_doc
```

Note: Variable-length path queries (`r*1..N`) are expensive. For the Opiko integration, use the single-hop `get_entity_relations` pattern instead, called with the appropriate `hops` parameter.

---

## GLiNER Label List

The `NEO4J_ENTITY_LABELS` list in `src/opiko/graph/gliner.py` must match the node types actually present in Neo4j. Based on `VALID_LABELS` from the KG project:

```python
NEO4J_ENTITY_LABELS = [
    "person",
    "organization",
    "location",
    "concept",
    "event",
    "product",
    "document",
]
```

And `LABEL_TO_NODE_TYPE` maps to:

| GLiNER label | Neo4j node type | Note |
|---|---|---|
| `person` | `Person` | Has dedicated constraint + vector index |
| `organization` | `Organization` | Has dedicated constraint + vector index |
| `location` | `Location` | Has dedicated constraint + vector index |
| `concept` | `Concept` | Has dedicated constraint + vector index |
| `event` | `Event` | Has dedicated constraint + vector index |
| `product` | `Product` | Has dedicated constraint + vector index |
| `document` | `Document` | Has constraint, no fulltext index |

**Important:** If the domain uses custom entity types (e.g. `Disease`, `Gene`, `Law`), they are stored under the `Entity` label in Neo4j. GLiNER cannot detect these automatically — they must be added to `NEO4J_ENTITY_LABELS` manually when the domain requires it. The `EntityTypeRegistry` in Neo4j tracks all custom types that have been extracted — query it to discover domain-specific types:

```
GET /registry/entity-types   (Knowledge Graph API endpoint)
```

---

## Infrastructure Notes

- The KG project uses **Celery + Redis** for async task processing. `POST /ingest` returns a `task_id` immediately; extraction runs in the background.
- Opiko's hook fires and forgets — it does not poll `GET /ingest/{task_id}/status`.
- Neo4j runs on the default Bolt port `7687`. Both projects connect to the same Neo4j instance.
- The KG project's embedding model is `text-embedding-3-small` (1536 dimensions). Opiko uses its own configured embedder — these are independent.
- `MIN_TRUST_SCORE=0.6` in the KG project matches `graph_enricher_trust_score_min=0.6` in Opiko's settings. They must always be equal.
