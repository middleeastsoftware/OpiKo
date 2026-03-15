# Analysis Recommendations Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Implement all high-priority and medium-priority recommendations from the codebase analysis report.

**Architecture:** Add a custom exception hierarchy used throughout the ingest module, retry logic for transient API failures in EmbedJob, docstrings on all ABC abstract methods, Dockerfile security hardening, CI/CD pipeline, ruff violation fixes, and pytest coverage threshold.

**Tech Stack:** Python 3.13, tenacity (retry), pytest-cov, GitHub Actions, Docker

---

### Task 1: Custom Exception Hierarchy

**Files:**
- Create: `src/opiko/shared/exceptions.py`
- Test: `tests/unit/test_exceptions.py`

**Step 1: Write the failing test**

```python
"""Tests for the custom exception hierarchy."""

from __future__ import annotations

from opiko.shared.exceptions import (
    ChunkerError,
    EmbedderError,
    LoaderError,
    OpikoError,
    StoreError,
)


def test_opiko_error_is_exception() -> None:
    assert issubclass(OpikoError, Exception)


def test_loader_error_is_opiko_error() -> None:
    assert issubclass(LoaderError, OpikoError)


def test_chunker_error_is_opiko_error() -> None:
    assert issubclass(ChunkerError, OpikoError)


def test_embedder_error_is_opiko_error() -> None:
    assert issubclass(EmbedderError, OpikoError)


def test_store_error_is_opiko_error() -> None:
    assert issubclass(StoreError, OpikoError)


def test_opiko_error_message() -> None:
    err = OpikoError("something broke")
    assert str(err) == "something broke"


def test_loader_error_message() -> None:
    err = LoaderError("cannot load PDF")
    assert str(err) == "cannot load PDF"


def test_store_error_catches_as_opiko_error() -> None:
    try:
        raise StoreError("pg down")
    except OpikoError as exc:
        assert str(exc) == "pg down"
```

**Step 2: Run test to verify it fails**

Run: `uv run pytest tests/unit/test_exceptions.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'opiko.shared.exceptions'`

**Step 3: Write minimal implementation**

```python
"""Custom exception hierarchy for OpiKo."""


class OpikoError(Exception):
    """Base exception for all OpiKo errors."""


class LoaderError(OpikoError):
    """Raised when document loading fails."""


class ChunkerError(OpikoError):
    """Raised when chunking fails."""


class EmbedderError(OpikoError):
    """Raised when embedding fails."""


class StoreError(OpikoError):
    """Raised when a store operation fails."""
```

**Step 4: Run test to verify it passes**

Run: `uv run pytest tests/unit/test_exceptions.py -v`
Expected: PASS — all 7 tests green

**Step 5: Commit**

```bash
git add src/opiko/shared/exceptions.py tests/unit/test_exceptions.py
git commit -m "feat: add custom exception hierarchy in shared/exceptions.py"
```

---

### Task 2: Wire Exceptions into Loaders

**Files:**
- Modify: `src/opiko/ingest/loaders/registry.py` (line 23-24)
- Modify: `src/opiko/ingest/loaders/pdf.py`
- Modify: `src/opiko/ingest/loaders/docx.py`
- Modify: `src/opiko/ingest/loaders/markdown.py`
- Modify: `src/opiko/ingest/loaders/url.py`
- Modify: `src/opiko/ingest/loaders/cloud.py`

**Step 1: Update LoaderRegistry to raise LoaderError**

In `src/opiko/ingest/loaders/registry.py`, change:
```python
msg = f"No loader supports source: {source}"
raise ValueError(msg)
```
to:
```python
from opiko.shared.exceptions import LoaderError
# ...
msg = f"No loader supports source: {source}"
raise LoaderError(msg)
```

**Step 2: Wrap loader implementations**

In each concrete loader (`pdf.py`, `docx.py`, `markdown.py`, `url.py`, `cloud.py`), wrap the `load()` body in a try/except that converts unexpected exceptions to `LoaderError`:

