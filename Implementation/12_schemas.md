# 11 — Schemas: Add Graph Context Fields to Response Models

Add graph context fields to the API response models and the retrieve domain model.
All new fields are optional — backward compatibility is fully preserved.

---

## 1. `src/opiko/retrieve/models.py` — `EnrichedResult`

Add one field after `parent_content`:

```python
graph_context: str | None = None
```

**Description:** Chunk-level graph context produced by `GraphEnricher`. Populated in
`CHUNK_ENRICHMENT` and `PARALLEL_HYBRID` modes. `None` otherwise.

---

## 2. `src/opiko/api/schemas.py` — `SearchResultItem`

Add one field after `keywords`:

```python
graph_context: str | None = Field(
    None,
    description=(
        "Knowledge Graph context for this chunk. Contains entities and relationships "
        "extracted from the graph that are relevant to this chunk's content. "
        "Present only when graph enrichment is enabled and entities were found."
    ),
)
```

---

## 3. `src/opiko/api/schemas.py` — `SearchResultResponse`

Add one field after `route_decision` and before `results`:

```python
query_graph_context: str | None = Field(
    None,
    description=(
        "Query-level Knowledge Graph context. Contains entities and relationships "
        "related to the search query. Present when QUERY_ENRICHMENT or "
        "PARALLEL_HYBRID mode is active and entities were found in the graph."
    ),
)
```

---

## 4. `src/opiko/api/schemas.py` — `SearchRequest`

Add one field after `filters`:

```python
graph_mode: str | None = Field(
    None,
    description=(
        "Graph enrichment strategy for this request. "
        "Valid values: PARALLEL_HYBRID, CHUNK_ENRICHMENT, QUERY_FALLBACK, QUERY_ENRICHMENT. "
        "Omit to use the system or collection-level default."
    ),
)
```

---

## Notes

- All four changes are purely additive — no existing field is modified or removed
- `SearchResultItem.graph_context` is `None` in `QUERY_ENRICHMENT` mode (query context is on the response, not per-chunk)
- `SearchResultResponse.query_graph_context` is `None` in `CHUNK_ENRICHMENT` mode
- The `ChatResponse` model in `chat.py` (step 07) already includes `query_graph_context` — no change needed there

---

## Checklist

- [ ] `EnrichedResult.graph_context: str | None = None` added in `retrieve/models.py`
- [ ] `SearchResultItem.graph_context` field added in `schemas.py`
- [ ] `SearchResultResponse.query_graph_context` field added in `schemas.py`
- [ ] `SearchRequest.graph_mode` field added in `schemas.py`
- [ ] All new fields have `None` as default — no existing tests broken
- [ ] OpenAPI docs at `/docs` show the new fields
