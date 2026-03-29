# 06 — Retrieve Search: GraphEnricher Wiring

Wire `GraphEnricher` into `POST /retrieve/search`. The existing pipeline flow is unchanged —
graph enrichment is inserted **after** `engine.search()` and **before** `refine_pipeline.refine()`.

---

## Flow Before and After

**Before:**
```
POST /retrieve/search → engine.search() → refine_pipeline.refine() → SearchResultResponse
```

**After:**
```
POST /retrieve/search → engine.search() → GraphEnricher.enrich() → refine_pipeline.refine() → SearchResultResponse
```

---

## 1. `src/opiko/api/deps.py` — GraphEnricher Dependency

### 1a. Add imports

```python
from opiko.graph.client import GraphClient
from opiko.graph.enricher import GraphEnricher
from opiko.graph.gliner import GLiNERLinker
from opiko.graph.models import GraphMode
```

### 1b. Add `get_graph_enricher` factory

Add this async function to `deps.py`. It returns `GraphEnricher | None`.

Returns `None` when:
- `settings_resolver.graph_enricher_enabled` is `False`
- `conn.neo4j_driver` is `None` (Neo4j disabled or failed to start)

When both conditions are met, build and return a `GraphEnricher` instance:
- `GraphClient(conn.neo4j_driver)`
- `GLiNERLinker(model_name=settings_resolver.graph_enricher_gliner_model, threshold=settings_resolver.graph_enricher_gliner_threshold)`
- `default_mode=GraphMode(settings_resolver.graph_enricher_default_mode)`

### 1c. Add `GraphEnricherDep` type alias

```python
GraphEnricherDep = Annotated["GraphEnricher | None", Depends(get_graph_enricher)]
```

---

## 2. `src/opiko/api/schemas.py` — Add `graph_mode` to `SearchRequest`

In the `SearchRequest` model, add after the existing `filters` field:

```python
graph_mode: str | None = Field(
    None,
    description=(
        "Graph enrichment strategy for this request. "
        "One of: PARALLEL_HYBRID, CHUNK_ENRICHMENT, QUERY_FALLBACK, QUERY_ENRICHMENT. "
        "Omit to use the system or collection default."
    ),
)
```

---

## 3. `src/opiko/api/routers/retrieve.py` — Wire into `search`

### 3a. Add imports

```python
from opiko.api.deps import GraphEnricherDep
from opiko.graph.models import GraphMode
```

### 3b. Add `graph_enricher` parameter to `search`

Add `graph_enricher: GraphEnricherDep` to the function signature.

### 3c. Add enrichment block

Insert the following block **after** `response = await asyncio.wait_for(engine.search(query), ...)` and **before** `if response.results:` (the refine block):

```python
# Graph enrichment — runs after vector search, before refine
graph_output = None
if graph_enricher is not None and response.results:
    try:
        mode = GraphMode(body.graph_mode) if body.graph_mode else None
        graph_output = await graph_enricher.enrich(
            query=body.query,
            results=list(response.results),
            mode=mode,
        )
    except Exception:
        logger.opt(exception=True).warning(
            "GraphEnricher failed — continuing without graph context"
        )
```

### 3d. Attach chunk-level graph context to refined items

Inside the refine block, when building each `SearchResultItem` from `refine_result.ranked_chunks`, add the `graph_context` field:

```python
chunk_graph_ctx = None
if graph_output and graph_output.chunk_graph_contexts:
    chunk_graph_ctx = graph_output.chunk_graph_contexts.get(str(rc.chunk_id))
```

Pass `graph_context=chunk_graph_ctx` to `SearchResultItem(...)`.

### 3e. Attach query-level context to `SearchResultResponse`

In every `return SearchResultResponse(...)` call, add:

```python
query_graph_context=graph_output.query_graph_context if graph_output else None,
```

This applies to both the refine-path return and the fallback return at the bottom of the function.
For the **multi-query path** (inside the `pre_retrieve` block), also pass `query_graph_context=None` since graph enrichment is not applied to multi-query responses.

---

## Checklist

- [ ] `get_graph_enricher` returns `None` when Neo4j is unavailable — does not raise
- [ ] `GraphEnricherDep` type alias defined in `deps.py`
- [ ] `graph_mode` field added to `SearchRequest`
- [ ] `search` function accepts `graph_enricher: GraphEnricherDep`
- [ ] Enrichment block placed after `engine.search`, before refine
- [ ] GraphEnricher failure is caught — search continues without graph context
- [ ] `graph_context` attached to each `SearchResultItem`
- [ ] `query_graph_context` attached to all `SearchResultResponse` returns