Example pattern (adapt per loader — only wrap the external library call, not the whole method):
```python
from opiko.shared.exceptions import LoaderError

# In load():
try:
    # existing file reading / parsing code
except LoaderError:
    raise
except Exception as exc:
    raise LoaderError(f"Failed to load {source}: {exc}") from exc
```

**Step 3: Update tests that assert ValueError → LoaderError**

In `tests/unit/ingest/test_loaders.py`, update the test that checks for `ValueError` when no loader matches:
```python
from opiko.shared.exceptions import LoaderError

# Change:  pytest.raises(ValueError)
# To:      pytest.raises(LoaderError)
```

**Step 4: Run tests**

Run: `uv run pytest tests/unit/ingest/test_loaders.py -v`
Expected: PASS

**Step 5: Run mypy**

Run: `uv run mypy src/opiko/ingest/loaders/`
Expected: Success

**Step 6: Commit**

```bash
git add src/opiko/ingest/loaders/ src/opiko/shared/exceptions.py tests/unit/ingest/test_loaders.py
git commit -m "refactor: use LoaderError in loaders and registry"
```

---

### Task 3: Wire Exceptions into Embeddings and Chunking

**Files:**
- Modify: `src/opiko/ingest/embeddings/factory.py` (lines 33-39, 54-61, 83-84)
- Modify: `src/opiko/ingest/embeddings/openai.py`
- Modify: `src/opiko/ingest/embeddings/cohere.py`
- Modify: `src/opiko/ingest/embeddings/local.py`
- Modify: `src/opiko/ingest/chunking/chonkie_adapter.py`

**Step 1: Update embeddings factory to raise EmbedderError**

In `src/opiko/ingest/embeddings/factory.py`, replace all 3 `ValueError` raises with `EmbedderError`:
```python
from opiko.shared.exceptions import EmbedderError

# Change: raise ValueError(msg)
# To:     raise EmbedderError(msg)
```

**Step 2: Wrap embedder implementations**

In `openai.py`, `cohere.py`, `local.py`, wrap the `embed()` body:
```python
from opiko.shared.exceptions import EmbedderError

async def embed(self, texts: list[str]) -> list[list[float]]:
    try:
        # existing embedding code
    except EmbedderError:
        raise
    except Exception as exc:
        raise EmbedderError(f"Embedding failed: {exc}") from exc
```

**Step 3: Wrap chunker adapter**

In `src/opiko/ingest/chunking/chonkie_adapter.py`, wrap the `chunk()` body:
```python
from opiko.shared.exceptions import ChunkerError

async def chunk(self, doc: Document) -> list[Chunk]:
    try:
        # existing chunking code
    except ChunkerError:
        raise
    except Exception as exc:
        raise ChunkerError(f"Chunking failed: {exc}") from exc
```

**Step 4: Update embedding tests**

In `tests/unit/ingest/test_embeddings.py`, update assertions:
```python
from opiko.shared.exceptions import EmbedderError

# Change: pytest.raises(ValueError)
# To:     pytest.raises(EmbedderError)
```

**Step 5: Run tests**

Run: `uv run pytest tests/unit/ingest/test_embeddings.py tests/unit/ingest/test_chunking.py -v`
Expected: PASS

**Step 6: Run mypy**

Run: `uv run mypy src/opiko/ingest/embeddings/ src/opiko/ingest/chunking/`
Expected: Success

**Step 7: Commit**

```bash
git add src/opiko/ingest/embeddings/ src/opiko/ingest/chunking/ tests/unit/ingest/test_embeddings.py
git commit -m "refactor: use EmbedderError and ChunkerError in providers"
```

---

### Task 4: Wire StoreError into Repositories

**Files:**
- Modify: `src/opiko/ingest/coordinator.py`
- Modify: `src/opiko/ingest/repositories/vector_store.py`

**Step 1: Update coordinator to raise StoreError**

