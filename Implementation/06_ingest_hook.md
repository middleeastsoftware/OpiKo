# 05 — Ingest Hook: Pipeline Hook Mechanism

Add a post-ingest hook system to `IngestPipeline`. No ingest endpoint is modified.
After a document is successfully processed, the hook calls the Knowledge Graph API
to trigger entity and relation extraction in the KG project.

---

## Design Notes

- The hook is called **after** `_process_source` returns `"succeeded"` — never for skipped or failed documents
- Hooks run via `asyncio.gather` — they do not block each other
- Any exception in a hook is caught and logged — it **never** propagates to the caller
- The KG project's existing `POST /ingest` endpoint handles the extraction logic — Opiko does not duplicate it
- Retry (`POST /ingest/jobs/{id}/retry`) and file watcher both invoke `IngestPipeline.run`, so the hook fires automatically for them

---

## 1. `src/opiko/graph/hook.py` — Knowledge Graph Ingest Hook

Create this file. It defines a callable class that sends document content to the KG API.

### `KnowledgeGraphIngestHook` class

**Constructor parameters:**
- `kg_api_base_url: str` — base URL, trailing slash stripped
- `kg_api_key: str` — value for the `X-API-Key` header
- `timeout: float` — default `60.0` seconds

**`__call__` signature:**
```python
async def __call__(self, source: str, content: str, report: IngestReport) -> None
```

**Behaviour:**
1. If `content` is empty or blank, log at DEBUG and return immediately
2. Build the payload: `{"type": "text", "content": content, "filename": <basename of source>}`
3. Use `httpx.AsyncClient` to `POST` to `{kg_api_base_url}/ingest` with the `X-API-Key` header
4. Call `response.raise_for_status()`
5. Log the returned `task_id` at INFO level
6. Wrap everything in `try/except Exception` — log the error and return; **never re-raise**

---

## 2. `src/opiko/ingest/pipeline.py` — Hook Mechanism

### 2a. Add `post_ingest_hooks` parameter to `__init__`

Add `post_ingest_hooks: list | None = None` as the last parameter.
Store as `self._post_ingest_hooks: list = post_ingest_hooks or []`.

### 2b. Add `_run_hook_safe` method

This private method runs a single hook and catches all exceptions:

```python
async def _run_hook_safe(self, hook, source: str, content: str, report: IngestReport) -> None:
    try:
        await hook(source, content, report)
    except Exception:
        logger.exception("Post-ingest hook failed for source={src}", src=source)
```

### 2c. Call hooks from `_process_source`

At the end of the `try` block in `_process_source`, **after** `await self._doc_repo.update_status(doc.id, DocumentStatus.completed)` and **before** `return "succeeded"`, add:

```python
if self._post_ingest_hooks:
    await asyncio.gather(
        *[self._run_hook_safe(hook, source, doc.content, None) for hook in self._post_ingest_hooks],
        return_exceptions=True,
    )
```

Note: `doc.content` is the cleaned document text available at this point in `_process_source`.
Pass `None` for `report` since the final report is not yet assembled at this stage.

---

## 3. `src/opiko/ingest/factories.py` — Wire the Hook

In `build_ingest_pipeline`, after creating the `chunker`, build and attach the KG hook:

```python
post_ingest_hooks = []
if (
    getattr(settings, "graph_enricher_enabled", False)
    and getattr(settings, "kg_api_base_url", "")
    and getattr(settings, "kg_api_key", "")
):
    from opiko.graph.hook import KnowledgeGraphIngestHook
    post_ingest_hooks.append(
        KnowledgeGraphIngestHook(
            kg_api_base_url=settings.kg_api_base_url,
            kg_api_key=settings.kg_api_key,
        )
    )
    logger.info("Knowledge Graph ingest hook registered")
```

Pass `post_ingest_hooks=post_ingest_hooks` to the `IngestPipeline` constructor.

---

## Checklist

- [ ] `src/opiko/graph/hook.py` created
- [ ] Hook sends `POST /ingest` to the KG API with the correct payload and header
- [ ] Hook failure never propagates — caught and logged
- [ ] `IngestPipeline.__init__` accepts `post_ingest_hooks`
- [ ] `IngestPipeline._run_hook_safe` catches all exceptions
- [ ] Hook fires in `_process_source` after `DocumentStatus.completed` update, before `return "succeeded"`
- [ ] Hooks run via `asyncio.gather` with `return_exceptions=True`
- [ ] `build_ingest_pipeline` wires the hook only when `graph_enricher_enabled`, `kg_api_base_url`, and `kg_api_key` are all set
