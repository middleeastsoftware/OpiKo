# 03 — Graph Client: Async Neo4j Reader

Create `src/opiko/graph/client.py`. This module talks directly to Neo4j using the async driver
from `ConnectionManager`. It does **not** call the Knowledge Graph REST API.

---

## Design Notes

- All Cypher queries filter `trust_score >= 0.6` — this matches the KG project's minimum write threshold
- Active-only relations are returned: `r.expired_at IS NULL`
- The `MENTIONS` relationship type is always excluded — it is a structural edge, not a semantic one
- Fulltext index (`entity_name_fulltext`) is tried first; CONTAINS scan is the fallback
- Each method opens and closes its own session — no session is shared across calls
- All methods are `async` — the Neo4j Python driver's async API is used throughout

---

## `src/opiko/graph/client.py`

### `GraphClient` class

**Constructor:** accepts a single `driver: AsyncDriver` argument.

---

### Method: `search_entities`

**Signature:** `async def search_entities(self, entity_name: str, node_type: str | None = None, limit: int = 5) -> list[dict]`

**Purpose:** Find Neo4j entities by name. Called once per GLiNER-detected entity.

**Behaviour:**
1. Try the fulltext index first: `CALL db.index.fulltext.queryNodes('entity_name_fulltext', $search_term)` with `search_term = f"{entity_name}*"`. Filter: `NOT node:EpisodicNode`, `node.trust_score >= 0.6`. If `node_type` is given, also filter `labels(node)[0] = node_type`. Return if results are non-empty.
2. On any exception (index not yet created) or empty result, fall back to a `toLower(n.name) CONTAINS toLower($name)` full scan with the same trust and type filters.
3. Return fields: `id`, `label` (`COALESCE(entity_type, labels(n)[0])`), `name`, `description`, `trust_score`, `source_doc`.

---

### Method: `get_entity_relations`

**Signature:** `async def get_entity_relations(self, entity_id: str, hops: int = 2) -> list[GraphRelation]`

**Purpose:** Retrieve relations for a known entity ID. `hops` controls traversal depth.

**Behaviour:**
- Cap `hops` at 3 (safety limit)
- Match pattern: `(a {id: $id})-[r]-(b)` where `type(r) <> 'MENTIONS'` and `r.expired_at IS NULL` and `r.trust_score >= 0.6`
- Limit results to `20 * hops` rows
- Skip rows where `from_name` or `to_name` is null or empty
- Return a list of `GraphRelation` objects

---

### Method: `get_context_for_entities`

**Signature:** `async def get_context_for_entities(self, entities: list[tuple[str, str]], hops: int = 2) -> tuple[list[dict], list[GraphRelation]]`

**Purpose:** Search entities and collect their relations in one call. Used by `GraphEnricher` for both query and chunk enrichment.

**Behaviour:**
1. For each `(entity_name, node_type)` pair, call `search_entities`
2. Deduplicate by entity ID — never process the same Neo4j node twice
3. For each unique entity, call `get_entity_relations(entity_id, hops=hops)`
4. Accumulate all entities and relations
5. Log total counts and elapsed time at DEBUG level
6. Return `(found_entities, all_relations)`

---

### Method: `health_check`

**Signature:** `async def health_check(self) -> bool`

**Purpose:** Simple connectivity probe used by the health endpoint.

**Behaviour:** Run `RETURN 1 AS ok`, return `True` on success, `False` on any exception.

---

## Checklist

- [ ] `src/opiko/graph/client.py` created
- [ ] `search_entities` tries fulltext index first, falls back to CONTAINS
- [ ] Both search paths apply `trust_score >= 0.6` filter
- [ ] `get_entity_relations` always excludes `MENTIONS` and expired relations
- [ ] `get_context_for_entities` deduplicates by entity ID
- [ ] `health_check` returns `bool` — never raises
- [ ] All methods are `async` using the Neo4j async driver API
