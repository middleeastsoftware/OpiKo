# 01 — Settings: Config and Connection Management

Add Neo4j connectivity and GraphEnricher configuration to Opiko.
No other step can proceed without this one.

---

## 1. `pyproject.toml` — New Dependencies

Add to the `dependencies` list:

- `neo4j>=5.0,<6.0`
- `gliner>=0.2,<1.0`

---

## 2. `src/opiko/shared/config.py` — New Settings Fields

Add three new blocks to `OpiKoSettings`. Place them in this order, after the Qdrant block.

### Neo4j block

| Field | Type | Default | Description |
|---|---|---|---|
| `neo4j_uri` | `str` | `"bolt://localhost:7687"` | Neo4j Bolt connection URI |
| `neo4j_user` | `str` | `"neo4j"` | Authentication username |
| `neo4j_password` | `str` | `""` | Authentication password |
| `neo4j_max_connection_pool_size` | `int` | `50` | Driver connection pool size |
| `neo4j_enabled` | `bool` | `True` | When `False`, all Neo4j init and graph enrichment is skipped entirely |

### GraphEnricher block

| Field | Type | Default | Description |
|---|---|---|---|
| `graph_enricher_enabled` | `bool` | `True` | Master switch for graph enrichment |
| `graph_enricher_default_mode` | `str` | `"PARALLEL_HYBRID"` | System-wide default mode; valid values: `PARALLEL_HYBRID`, `CHUNK_ENRICHMENT`, `QUERY_FALLBACK`, `QUERY_ENRICHMENT` |
| `graph_enricher_gliner_model` | `str` | `"urchade/gliner_multi-v2.1"` | GLiNER model name (downloaded from HuggingFace on first use) |
| `graph_enricher_gliner_threshold` | `float` | `0.5` | Minimum GLiNER confidence score to accept an entity (0.0–1.0) |
| `graph_enricher_trust_score_min` | `float` | `0.6` | Minimum Neo4j trust score — matches the KG project's write threshold |
| `graph_chat_model` | `str` | `"gpt-4o"` | LiteLLM model string for `/retrieve/chat` generation |

### Knowledge Graph API block

| Field | Type | Default | Description |
|---|---|---|---|
| `kg_api_base_url` | `str` | `"http://localhost:8000"` | Base URL of the Knowledge Graph API (used by the ingest hook) |
| `kg_api_key` | `str` | `""` | `X-API-Key` header value for Knowledge Graph API requests |

---

## 3. `.env.example` — New Environment Variables

Append the following to `.env.example`:

```
# Neo4j
OPIKO_NEO4J_URI=bolt://localhost:7687
OPIKO_NEO4J_USER=neo4j
OPIKO_NEO4J_PASSWORD=changeme
OPIKO_NEO4J_MAX_CONNECTION_POOL_SIZE=50
OPIKO_NEO4J_ENABLED=true

# Graph Enricher
OPIKO_GRAPH_ENRICHER_ENABLED=true
OPIKO_GRAPH_ENRICHER_DEFAULT_MODE=PARALLEL_HYBRID
OPIKO_GRAPH_ENRICHER_GLINER_MODEL=urchade/gliner_multi-v2.1
OPIKO_GRAPH_ENRICHER_GLINER_THRESHOLD=0.5
OPIKO_GRAPH_ENRICHER_TRUST_SCORE_MIN=0.6
OPIKO_GRAPH_CHAT_MODEL=gpt-4o

# Knowledge Graph API (used by ingest hook)
OPIKO_KG_API_BASE_URL=http://localhost:8000
OPIKO_KG_API_KEY=your-knowledge-graph-api-key
```

---

## 4. `src/opiko/ingest/db/connections.py` — Add Neo4j to ConnectionManager

Follow the exact same pattern used for the existing stores (PG, MongoDB, Qdrant).

### 4a. Import

Add at the top of the file:

```python
from neo4j import AsyncGraphDatabase, AsyncDriver
```

### 4b. Instance variable

In `__init__`, after `self._object_store`:

```python
self._neo4j_driver: AsyncDriver | None = None
```

### 4c. `_init_neo4j` method

Add after `_init_object_store`. Behaviour:
- If `settings.neo4j_enabled` is `False`: log that Neo4j is disabled and return immediately — do **not** add an entry to `_store_status`
- If enabled: create an async driver with `AsyncGraphDatabase.driver(uri, auth=(user, password), max_connection_pool_size=...)`
- Call `self._neo4j_driver.verify_connectivity()` — this is a **synchronous** method in neo4j 5.x, do **not** use `await`
- On success: set `self._store_status["neo4j"] = True` and log info
- On any exception: set `self._store_status["neo4j"] = False`, log the exception, **do not re-raise**

### 4d. `initialize` method

Call `await self._init_neo4j()` after `await self._init_object_store()`.

### 4e. `close` method

After the Qdrant close block:

```python
if self._neo4j_driver is not None:
    await self._neo4j_driver.close()
    self._neo4j_driver = None
```

### 4f. Property

Add alongside the other properties. Return type is `AsyncDriver | None` — do **not** assert or raise; Neo4j may legitimately be `None` when disabled.

```python
@property
def neo4j_driver(self) -> AsyncDriver | None:
    """Return the Neo4j async driver, or None when disabled or unavailable."""
    return self._neo4j_driver
```

---

## 5. `src/opiko/shared/settings_registry.py` — Overridable Settings

### 5a. Add to `SETTINGS_CATEGORIES`

```python
# Graph Enricher
"graph_enricher_enabled":       SettingCategory.safe,
"graph_enricher_default_mode":  SettingCategory.safe,
"graph_enricher_gliner_threshold": SettingCategory.safe,
"graph_enricher_trust_score_min":  SettingCategory.careful,
"graph_chat_model":             SettingCategory.careful,
```

### 5b. Add to `CAREFUL_WARNINGS`

```python
"graph_enricher_trust_score_min": (
    "Lowering this threshold allows less-certain entities into graph context. "
    "Raising it may reduce context coverage."
),
"graph_chat_model": (
    "Changing the chat model affects response quality and cost on the next request."
),
```

---

## Checklist

- [ ] `pyproject.toml` updated with `neo4j` and `gliner`
- [ ] `OpiKoSettings` has Neo4j, GraphEnricher, and KG API blocks
- [ ] `.env.example` updated
- [ ] `ConnectionManager._init_neo4j` added (follows same pattern as other stores)
- [ ] `ConnectionManager.initialize` calls `_init_neo4j` last
- [ ] `ConnectionManager.close` closes the Neo4j driver
- [ ] `ConnectionManager.neo4j_driver` property returns `AsyncDriver | None`
- [ ] `settings_registry.py` has 5 new entries in `SETTINGS_CATEGORIES`
- [ ] `settings_registry.py` has 2 new entries in `CAREFUL_WARNINGS`
