# OpiKo — Evaluate Module Scope Document

## Overview

The **evaluate** module scores the quality of RAG responses using **RAGAS** framework + a custom citation accuracy metric. It accepts a query, answer, and context chunks — regardless of where generation happened — and produces quality scores. Supports feedback loops to improve retrieval and refinement.

### Contract

```
evaluate: (query, answer, context_chunks, citations) → Score (faithfulness, relevance, precision, recall, hallucination, citation_accuracy)
```

Generation happens externally. Evaluate receives results via API or automatic trigger.

---

## 1. Framework

### 1.1 RAGAS (Primary)

Built-in metrics from RAGAS:

| Metric | What It Measures | Score Range |
|--------|-----------------|-------------|
| **Faithfulness** | Is the answer grounded in the context? | 0.0 — 1.0 |
| **Answer Relevancy** | Does the answer address the question? | 0.0 — 1.0 |
| **Context Precision** | Are the retrieved chunks relevant to the question? | 0.0 — 1.0 |
| **Context Recall** | Does the context contain all needed information? | 0.0 — 1.0 |
| **Hallucination Detection** | Does the answer contain info NOT in context? | 0.0 — 1.0 (0 = no hallucination) |

### 1.2 Custom Metric: Citation Accuracy

Not in RAGAS — implemented by OpiKo:

| Metric | What It Measures | Score Range |
|--------|-----------------|-------------|
| **Citation Accuracy** | Do `[N]` references point to the correct chunks? | 0.0 — 1.0 |

Logic:
1. Parse `[N]` markers from answer
2. For each citation, check if the referenced chunk actually supports the claim
3. Score = correct citations / total citations
4. Uses LLM-as-Judge to verify each citation

---

## 2. Judge LLM

RAGAS and custom metrics use an LLM to evaluate. This "judge" LLM is configurable.

```
OPIKO_EVALUATE_JUDGE_MODEL=gpt-4o           # LiteLLM model string
OPIKO_EVALUATE_JUDGE_PROVIDER=               # auto-detected by LiteLLM from model string
```

Judge model should be a strong model (GPT-4o, Claude Opus) for reliable evaluation. Can differ from the generation model.

Uses LiteLLM for the judge calls — same adapter pattern.

---

## 3. Evaluation Input

Evaluate is **generation-agnostic**. It accepts:

```python
class EvalRequest:
    query_text: str                          # original question
    answer: str                              # LLM-generated response (from any source)
    context_chunks: list[EvalChunk]          # chunks used as context
    citations: list[EvalCitation] | None     # citations in the answer (optional)
    search_log_id: UUID | None               # link to retrieve log (optional)
    refine_log_id: UUID | None               # link to refine log (optional)
    ground_truth: str | None                 # expected answer for recall (optional)
    metadata: dict | None                    # any extra info
```

This can come from:
- OpiKo's own pipeline (retrieve → refine → external generate → evaluate)
- External system sending results via API
- Batch evaluation from logged data

---

## 4. Trigger Modes

### 4.1 API Endpoint (Manual)

```
POST /evaluate/run     — single evaluation
POST /evaluate/batch   — batch evaluation (multiple pairs)
```

External systems or OpiKo's pipeline call these endpoints.

### 4.2 Automatic Mode

When enabled (`OPIKO_EVALUATE_AUTO=true`):
- Listens for new entries in `generation_logs` (or receives webhook/event)
- Automatically evaluates each new generation
- Configurable: evaluate every Nth generation, or sample percentage

---

## 5. Feedback Loop

### 5.1 How It Works

When evaluation scores are below configurable thresholds:

```
Evaluate scores low
    → Determine feedback target:
        - Low context_precision / context_recall → feedback to RETRIEVE (bad chunks retrieved)
        - Low faithfulness / hallucination → feedback to REFINE (bad filtering) or GENERATE (prompt issue)
        - Low answer_relevancy → feedback to GENERATE (prompt issue)
        - Low citation_accuracy → feedback to GENERATE (citation prompt issue)
    → Create Feedback record in PG
    → If auto-retry enabled: re-run the affected pipeline stage
```

### 5.2 Feedback Actions

| Score Problem | Target Module | Action |
|--------------|---------------|--------|
| context_precision < threshold | retrieve | Log: "retrieved chunks not relevant" |
| context_recall < threshold | retrieve | Log: "missing relevant chunks" |
| faithfulness < threshold | refine / generate | Log: "answer not grounded in context" |
| hallucination > threshold | refine / generate | Log: "hallucinated content detected" |
| answer_relevancy < threshold | generate | Log: "answer doesn't address question" |
| citation_accuracy < threshold | generate | Log: "citations incorrect" |