In `src/opiko/ingest/coordinator.py`, wrap the `write_document` exception handler:
```python
from opiko.shared.exceptions import StoreError

# In write_document, change:
except Exception:
    await session.rollback()
    ...
    raise
# To:
except StoreError:
    await session.rollback()
    with contextlib.suppress(Exception):
        await self._metadata_repo.delete(doc.id)
    raise
except Exception as exc:
    await session.rollback()
    with contextlib.suppress(Exception):
        await self._metadata_repo.delete(doc.id)
    raise StoreError(f"Failed to write document {doc.id}: {exc}") from exc
```

**Step 2: Wrap QdrantVectorStore methods**

In `src/opiko/ingest/repositories/vector_store.py`, wrap `upsert` and `search`:
```python
from opiko.shared.exceptions import StoreError

# Wrap upsert:
async def upsert(self, chunks, collection_name):
    try:
        # existing code
    except StoreError:
        raise
    except Exception as exc:
        raise StoreError(f"Vector upsert failed: {exc}") from exc
```

**Step 3: Update coordinator tests**

In `tests/unit/ingest/test_coordinator.py`, update exception assertions to use `StoreError` where applicable.

**Step 4: Run tests**

Run: `uv run pytest tests/unit/ingest/test_coordinator.py -v`
Expected: PASS

**Step 5: Commit**

```bash
git add src/opiko/ingest/coordinator.py src/opiko/ingest/repositories/vector_store.py tests/unit/ingest/test_coordinator.py
git commit -m "refactor: use StoreError in coordinator and vector store"
```

---

### Task 5: Add Retry Logic to EmbedJob

**Files:**
- Modify: `pyproject.toml` (add `tenacity` dependency)
- Modify: `src/opiko/ingest/jobs/embed_job.py`
- Modify: `tests/unit/ingest/test_embed_job.py`

**Step 1: Add tenacity dependency**

In `pyproject.toml`, add to `dependencies`:
```
"tenacity>=8.2",
```

Then run: `uv lock`

**Step 2: Write the failing test for retry**

Add to `tests/unit/ingest/test_embed_job.py`:
```python
async def test_process_batch_retries_on_transient_failure(
    embed_job, mock_embedder, mock_chunk_repo, mock_vector_store
):
    """EmbedJob retries on transient errors, then succeeds."""
    chunks = [_make_chunk()]
    mock_chunk_repo.get_pending_embedding.side_effect = [chunks, []]

    # Fail twice, succeed on third attempt
    mock_embedder.embed.side_effect = [
        RuntimeError("rate limited"),
        RuntimeError("timeout"),
        [[0.1] * 3],
    ]

    total = await embed_job.run()
    assert total == 1
    assert mock_embedder.embed.call_count == 3


async def test_process_batch_raises_after_max_retries(
    embed_job, mock_embedder, mock_chunk_repo, mock_vector_store
):
    """EmbedJob raises after exhausting retries."""
    chunks = [_make_chunk()]
    mock_chunk_repo.get_pending_embedding.side_effect = [chunks, []]

    mock_embedder.embed.side_effect = RuntimeError("always fails")

    with pytest.raises(RuntimeError, match="always fails"):
        await embed_job.run()
```

**Step 3: Run test to verify it fails**

Run: `uv run pytest tests/unit/ingest/test_embed_job.py::test_process_batch_retries_on_transient_failure -v`
Expected: FAIL — currently no retry, first RuntimeError propagates

**Step 4: Implement retry in EmbedJob._process_batch**

In `src/opiko/ingest/jobs/embed_job.py`, wrap the embed call with tenacity:
```python
from tenacity import retry, stop_after_attempt, wait_exponential_jitter, retry_if_exception_type

# Add a retryable embed helper inside _process_batch or as a method:
@retry(
    stop=stop_after_attempt(3),
    wait=wait_exponential_jitter(initial=1, max=10, jitter=2),
    retry=retry_if_exception_type(Exception),
    reraise=True,
)
async def _embed_with_retry(self, texts: list[str]) -> list[list[float]]:
    return await self._embedder.embed(texts)
```

Then in `_process_batch`, change:
```python
vectors = await self._embedder.embed(texts)
```
to:
```python
vectors = await self._embed_with_retry(texts)
```

**Step 5: Run test to verify it passes**

