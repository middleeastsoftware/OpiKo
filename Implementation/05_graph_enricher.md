# 04 — GraphEnricher: 4 Retrieval Strategies

Create `src/opiko/graph/enricher.py`. This is the central orchestrator that selects
and executes the appropriate graph retrieval strategy.

---

## Critical Rules (Must Be Preserved in Code)

1. **"Entity found" ≠ "sufficient context"** — `QUERY_FALLBACK` triggers on **zero relations from Neo4j**, not on zero GLiNER entities
2. **`PARALLEL_HYBRID` is parallel** — query and chunk enrichment run via `asyncio.gather`, never sequentially
3. **Graph failures are non-fatal** — any exception in any strategy must be caught, logged, and swallowed; an empty `GraphEnricherOutput` is returned so the RAG pipeline continues
4. **Hop depth is fixed per mode** — Query paths always use 2 hops; Chunk paths always use 1 hop

---

## Hop Depth Reference

| Mode | Query Hops | Chunk Hops |
|---|---|---|
| QUERY_ENRICHMENT | 2 | — |
| CHUNK_ENRICHMENT | — | 1 |
| PARALLEL_HYBRID | 2 | 1 |
| QUERY_FALLBACK | 2 (first) | 1 (fallback only) |

---

## `src/opiko/graph/enricher.py`

### `GraphEnricher` class

**Constructor parameters:**
- `client: GraphClient`
- `linker: GLiNERLinker`
- `default_mode: GraphMode` — defaults to `GraphMode.PARALLEL_HYBRID`

---

### Public method: `enrich`

**Signature:**
```python
async def enrich(
    self,
    query: str,
    results: list[EnrichedResult],
    mode: GraphMode | None = None,
) -> GraphEnricherOutput
```

**Behaviour:**
1. Resolve `mode`: use `mode` if provided, otherwise fall back to `self.default_mode`
2. Record start time
3. Dispatch to the appropriate private strategy method based on mode
4. Wrap the dispatch in a broad `except Exception` — on failure, log the error and return `GraphEnricherOutput(mode_used=effective_mode)`
5. Log completion with mode, entity count, relation count, and latency at INFO level
6. Return the output

---

### Private strategy: `_parallel_hybrid`

Run query enrichment and chunk enrichment **concurrently** using `asyncio.gather` with `return_exceptions=True`.

- If query task raises: log a warning, treat as zero context
- If chunk task raises: log a warning, treat as zero context
- Merge results from both tasks into a single `GraphEnricherOutput`
- `mode_used` = `GraphMode.PARALLEL_HYBRID`

---

### Private strategy: `_chunk_enrichment`

Call `_run_chunk_enrichment(results, hops=1)`.
Set `query_graph_context = None`.
Set `mode_used = GraphMode.CHUNK_ENRICHMENT`.

---

### Private strategy: `_query_fallback`

1. Call `_run_query_enrichment(query, hops=2)` to get `(context_str, entity_count, relation_count)`
2. **If `relation_count == 0`** (regardless of entity_count): log that fallback is triggered, call `_run_chunk_enrichment(results, hops=1)`, return with `query_graph_context = None`
3. If `relation_count > 0`: return the query context with `chunk_graph_contexts = {}`
4. `mode_used` = `GraphMode.QUERY_FALLBACK` in both cases

---

### Private strategy: `_query_enrichment`

Call `_run_query_enrichment(query, hops=2)`.
Set `chunk_graph_contexts = {}`.
Set `mode_used = GraphMode.QUERY_ENRICHMENT`.

---

### Internal helper: `_run_query_enrichment`

**Returns:** `tuple[str | None, int, int]` — (context_string, entity_count, relation_count)

Steps:
1. Call `await self._linker.detect_async(query)` — if empty list, return `(None, 0, 0)`
2. Build `entity_pairs = [(e.text, e.node_type) for e in detected]`
3. Call `await self._client.get_context_for_entities(entity_pairs, hops=hops)`
4. If both lists empty, return `(None, 0, 0)`
5. Call `build_context_string(found_entities, relations)` from `opiko.graph.prompt`
6. Return `(context_str or None, len(found_entities), len(relations))`

---

### Internal helper: `_run_chunk_enrichment`

**Returns:** `tuple[dict[str, str], int, int]` — (chunk_id → context_str map, total_entities, total_relations)

Steps:
1. Iterate over each `EnrichedResult` in `results`
2. Skip chunks with empty or blank `content`
3. Call `await self._linker.detect_async(result.content)` — skip if empty
4. Call `await self._client.get_context_for_entities(entity_pairs, hops=hops)`
5. Skip if both returned lists are empty
6. Call `build_context_string(found_entities, relations)` — store as `chunk_ctxs[str(result.chunk_id)]`
7. Accumulate total entity and relation counts
8. Return all three values

---

## Checklist

- [ ] `src/opiko/graph/enricher.py` created
- [ ] `PARALLEL_HYBRID` uses `asyncio.gather` — not sequential awaits
- [ ] `QUERY_FALLBACK` triggers on `relation_count == 0`, not on entity count
- [ ] All strategies wrap the entire body in `try/except Exception` — never propagate
- [ ] Empty `GraphEnricherOutput` is returned on failure (pipeline must not break)
- [ ] Correct hop depths used in every strategy
- [ ] `enrich` logs mode, entity count, relation count, and latency at INFO
