# 02 — GLiNER: Entity Linking and Domain Models

Create the `src/opiko/graph/` package with its domain models and the GLiNER entity linker.

---

## 1. Create the Package

Create the directory `src/opiko/graph/` and add `__init__.py` with the content:

```python
"""Knowledge Graph integration for the Opiko RAG system."""
```

---

## 2. `src/opiko/graph/models.py` — Domain Models

Create this file. It contains all shared data structures used across the graph package.

### `GraphMode` enum

Inherits from `str` and `Enum`. Four members:
- `PARALLEL_HYBRID`
- `CHUNK_ENRICHMENT`
- `QUERY_FALLBACK`
- `QUERY_ENRICHMENT`

### `GraphRelation` model

Frozen Pydantic v2 model. Fields:

| Field | Type | Required | Description |
|---|---|---|---|
| `from_entity` | `str` | Yes | Source entity name |
| `relation_type` | `str` | Yes | Neo4j relationship type (e.g. `WORKS_AT`) |
| `to_entity` | `str` | Yes | Target entity name |
| `trust_score` | `float \| None` | No | Neo4j trust score of the relation |
| `evidence_text` | `str \| None` | No | Source sentence supporting the relation |
| `description` | `str \| None` | No | Human-readable relation description |

### `GraphEnricherOutput` model

Frozen Pydantic v2 model. Fields:

| Field | Type | Default | Description |
|---|---|---|---|
| `query_graph_context` | `str \| None` | `None` | Query-level graph context string |
| `chunk_graph_contexts` | `dict[str, str]` | `{}` | Maps `chunk_id` (str) → context string |
| `mode_used` | `GraphMode` | `QUERY_ENRICHMENT` | Which strategy was executed |
| `entities_found` | `int` | `0` | Total entities matched in Neo4j |
| `relations_found` | `int` | `0` | Total relations retrieved |
| `latency_ms` | `float` | `0.0` | Total enrichment duration |

---

## 3. `src/opiko/graph/gliner.py` — GLiNER Entity Linker

### Design Notes

- GLiNER's token limit is **512 tokens** (~1500 characters). Long texts must be split before calling the model.
- Split on sentence boundaries (`. `) to preserve context. Never truncate mid-sentence.
- The model is CPU-bound. Wrap all calls in `asyncio.get_running_loop().run_in_executor(None, ...)` to avoid blocking the event loop.
- Use `functools.lru_cache` to load the model once and reuse it across requests.
- Deduplicate entities by lowercased name before returning — the same entity name should appear only once.

### Constants to Define

**`NEO4J_ENTITY_LABELS`** — list of lowercase label strings passed to GLiNER:

```
person, organization, location, concept, event, product, document
```

This list mirrors the node types used in the Knowledge Graph project.
When the Neo4j schema changes, only this list needs to be updated — no retraining.

**`LABEL_TO_NODE_TYPE`** — dict mapping lowercase GLiNER labels to Neo4j PascalCase node types:

| GLiNER label | Neo4j node type |
|---|---|
| `person` | `Person` |
| `organization` | `Organization` |
| `location` | `Location` |
| `concept` | `Concept` |
| `event` | `Event` |
| `product` | `Product` |
| `document` | `Document` |

### `DetectedEntity` named tuple

Three fields: `text` (str), `node_type` (str), `score` (float).

### `GLiNERLinker` class

**Constructor parameters:**
- `model_name: str` — defaults to `"urchade/gliner_multi-v2.1"`
- `threshold: float` — defaults to `0.5`
- `labels: list[str] | None` — defaults to `NEO4J_ENTITY_LABELS`

**`detect(text: str) -> list[DetectedEntity]`** (synchronous):
1. Return empty list for blank/empty text
2. Split text into ≤1500-character chunks on sentence boundaries
3. For each chunk, call `model.predict_entities(chunk, labels, threshold=threshold)`
4. Map the `label` field through `LABEL_TO_NODE_TYPE`; skip entries with unknown labels
5. Deduplicate by `text.lower()` — keep the highest-scoring occurrence
6. Return sorted by `score` descending

**`detect_async(text: str) -> Coroutine[list[DetectedEntity]]`** (async wrapper):
Run `detect` in a thread pool executor to avoid blocking the event loop.

---

## Checklist

- [ ] `src/opiko/graph/__init__.py` created
- [ ] `src/opiko/graph/models.py` created with `GraphMode`, `GraphRelation`, `GraphEnricherOutput`
- [ ] `src/opiko/graph/gliner.py` created with `GLiNERLinker`
- [ ] `detect` correctly splits texts longer than ~1500 characters
- [ ] `detect_async` uses `run_in_executor` — does not block the event loop
- [ ] Deduplication works — same entity name appears only once in output
- [ ] Unknown GLiNER labels are silently skipped
