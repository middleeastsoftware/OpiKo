# OpiKo Frontend + Pipeline-Trace Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. For frontend component code, use the `frontend-design` skill at build time rather than pre-writing every component here.

**Goal:** Build a developer-console web app for OpiKo whose centerpiece is a per-query **pipeline step inspector** ("see what each module did"), plus an admin console and a client-generated Chat — backed by a new backend **pipeline-run trace** captured over the *existing* `route→pre_retrieve→retrieve→refine` flow.

**Architecture:** OpiKo stays a retrieval/context service. A new backend `pipeline` module wraps the already-orchestrated `route→pre_retrieve→retrieve→refine` flow and records a **PipelineRun trace** (distinct typed model per stage; PG header + Mongo payload). The React SPA renders that trace as an inspector, does **generation client-side** (user's key in the browser, streamed), and scores answers via the existing `/evaluate/run`.

**Tech Stack:** Backend — Python 3.13, FastAPI, SQLAlchemy 2.0 async, Motor, Alembic, Pydantic v2, pytest. Frontend — React + Vite + TypeScript, Tailwind + shadcn/ui, TanStack Query, `openapi-typescript` + `openapi-fetch`, React Router, Zustand, Vitest.

---

## Decisions (from brainstorming, locked)

| Area | Decision |
|------|----------|
| Product | Full app: **step inspector** (centerpiece) + admin + Chat |
| Framework | React + Vite SPA + TypeScript (direct to FastAPI `:4321`) |
| UI | Tailwind + shadcn/ui |
| Data layer | TanStack Query + types generated from `/openapi.json` |
| Auth | None (local dev) |
| Look | Developer-console (Linear/Vercel), light+dark, mono for technical values |
| Observability | Per-query **step inspector** ("what each module did"), not monitoring |
| Trace capture | Backend `PipelineRunner` over the existing flow; runs **saved** (history + compare) |
| Trace model | **Distinct model per stage**; **PG header + Mongo payload** split; refine records **drop-reasons** |
| Generation | **Client-side** (excluded from backend). Chat generates in-browser; evaluate via existing `/evaluate/run` |
| Client LLM | User-entered key in browser localStorage; direct, streamed LLM calls |

**Pipeline stages traced by backend:** `route → pre_retrieve → retrieve → refine`. The `generate` step is appended **client-side** to the trace view (and optionally persisted back onto the run).

---

## Conventions for the executor

- Backend follows TDD: write failing test → run (fail) → minimal code → run (pass) → commit. Reference `superpowers:test-driven-development`.
- Run backend tests: `uv run pytest <path> -q -o addopts=""` (the `addopts=""` skips the 65% coverage gate while iterating).
- Pydantic v2 frozen models in `models.py`; SQLAlchemy ORM in `db/pg_models.py`; repos extend `PgRepoBase`.
- Frozen models, type hints everywhere (`uv run mypy src/`), `uv run ruff check`.
- **Do not** commit unless the user asks (their standing preference). Group commits logically when they do.
- Frontend lives in a new top-level `frontend/` dir; backend untouched by frontend tasks.

---

# PHASE 0 — Backend: pipeline-run trace

Foundation. The inspector can only show what the backend emits.

### Task 0.1: Trace domain models

**Files:**
- Create: `src/opiko/pipeline/__init__.py`
- Create: `src/opiko/pipeline/models.py`
- Test: `tests/unit/pipeline/__init__.py`, `tests/unit/pipeline/test_models.py`

**Step 1 — Write failing test** (`tests/unit/pipeline/test_models.py`):

```python
import uuid
from datetime import UTC, datetime

from opiko.pipeline.models import (
    PipelineRun, RouteStage, RefineStage, DroppedChunk,
    RankedChunkTrace, RunStatus, StageStatus,
)


def test_route_stage_has_fixed_discriminator():
    s = RouteStage(status=StageStatus.ok, latency_ms=1.0, summary="vector",
                   strategy="vector", confidence=0.9)
    assert s.stage == "route"
    assert s.strategy == "vector"


def test_refine_stage_records_dropped_with_reasons():
    cid = uuid.uuid4()
    s = RefineStage(status=StageStatus.ok, latency_ms=2.0, summary="5->3",
                    steps_applied=["dedup", "rerank"],
                    ranked=[RankedChunkTrace(chunk_id=cid, original_score=0.5,
                                             rerank_score=0.9, rank=1)],
                    dropped=[DroppedChunk(chunk_id=uuid.uuid4(), reason="dedup")])
    assert s.dropped[0].reason == "dedup"


def test_pipeline_run_holds_heterogeneous_stages():
    run = PipelineRun(query="q", status=RunStatus.completed,
                      created_at=datetime.now(UTC), total_latency_ms=10.0,
                      config={"top_k": 5},
                      stages=[RouteStage(status=StageStatus.ok, latency_ms=1.0,
                                         summary="vector", strategy="vector")])
    assert run.stages[0].stage == "route"
    assert run.status == "completed"
```

**Step 2 — Run, expect fail** (`ModuleNotFoundError: opiko.pipeline.models`):
`uv run pytest tests/unit/pipeline/test_models.py -q -o addopts=""`

**Step 3 — Implement** `src/opiko/pipeline/models.py` — distinct stage models sharing `StageTraceBase`, plus `PipelineRun`. Stage discriminator via `Literal[...]` defaults:

```python
from __future__ import annotations
import uuid
from datetime import datetime
from enum import Enum
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field


class StageStatus(str, Enum):
    ok = "ok"; skipped = "skipped"; failed = "failed"


class StageTraceBase(BaseModel):
    model_config = ConfigDict(frozen=True)
    status: StageStatus
    latency_ms: float
    summary: str
    error: str | None = None


class RouteStage(StageTraceBase):
    stage: Literal["route"] = "route"
    strategy: str | None = None
    confidence: float | None = None
    collection: str | None = None
    reasoning: str | None = None


class PreRetrieveStage(StageTraceBase):
    stage: Literal["pre_retrieve"] = "pre_retrieve"
    original_query: str = ""
    transformed_queries: list[str] = Field(default_factory=list)
    technique: str | None = None
    multi_query_count: int = 1
    rrf_used: bool = False


class RetrieveHit(BaseModel):
    model_config = ConfigDict(frozen=True)
    chunk_id: uuid.UUID
    document_id: uuid.UUID
    score: float
    preview: str
    source: str
    chunk_index: int


class RetrieveStage(StageTraceBase):
    stage: Literal["retrieve"] = "retrieve"
    top_k: int = 0
    score_threshold: float = 0.0
    filters: dict | None = None
    hits: list[RetrieveHit] = Field(default_factory=list)
    embedding_model: str = ""
    short_circuited: bool = False


class DroppedChunk(BaseModel):
    model_config = ConfigDict(frozen=True)
    chunk_id: uuid.UUID
    reason: str  # dedup | min_length | score | top_n


class RankedChunkTrace(BaseModel):
    model_config = ConfigDict(frozen=True)
    chunk_id: uuid.UUID
    original_score: float
    rerank_score: float | None = None
    rank: int


class RefineStage(StageTraceBase):
    stage: Literal["refine"] = "refine"
    steps_applied: list[str] = Field(default_factory=list)
    ranked: list[RankedChunkTrace] = Field(default_factory=list)
    dropped: list[DroppedChunk] = Field(default_factory=list)
    rerank_provider: str | None = None


Stage = RouteStage | PreRetrieveStage | RetrieveStage | RefineStage


class RunStatus(str, Enum):
    running = "running"; completed = "completed"
    failed = "failed"; partial = "partial"


class PipelineRun(BaseModel):
    model_config = ConfigDict(frozen=True)
    id: uuid.UUID = Field(default_factory=uuid.uuid4)
    query: str
    collection: str | None = None
    status: RunStatus
    created_at: datetime
    completed_at: datetime | None = None
    total_latency_ms: float
    config: dict = Field(default_factory=dict)
    stages: list[Stage] = Field(default_factory=list)
    search_log_id: uuid.UUID | None = None
    refine_log_id: uuid.UUID | None = None
```

**Step 4 — Run, expect pass.** **Step 5 — Commit:** `feat(pipeline): add trace domain models`.

---

### Task 0.2: Refine records drop-reasons

The one engine change. Each filter must report what it removed + why.

**Files:**
- Modify: `src/opiko/refine/filters/dedup.py`, `src/opiko/refine/filters/quality.py`
- Modify: `src/opiko/refine/models.py` (add `dropped: list[(chunk_id, reason)]` to `RefineResult`)
- Modify: `src/opiko/refine/pipeline.py` (aggregate dropped from each step + top_n cut)
- Test: `tests/unit/refine/test_drop_reasons.py`

**Step 1 — Failing test:** assert that after dedup of two near-identical chunks + a too-short chunk + a top_n=1 cut, `RefineResult.dropped` contains entries with reasons `{"dedup","min_length","top_n"}`. (Build inputs via existing `make_enriched_result` fixture.)

**Steps 2–5:** TDD each filter to return `(survivors, dropped)`; thread through `RefinePipeline.refine`; aggregate into `RefineResult.dropped`. Keep `ranked_chunks` behaviour identical (only *add* data). Commit: `feat(refine): record per-chunk drop reasons`.

> Note: `RefineConfig`/existing tests must stay green — additive only.

---

### Task 0.3: PG `pipeline_runs` table + migration

**Files:**
- Create: `src/opiko/pipeline/db/__init__.py`, `src/opiko/pipeline/db/pg_models.py` (`PipelineRunModel`: id, query, collection, status, created_at, completed_at, total_latency_ms, config JSONB, search_log_id, refine_log_id)
- Create: Alembic migration `alembic/versions/<rev>_add_pipeline_runs.py` (linear chain off current head `l3m4n5o6p7q8`)
- Test: `tests/integration/pipeline/test_pg_run_repo.py`

**Steps:** Define ORM → `uv run alembic revision --autogenerate -m "add pipeline_runs"` → review/trim the migration → `uv run alembic upgrade head` → integration test inserts+reads a run header via a new `PgPipelineRunRepo` (extends `PgRepoBase`). Commit: `feat(pipeline): pipeline_runs table + repo`.

---

### Task 0.4: Mongo `pipeline_traces` payload store

**Files:**
- Create: `src/opiko/pipeline/repositories/mongo_trace.py` (`MongoTraceRepo`: `upsert(run_id, stages)`, `get(run_id)`); index on `run_id` (unique)
- Modify: `src/opiko/ingest/db/mongo_client.py` (add index setup for `pipeline_traces`)
- Test: `tests/integration/pipeline/test_mongo_trace_repo.py`

**Steps:** TDD upsert/get round-trip of the full stage payload list (serialize stage models with `model_dump(mode="json")`). Commit: `feat(pipeline): mongo trace payload store`.

---

### Task 0.5: `PipelineRunner` — wrap the existing flow + capture stages

The core. Reuse existing engines via the same construction `/retrieve/search` uses (router, pre_retrieve pipeline, search engine, refine pipeline). Execute each stage, time it, build the typed stage model, assemble a `PipelineRun`.

**Files:**
- Create: `src/opiko/pipeline/runner.py` (`PipelineRunner.run(query, config) -> PipelineRun`)
- Create: `src/opiko/pipeline/factory.py` (build a runner from `ConnectionManager` + settings, mirroring `cli.py`/`deps.py` wiring)
- Test: `tests/unit/pipeline/test_runner.py` (mock router/pre_retrieve/engine/refine with `AsyncMock`; assert the run has 4 stages in order, statuses, summaries, and that a failing stage → `status=failed` but the run continues/total captured)

**Steps:** TDD the orchestration with mocked stage collaborators (no real stores). Map each collaborator's output into its stage model:
- route → `RouteStage` from `RouteDecision`
- pre_retrieve → `PreRetrieveStage` from `TransformResult`
- retrieve → `RetrieveStage` from `SearchResponse` (hits = results; `short_circuited` when 0)
- refine → `RefineStage` from `RefineResult` (incl. `dropped` from Task 0.2)

Persist via Task 0.3/0.4 repos in the factory-built runner. Commit: `feat(pipeline): PipelineRunner over existing route→refine flow`.

---

### Task 0.6: API — run + history + detail

**Files:**
- Create: `src/opiko/api/routers/pipeline.py`
- Create: response schemas in `src/opiko/api/schemas.py` (or reuse `PipelineRun` directly — it's already a Pydantic model → appears in OpenAPI)
- Modify: `src/opiko/api/app.py` (include router under `/pipeline`)
- Modify: `src/opiko/api/deps.py` (add `get_pipeline_runner`)
- Test: `tests/unit/api/test_pipeline_router.py` (TestClient + `dependency_overrides`)

**Endpoints:**
- `POST /pipeline/run` `{query, collection?, top_k?, score_threshold?, rerank_enabled?}` → `PipelineRun`
- `GET /pipeline/runs?limit=&offset=` → paginated run headers
- `GET /pipeline/runs/{id}` → full run (header + stages from Mongo)
- `POST /pipeline/runs/{id}/generation` `{prompt, answer, citations[], model, eval?}` → attach the **client-side** generate record (+ optional eval scores) to a saved run

**Steps:** TDD each route with an overridden runner/repo. Commit: `feat(api): pipeline run + history endpoints`.

---

### Task 0.7: (Optional) SSE streaming for live stage updates

Only if the non-streaming run feels slow in the UI. Add `POST /pipeline/run/stream` returning `text/event-stream` emitting `stage_started` / `stage_completed` / `run_completed`. Defer until after Phase 1 proves the need.

---

# PHASE 1 — Frontend: shell + inspector + admin

> Use the `frontend-design` skill to generate component code with the developer-console aesthetic (Linear/Vercel; light+dark; mono for IDs/scores). Tasks below are scaffolding + integration; visual polish is per-component at build time.

### Task 1.1: Scaffold the SPA
- `npm create vite@latest frontend -- --template react-ts`
- Install: `@tanstack/react-query react-router-dom zustand openapi-fetch`; dev: `openapi-typescript tailwindcss postcss autoprefixer vitest @testing-library/react`
- Configure Vite dev proxy `/api → http://localhost:4321`.
- Acceptance: `npm run dev` serves a blank app; `/api/health` proxies 200.
- Commit: `chore(frontend): scaffold vite react-ts app`.

### Task 1.2: Tailwind + shadcn/ui + theme
- Init Tailwind; install shadcn/ui; add base tokens (neutral palette + one accent), light/dark via `class` strategy, a `ThemeProvider` + toggle, and a mono font for technical values.
- Acceptance: a shadcn `Button` renders in both themes.
- Commit: `chore(frontend): tailwind + shadcn/ui + theming`.

### Task 1.3: Typed API client
- Script `gen:api`: `openapi-typescript http://localhost:4321/openapi.json -o src/api/schema.d.ts`.
- Create `src/api/client.ts` (openapi-fetch typed client, base `/api`) + a `QueryClientProvider`.
- Acceptance: a `useHealth()` TanStack hook renders the tri-store status.
- Commit: `feat(frontend): typed API client + tanstack query`.

### Task 1.4: App shell
- Sidebar (Run, History, Chat, Documents, Jobs, Settings), top bar (theme toggle + live **health pill** from `/health`), React Router routes.
- Acceptance: nav switches routes; health pill reflects 200/503.
- Commit: `feat(frontend): app shell + nav + health pill`.

### Task 1.5: Run page — the step inspector (centerpiece)
- Query form (text, collection, top_k, score_threshold, rerank toggle) → `POST /pipeline/run`.
- Render the `PipelineRun` as a **vertical column of stage cards** (route, pre_retrieve, retrieve, refine). Collapsed = `summary` + status + latency; expanded = stage-specific panel:
  - route: strategy/confidence/reasoning
  - pre_retrieve: original → transformed queries
  - retrieve: hits table (score, source, preview)
  - refine: ranked list (orig→rerank score) **+ dropped list with reasons**
- Acceptance: running a real query against the dev backend shows 4 populated stage cards.
- Commit: `feat(frontend): run page step inspector`.

### Task 1.6: History + compare
- `/runs` list (from `GET /pipeline/runs`); open one → reuse the inspector; select two → side-by-side compare (diff config + per-stage outputs).
- Commit: `feat(frontend): run history + compare`.

### Task 1.7: Admin pages
- **Documents** (`/ingest/documents`, detail + chunks; ingest/embed/enrich/reset actions), **Jobs** (`/ingest/jobs`, detail+errors, retry), **Settings** (read-only `/settings` + provider status + credentials CRUD).
- Commit per page: `feat(frontend): documents page`, etc.

---

# PHASE 2 — Chat (client-side generation) + evaluate

### Task 2.1: Client LLM module
- `src/llm/` — provider adapters (OpenAI/Anthropic) using `fetch` with streaming; key read from a Zustand store persisted to `localStorage`.
- Acceptance: a unit test (Vitest, mocked fetch) streams tokens from a fake SSE body.
- Commit: `feat(frontend): client-side llm streaming module`.

### Task 2.2: Settings — client LLM key
- Settings panel to enter/store provider + key (localStorage), with a "test" button.
- Commit: `feat(frontend): client llm settings`.

### Task 2.3: Chat page
- Ask → `POST /pipeline/run` for context → assemble prompt from refined chunks → client LLM streams a `[n]`-cited answer → render with citation chips that deep-link to the run's retrieve/refine chunks → "view trace" opens the run in the inspector → optionally `POST /pipeline/runs/{id}/generation` to persist the answer.
- Commit: `feat(frontend): chat with client-side generation`.

### Task 2.4: Evaluate integration
- From a chat answer, "Evaluate" → `POST /evaluate/run` with `{query, answer, context}` → show RAGAS + citation scores inline; attach to the run.
- Commit: `feat(frontend): client-triggered evaluation`.

---

## Done criteria
- P0: `POST /pipeline/run` returns a 4-stage trace persisted across PG+Mongo; refine shows drop-reasons; all backend tests green, mypy + ruff clean.
- P1: inspector renders real runs; history + compare work; admin pages functional.
- P2: chat generates client-side with citations; evaluate scores attach to runs.
