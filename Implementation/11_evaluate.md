# 10 — Evaluate: Include Graph Context in RAGAS

When the LLM generates an answer using both chunk content and graph context,
evaluation must see all sources. Without this change, RAGAS will mark
graph-sourced claims as hallucinations, producing misleading scores.

---

## The Problem

Current `EvalEngine.evaluate`:

```python
contexts = [c.content for c in request.context_chunks]  # only chunk text
```

When the LLM used graph context to answer, that context is invisible to RAGAS.
A factually correct answer backed by the graph will score low on faithfulness
and high on hallucination.

---

## 1. `src/opiko/evaluate/models.py` — Add Graph Context Fields to `EvalRequest`

Add two optional fields to `EvalRequest` after `metadata`:

| Field | Type | Default | Description |
|---|---|---|---|
| `query_graph_context` | `str \| None` | `None` | Query-level graph context from `GraphEnricherOutput` |
| `chunk_graph_contexts` | `dict[str, str] \| None` | `None` | Maps chunk_id (str) → graph context string |

These fields are optional to maintain full backward compatibility.
Existing `/evaluate/run` calls without graph context continue to work unchanged.

---

## 2. `src/opiko/evaluate/engine.py` — Include Graph Context in RAGAS Input

In `EvalEngine.evaluate`, replace the line:

```python
contexts = [c.content for c in request.context_chunks]
```

with logic that appends graph context when present:

```python
contexts = [c.content for c in request.context_chunks]

if request.query_graph_context and request.query_graph_context.strip():
    contexts.append(f"[Knowledge Graph Context]\n{request.query_graph_context}")

if request.chunk_graph_contexts:
    for chunk in request.context_chunks:
        ctx = request.chunk_graph_contexts.get(str(chunk.chunk_id))
        if ctx and ctx.strip():
            contexts.append(f"[Graph Context — chunk {chunk.chunk_id}]\n{ctx}")
```

The `contexts` list is then passed to `self._ragas.evaluate_all(...)` as before.

---

## 3. Usage Pattern with `/retrieve/chat`

After receiving a response from `POST /retrieve/chat`, clients can evaluate it like this:

```json
POST /evaluate/run
{
  "query_text": "Where did Einstein work?",
  "answer": "Einstein worked at Princeton.",
  "context_chunks": [
    {"chunk_id": "...", "content": "Einstein was a physicist...", "source": "doc.pdf"}
  ],
  "query_graph_context": "Entities:\n- Einstein (Person)\nRelations:\nEinstein WORKS_AT Princeton",
  "chunk_graph_contexts": {
    "chunk-uuid": "Einstein INFLUENCED Bohr [evidence: \"Einstein's work shaped quantum theory\"]"
  }
}
```

RAGAS now sees the complete context and scores faithfulness correctly.

---

## Checklist

- [ ] `query_graph_context: str | None` added to `EvalRequest` (default `None`)
- [ ] `chunk_graph_contexts: dict[str, str] | None` added to `EvalRequest` (default `None`)
- [ ] `EvalEngine.evaluate` appends query graph context to `contexts` when present
- [ ] `EvalEngine.evaluate` appends per-chunk graph context to `contexts` when present
- [ ] Existing evaluate calls without graph context still work (backward compatible)
- [ ] Graph-sourced claims are no longer scored as hallucinations