### 5.3 Feedback Configuration

```
OPIKO_EVALUATE_FEEDBACK_ENABLED=true
OPIKO_EVALUATE_FAITHFULNESS_THRESHOLD=0.7
OPIKO_EVALUATE_RELEVANCY_THRESHOLD=0.7
OPIKO_EVALUATE_PRECISION_THRESHOLD=0.6
OPIKO_EVALUATE_RECALL_THRESHOLD=0.6
OPIKO_EVALUATE_HALLUCINATION_THRESHOLD=0.3    # alert if > this
OPIKO_EVALUATE_CITATION_THRESHOLD=0.7
OPIKO_EVALUATE_AUTO_RETRY=false               # auto re-run pipeline on low scores
```

---

## 6. Models

`src/opiko/evaluate/models.py`:

```python
class EvalChunk:
    chunk_id: UUID
    content: str
    source: str
    page_number: int | None

class EvalCitation:
    index: int
    chunk_id: UUID
    source: str
    quote: str

class EvalRequest:
    query_text: str
    answer: str
    context_chunks: list[EvalChunk]
    citations: list[EvalCitation] | None = None
    search_log_id: UUID | None = None
    refine_log_id: UUID | None = None
    ground_truth: str | None = None
    metadata: dict | None = None

class MetricScore:
    name: str                                # "faithfulness", "answer_relevancy", etc.
    score: float                             # 0.0 — 1.0
    reason: str | None = None                # LLM explanation for the score

class EvalResult:
    id: UUID
    query_text: str
    faithfulness: float
    answer_relevancy: float
    context_precision: float
    context_recall: float
    hallucination: float
    citation_accuracy: float
    overall_score: float                     # weighted average
    metrics: list[MetricScore]               # detailed breakdown
    feedback_target: str | None              # "retrieve" | "refine" | "generate" | None
    feedback_reason: str | None
    needs_retry: bool
    judge_model: str
    latency_ms: float
    created_at: datetime

class BatchEvalRequest:
    items: list[EvalRequest]

class BatchEvalResult:
    results: list[EvalResult]
    summary: EvalSummary

class EvalSummary:
    total: int
    avg_faithfulness: float
    avg_answer_relevancy: float
    avg_context_precision: float
    avg_context_recall: float
    avg_hallucination: float
    avg_citation_accuracy: float
    avg_overall: float
    below_threshold_count: int
```

---

## 7. Evaluation Logging (PG)

#### Table: `eval_logs`

| Column | Type | Notes |
|--------|------|-------|
| `id` | UUID | PK |
| `query_text` | TEXT | |
| `answer` | TEXT | |
| `search_log_id` | UUID | FK → search_logs (optional) |
| `refine_log_id` | UUID | FK → refine_logs (optional) |
| `faithfulness` | FLOAT | |
| `answer_relevancy` | FLOAT | |
| `context_precision` | FLOAT | |
| `context_recall` | FLOAT | |
| `hallucination` | FLOAT | |
| `citation_accuracy` | FLOAT | |
| `overall_score` | FLOAT | Weighted average |
| `metrics_detail` | JSONB | Full metric breakdown with reasons |
| `feedback_target` | VARCHAR(50) | retrieve / refine / generate / null |
| `feedback_reason` | TEXT | |
| `needs_retry` | BOOLEAN | |
| `judge_model` | VARCHAR(100) | |
| `ground_truth` | TEXT | Optional |
| `latency_ms` | FLOAT | |
| `metadata` | JSONB | |
| `created_at` | TIMESTAMPTZ | |

Indexes: `created_at`, `search_log_id`, `refine_log_id`, `overall_score`, `feedback_target`

---

## 8. Configuration

```
# Judge
OPIKO_EVALUATE_JUDGE_MODEL=gpt-4o
OPIKO_EVALUATE_MAX_TOKENS=1024
OPIKO_EVALUATE_TEMPERATURE=0.0

# Auto mode
OPIKO_EVALUATE_AUTO=false
OPIKO_EVALUATE_AUTO_SAMPLE_RATE=1.0          # evaluate 100% of generations (0.1 = 10%)

# Feedback thresholds
OPIKO_EVALUATE_FEEDBACK_ENABLED=true
OPIKO_EVALUATE_FAITHFULNESS_THRESHOLD=0.7
OPIKO_EVALUATE_RELEVANCY_THRESHOLD=0.7
OPIKO_EVALUATE_PRECISION_THRESHOLD=0.6
OPIKO_EVALUATE_RECALL_THRESHOLD=0.6
OPIKO_EVALUATE_HALLUCINATION_THRESHOLD=0.3
OPIKO_EVALUATE_CITATION_THRESHOLD=0.7
OPIKO_EVALUATE_AUTO_RETRY=false

# Metric weights for overall score
OPIKO_EVALUATE_WEIGHT_FAITHFULNESS=0.25
OPIKO_EVALUATE_WEIGHT_RELEVANCY=0.20
OPIKO_EVALUATE_WEIGHT_PRECISION=0.15
OPIKO_EVALUATE_WEIGHT_RECALL=0.15
OPIKO_EVALUATE_WEIGHT_HALLUCINATION=0.15
OPIKO_EVALUATE_WEIGHT_CITATION=0.10
```