Run: `uv run pytest tests/unit/ingest/test_embed_job.py -v`
Expected: PASS

**Step 6: Run mypy**

Run: `uv run mypy src/opiko/ingest/jobs/embed_job.py`
Expected: Success

**Step 7: Commit**

```bash
git add pyproject.toml uv.lock src/opiko/ingest/jobs/embed_job.py tests/unit/ingest/test_embed_job.py
git commit -m "feat: add retry with exponential backoff to EmbedJob"
```

---

### Task 6: Add Docstrings to ABC Abstract Methods

**Files:**
- Modify: `src/opiko/ingest/loaders/base.py`
- Modify: `src/opiko/ingest/chunking/base.py`
- Modify: `src/opiko/ingest/embeddings/base.py`
- Modify: `src/opiko/ingest/repositories/vector_store.py` (BaseVectorStore methods)

**Step 1: Add docstrings to BaseLoader**

```python
@abc.abstractmethod
async def load(self, source: str) -> Document:
    """Load a document from the given source path or URI.

    Args:
        source: File path, URL, or cloud URI to load.

    Returns:
        A Document with content, metadata, and content hash populated.

    Raises:
        LoaderError: If the source cannot be read or parsed.
    """
    ...

@abc.abstractmethod
def supports(self, source: str) -> bool:
    """Check whether this loader can handle the given source.

    Args:
        source: File path, URL, or cloud URI to check.

    Returns:
        True if this loader can process the source.
    """
    ...
```

**Step 2: Add docstrings to BaseChunker**

```python
@abc.abstractmethod
async def chunk(self, doc: Document) -> list[Chunk]:
    """Split a document into a list of text chunks.

    Args:
        doc: The document to split.

    Returns:
        Ordered list of Chunk models with content and positional metadata.

    Raises:
        ChunkerError: If the document cannot be chunked.
    """
    ...
```

**Step 3: Add docstrings to BaseEmbedder**

```python
@abc.abstractmethod
async def embed(self, texts: list[str]) -> list[list[float]]:
    """Embed a batch of texts into vector representations.

    Args:
        texts: List of text strings to embed.

    Returns:
        List of embedding vectors, one per input text.

    Raises:
        EmbedderError: If the embedding API call fails.
    """
    ...
```

**Step 4: Add docstrings to BaseVectorStore**

Add docstrings to all 6 abstract methods (`upsert`, `delete_by_ids`, `delete_collection`, `create_collection`, `collection_exists`, `search`).

**Step 5: Run mypy**

Run: `uv run mypy src/opiko/ingest/`
Expected: Success

**Step 6: Commit**

```bash
git add src/opiko/ingest/loaders/base.py src/opiko/ingest/chunking/base.py src/opiko/ingest/embeddings/base.py src/opiko/ingest/repositories/vector_store.py
git commit -m "docs: add docstrings to all ABC abstract methods"
```

---

### Task 7: Dockerfile Security — Non-Root User

**Files:**
- Modify: `Dockerfile`

**Step 1: Update Dockerfile**

Change from:
```dockerfile
FROM python:3.13-slim

WORKDIR /app

COPY --from=ghcr.io/astral-sh/uv:latest /uv /uvx /bin/

COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev

COPY . .
RUN uv sync --frozen --no-dev

ENTRYPOINT ["uv", "run", "opiko"]
```

To:
```dockerfile
FROM python:3.13-slim

WORKDIR /app

COPY --from=ghcr.io/astral-sh/uv:latest /uv /uvx /bin/

COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev

COPY . .
RUN uv sync --frozen --no-dev

RUN useradd --create-home --uid 1000 opiko
USER opiko

ENTRYPOINT ["uv", "run", "opiko"]
```

**Step 2: Verify Docker builds**

Run: `docker build -t opiko-test .`
Expected: Build succeeds

**Step 3: Commit**

```bash
git add Dockerfile
git commit -m "security: run container as non-root user"
```

---

### Task 8: Add Coverage Threshold to pytest Config

**Files:**
- Modify: `pyproject.toml`

**Step 1: Update pytest config**