---

## 9. Project Layout

```
src/opiko/evaluate/
├── __init__.py
├── models.py              # EvalRequest, EvalResult, EvalSummary, MetricScore, etc.
├── engine.py              # EvalEngine — orchestrates all metrics
├── metrics/
│   ├── __init__.py
│   ├── ragas_adapter.py   # Wraps RAGAS metrics (faithfulness, relevancy, precision, recall)
│   ├── hallucination.py   # RAGAS hallucination or custom
│   └── citation.py        # Custom citation accuracy metric (LLM-as-Judge)
├── feedback.py            # FeedbackAnalyzer — determines target + action from scores
├── judge.py               # JudgeLLM — LiteLLM adapter for judge calls
├── logger.py              # EvalLogger → eval_logs PG table
├── repository.py          # PgEvalLogRepo
└── auto.py                # AutoEvaluator — watches for new generations, triggers eval
```

```
src/opiko/api/routers/
├── ...existing...
└── evaluate.py            # POST /evaluate/run, POST /evaluate/batch, GET /evaluate/history
```

---

## 10. CLI Commands

```
opiko evaluate run --query "..." --answer "..." --context-file chunks.json
    # Single evaluation from CLI

opiko evaluate batch --input eval_data.jsonl
    # Batch evaluate from JSONL file

opiko evaluate history [--limit 20]
    # Recent evaluation logs

opiko evaluate summary [--days 7]
    # Aggregate stats over time period

opiko evaluate feedback [--limit 20]
    # Show recent feedback actions
```

---

## 11. API Endpoints

| Method | Path | Description |
|--------|------|-------------|
| `POST` | `/evaluate/run` | Single evaluation (body: EvalRequest) |
| `POST` | `/evaluate/batch` | Batch evaluation (body: BatchEvalRequest) |
| `GET` | `/evaluate/history` | Recent eval logs (pagination) |
| `GET` | `/evaluate/history/{id}` | Single eval detail |
| `GET` | `/evaluate/summary` | Aggregate stats (query: days) |
| `GET` | `/evaluate/feedback` | Recent feedback actions |

---

## 12. Observability

```
evaluate.engine
├── evaluate.ragas.faithfulness
├── evaluate.ragas.answer_relevancy
├── evaluate.ragas.context_precision
├── evaluate.ragas.context_recall
├── evaluate.ragas.hallucination
├── evaluate.custom.citation_accuracy
├── evaluate.feedback_analyze
└── evaluate.log
```

---

## 13. Key Dependencies (New)

| Package | Purpose |
|---------|---------|
| `ragas` | RAG evaluation metrics |
| `litellm` | Judge LLM calls (already in project) |

---

## 14. Acceptance Criteria

- [ ] RAGAS faithfulness metric works
- [ ] RAGAS answer_relevancy metric works
- [ ] RAGAS context_precision metric works
- [ ] RAGAS context_recall metric works
- [ ] RAGAS hallucination detection works
- [ ] Custom citation accuracy metric works
- [ ] Overall weighted score calculated correctly
- [ ] Judge LLM configurable (default GPT-4o)
- [ ] Single evaluation via API: `POST /evaluate/run`
- [ ] Batch evaluation via API: `POST /evaluate/batch`
- [ ] Auto-evaluate mode triggers on new generations
- [ ] Feedback loop: low scores → correct feedback_target identified
- [ ] Eval logs in PG `eval_logs` table with all scores
- [ ] CLI `opiko evaluate run` works
- [ ] CLI `opiko evaluate batch` works
- [ ] CLI `opiko evaluate summary` shows aggregate stats
- [ ] OTel spans per metric
- [ ] Alembic migration for `eval_logs` table

---

## 15. Out of Scope

- Auto-retry pipeline on low scores (config ready, implementation deferred)
- Human-in-the-loop evaluation
- A/B testing between different RAG configurations
- Pre-retrieve module (separate scope)
- Route module (shelved)