In `pyproject.toml`, change:
```toml
[tool.pytest.ini_options]
testpaths = ["tests"]
asyncio_mode = "auto"
addopts = "-v --tb=short"
```

To:
```toml
[tool.pytest.ini_options]
testpaths = ["tests"]
asyncio_mode = "auto"
addopts = "-v --tb=short --cov=src/opiko --cov-report=term-missing --cov-fail-under=80"
```

**Step 2: Run tests to verify coverage passes**

Run: `uv run pytest tests/unit/ -v`
Expected: PASS with coverage ≥ 80%

**Step 3: Commit**

```bash
git add pyproject.toml
git commit -m "test: add coverage threshold (80%) to pytest config"
```

---

### Task 9: Fix Pre-Existing Ruff Violations

**Files:**
- Modify: various test files (13 violations)

**Step 1: Auto-fix safe violations**

Run: `uv run ruff check tests/ --fix`

This fixes:
- `I001`: Import sorting (1)
- `F401`: Unused imports (5)

**Step 2: Manually fix remaining violations**

The remaining violations are:
- `F841`: Unused local variable `report` (3 occurrences) — prefix with `_` or remove
- `B007`: Unused loop variable `chunk` (1) — rename to `_chunk` or `_`
- `E501`: Line too long (2) — wrap lines
- `RUF059`: Unpacked variable `deps` never used (1) — prefix with `_`

Fix each manually in the relevant test files.

**Step 3: Verify clean**

Run: `uv run ruff check tests/`
Expected: No violations

**Step 4: Commit**

```bash
git add tests/
git commit -m "style: fix all ruff violations in test files"
```

---

### Task 10: CI/CD Pipeline

**Files:**
- Create: `.github/workflows/ci.yml`

**Step 1: Write CI workflow**

```yaml
name: CI

on:
  push:
    branches: [main]
  pull_request:
    branches: [main]

jobs:
  lint:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: astral-sh/setup-uv@v5
      - run: uv sync --frozen --dev
      - run: uv run ruff check src/ tests/
      - run: uv run ruff format --check src/ tests/

  typecheck:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: astral-sh/setup-uv@v5
      - run: uv sync --frozen --dev
      - run: uv run mypy src/opiko/

  test:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: astral-sh/setup-uv@v5
      - run: uv sync --frozen --dev
      - run: uv run pytest tests/unit/ -v --tb=short
```

**Step 2: Verify YAML syntax**

Run: `python -c "import yaml; yaml.safe_load(open('.github/workflows/ci.yml'))"`
Expected: No error

**Step 3: Commit**

```bash
git add .github/workflows/ci.yml
git commit -m "ci: add GitHub Actions workflow for lint, typecheck, and tests"
```

---

### Task 11: Remove Empty protocols.py

**Files:**
- Delete: `src/opiko/shared/protocols.py`

**Step 1: Verify no imports reference it**

Run: `uv run ruff check src/ && uv run mypy src/opiko/` after deletion.

If anything imports `protocols`, update the import. If nothing does, safe to delete.

**Step 2: Delete and verify**

```bash
rm src/opiko/shared/protocols.py
uv run mypy src/opiko/
```
Expected: Success

**Step 3: Commit**

```bash
git add -u src/opiko/shared/protocols.py
git commit -m "chore: remove empty protocols.py"
```

---

## Execution Order & Dependencies

```
Task 1  (exceptions.py)
  ├── Task 2  (wire into loaders)     ─┐
  ├── Task 3  (wire into embeddings)   ├── can run in parallel
  └── Task 4  (wire into coordinator) ─┘
Task 5  (retry logic) — independent
Task 6  (docstrings) — independent
Task 7  (Dockerfile) — independent
Task 8  (coverage threshold) — independent
Task 9  (ruff fixes) — independent, but run BEFORE Task 8 so coverage run is clean
Task 10 (CI/CD) — independent, but should be last to verify everything passes
Task 11 (remove protocols.py) — independent
```

Recommended serial order: 1 → 2 → 3 → 4 → 5 → 6 → 9 → 8 → 7 → 11 → 10
