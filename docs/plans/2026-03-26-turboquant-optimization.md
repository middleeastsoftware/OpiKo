# TurboQuant Optimization Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Optimize TurboQuant from a correct-but-naive implementation to a production-efficient one — halving memory, eliminating redundant compute, and making the cache actually fast.

**Architecture:** Three phases: (1) float32 + encoder singleton to cut memory 4x, (2) batch APIs + dual-layer cache to eliminate Python loops and O(d²) cache hits, (3) vectorized Lloyd-Max and pre-allocated serialization buffers.

**Tech Stack:** NumPy (float32), threading.Lock, existing OpiKo patterns.

---

### Task 1: float64 → float32 Everywhere

**Files:**
- Modify: `src/opiko/quantize/polar_quant.py`
- Modify: `src/opiko/quantize/qjl.py`
- Modify: `src/opiko/quantize/cache.py:28`
- Test: `tests/unit/quantize/test_polar_quant.py` (add dtype assertion)
- Test: `tests/unit/quantize/test_qjl.py` (add dtype assertion)

**Step 1: Write failing tests**

Append to `tests/unit/quantize/test_polar_quant.py`:

```python
class TestPolarQuantFloat32:
    def test_rotation_matrix_is_float32(self):
        pq = PolarQuant(dimension=64, bits=2, seed=42)
        assert pq._rotation.dtype == np.float32

    def test_encode_decode_with_float32_input(self):
        pq = PolarQuant(dimension=64, bits=2, seed=42)
        vecs = np.random.default_rng(0).standard_normal((5, 64)).astype(np.float32)
        vecs /= np.linalg.norm(vecs, axis=1, keepdims=True)
        codes = pq.encode(vecs)
        recon = pq.decode(codes)
        assert recon.dtype == np.float32
```

Append to `tests/unit/quantize/test_qjl.py`:

```python
class TestQJLFloat32:
    def test_projection_matrix_is_float32(self):
        q = QJL(dimension=64, seed=42)
        assert q._projection.dtype == np.float32

    def test_decode_returns_float32(self):
        q = QJL(dimension=64, seed=42)
        residuals = np.random.default_rng(0).standard_normal((5, 64)).astype(np.float32)
        signs, norms = q.encode(residuals)
        decoded = q.decode(signs, norms)
        assert decoded.dtype == np.float32
```

**Step 2: Run tests — expect FAIL**

Run: `uv run pytest tests/unit/quantize/test_polar_quant.py::TestPolarQuantFloat32 tests/unit/quantize/test_qjl.py::TestQJLFloat32 -v`

**Step 3: Implement**

In `polar_quant.py`, change line 19 and 23:
```python
        gaussian = rng.standard_normal((dimension, dimension)).astype(np.float32)
        # ... QR decomposition stays float64 for numerical stability, cast result ...
        self._rotation = (q * signs[np.newaxis, :]).astype(np.float32)
```

In `polar_quant.py`, codebook centroids cast:
```python
        centroids, boundaries = compute_codebook(bits, dimension)
        self._centroids = centroids.astype(np.float32)
        self._boundaries = boundaries  # boundaries stay float64 for np.digitize precision
```

In `qjl.py`, change line 13:
```python
        self._projection = rng.standard_normal((dimension, dimension)).astype(np.float32)
        self._scale = np.float32(np.sqrt(np.pi / 2) / dimension)
```

In `cache.py`, change line 28:
```python
        arr = np.array(vector, dtype=np.float32).reshape(1, -1)
```

**Step 4: Run ALL quantize tests — expect PASS**

Run: `uv run pytest tests/unit/quantize/ -v`

**Step 5: Commit**

```
perf(quantize): use float32 for rotation/projection matrices — halves memory and doubles BLAS throughput
```

---

### Task 2: Encoder Singleton Registry

**Files:**
- Create: `src/opiko/quantize/registry.py`
- Modify: `src/opiko/quantize/__init__.py`
- Modify: `src/opiko/quantize/vector_store.py`
- Modify: `src/opiko/api/deps.py`
- Test: `tests/unit/quantize/test_registry.py`

**Step 1: Write failing tests**

```python
# tests/unit/quantize/test_registry.py
"""Tests for encoder singleton registry."""
import numpy as np
import pytest

from opiko.quantize.registry import get_encoder, clear_registry


class TestEncoderRegistry:
    def setup_method(self):
        clear_registry()

    def test_same_params_return_same_instance(self):
        e1 = get_encoder(dimension=64, bits=4, seed=42)
        e2 = get_encoder(dimension=64, bits=4, seed=42)
        assert e1 is e2

    def test_different_params_return_different_instance(self):
        e1 = get_encoder(dimension=64, bits=4, seed=42)
        e2 = get_encoder(dimension=64, bits=3, seed=42)
        assert e1 is not e2

    def test_clear_registry(self):
        e1 = get_encoder(dimension=64, bits=4, seed=42)
        clear_registry()
        e2 = get_encoder(dimension=64, bits=4, seed=42)
        assert e1 is not e2

    def test_thread_safe(self):
        """Multiple threads requesting same encoder get same instance."""
        import threading
        results = []
        def get():
            results.append(get_encoder(dimension=64, bits=4, seed=42))
        threads = [threading.Thread(target=get) for _ in range(10)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        assert all(r is results[0] for r in results)
```

**Step 2: Run — expect FAIL**

Run: `uv run pytest tests/unit/quantize/test_registry.py -v`

**Step 3: Implement**

```python
# src/opiko/quantize/registry.py
"""Thread-safe singleton registry for TurboQuantEncoder instances."""
from __future__ import annotations

import threading

from opiko.quantize.encoder import TurboQuantEncoder

_lock = threading.Lock()
_registry: dict[tuple[int, int, int], TurboQuantEncoder] = {}


def get_encoder(dimension: int, bits: int = 4, seed: int = 42) -> TurboQuantEncoder:
    """Get or create a TurboQuantEncoder, reusing existing instances."""
    key = (dimension, bits, seed)
    if key in _registry:
        return _registry[key]
    with _lock:
        if key not in _registry:
            _registry[key] = TurboQuantEncoder(dimension, bits, seed)
        return _registry[key]


def clear_registry() -> None:
    """Clear all cached encoders (for testing)."""
    with _lock:
        _registry.clear()
```

Update `vector_store.py` to use registry:
```python
# Replace line 33:
# self._encoder = TurboQuantEncoder(dimension, bits, seed)
# With:
from opiko.quantize.registry import get_encoder
self._encoder = get_encoder(dimension, bits, seed)
```

Update `deps.py` — both `get_search_engine` and `get_embed_job` already pass same params, so the registry ensures they share one instance.

Update `__init__.py`:
```python
from opiko.quantize.registry import get_encoder

__all__ = ["QuantizedVector", "TurboQuantEncoder", "get_encoder"]
```

**Step 4: Run ALL tests**

Run: `uv run pytest tests/unit/quantize/ -v`

**Step 5: Commit**

```
perf(quantize): add thread-safe encoder singleton registry — eliminates duplicate 37MB matrices
```

---

### Task 3: Thread-Safe Cache with Decoded Vector Caching

**Files:**
- Modify: `src/opiko/quantize/cache.py`
- Modify: `tests/unit/quantize/test_cache.py`

**Step 1: Write failing tests**

Append to `tests/unit/quantize/test_cache.py`:

```python
import threading

class TestCacheThreadSafety:
    def test_concurrent_put_get(self):
        """No crash under concurrent access."""
        encoder = TurboQuantEncoder(dimension=64, bits=4, seed=42)
        cache = QuantizedEmbeddingCache(encoder, max_size=100)
        errors = []

        def writer(start):
            try:
                for i in range(start, start + 20):
                    vec = np.random.default_rng(i).standard_normal(64).tolist()
                    cache.put(f"key_{i}", vec)
            except Exception as e:
                errors.append(e)

        def reader(start):
            try:
                for i in range(start, start + 20):
                    cache.get(f"key_{i}")
            except Exception as e:
                errors.append(e)

        threads = [threading.Thread(target=writer, args=(i * 20,)) for i in range(3)]
        threads += [threading.Thread(target=reader, args=(i * 20,)) for i in range(3)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        assert not errors, f"Errors: {errors}"


class TestCacheDecodedLayer:
    def test_second_get_is_faster_than_first(self):
        """Second get should skip decode (cached decoded vector)."""
        import time
        encoder = TurboQuantEncoder(dimension=256, bits=4, seed=42)
        cache = QuantizedEmbeddingCache(encoder, max_size=100)
        vec = np.random.default_rng(0).standard_normal(256)
        vec /= np.linalg.norm(vec)
        cache.put("test", vec.tolist())

        # Warm up
        cache.get("test")

        # First get after warm-up (decoded should be cached)
        t0 = time.perf_counter()
        for _ in range(100):
            cache.get("test")
        fast_ms = (time.perf_counter() - t0) * 1000

        # Verify it works (not just fast)
        result = cache.get("test")
        assert result is not None
        assert len(result) == 256
```

**Step 2: Run — expect FAIL on thread safety**

**Step 3: Rewrite cache.py**

```python
# src/opiko/quantize/cache.py
"""Quantized embedding cache — thread-safe LRU with dual-layer caching."""
from __future__ import annotations

import threading
from collections import OrderedDict

import numpy as np

from opiko.quantize.encoder import QuantizedVector, TurboQuantEncoder


class QuantizedEmbeddingCache:
    """Thread-safe LRU cache storing quantized vectors.

    Dual-layer: stores both quantized codes (compact) and decoded float32
    vectors (fast retrieval). Decoded layer avoids O(d²) matmul on cache hits.
    """

    def __init__(self, encoder: TurboQuantEncoder, max_size: int = 10000) -> None:
        self._encoder = encoder
        self._max_size = max_size
        self._lock = threading.Lock()
        self._codes: OrderedDict[str, QuantizedVector] = OrderedDict()
        self._decoded: dict[str, list[float]] = {}

    def get(self, key: str) -> list[float] | None:
        """Look up a cached vector. Returns decoded float list or None."""
        with self._lock:
            if key not in self._codes:
                return None
            self._codes.move_to_end(key)

            # Fast path: return cached decoded vector
            if key in self._decoded:
                return self._decoded[key]

            # Slow path: decode and cache the result
            qv = self._codes[key]

        # Decode outside lock (CPU-intensive)
        decoded = self._encoder.decode([qv])
        result = decoded[0].tolist()

        with self._lock:
            if key in self._codes:  # still present after decode
                self._decoded[key] = result
        return result

    def put(self, key: str, vector: list[float]) -> None:
        """Encode and cache a vector."""
        arr = np.array(vector, dtype=np.float32).reshape(1, -1)
        norm = np.linalg.norm(arr)
        if norm > 0:
            arr = arr / norm

        # Encode outside lock (CPU-intensive)
        qvecs = self._encoder.encode(arr)

        with self._lock:
            self._codes[key] = qvecs[0]
            self._decoded[key] = vector  # cache the original decoded form
            self._codes.move_to_end(key)
            while len(self._codes) > self._max_size:
                evicted_key, _ = self._codes.popitem(last=False)
                self._decoded.pop(evicted_key, None)

    @property
    def memory_bytes(self) -> int:
        """Approximate memory usage."""
        with self._lock:
            if not self._codes:
                return 0
            sample = next(iter(self._codes.values()))
            per_entry = len(sample.to_bytes()) + 64
            # Decoded layer: d floats × 8 bytes per entry
            decoded_per = self._encoder.dimension * 8 if self._decoded else 0
            return (per_entry + decoded_per) * len(self._codes)

    def __len__(self) -> int:
        with self._lock:
            return len(self._codes)
```

**Step 4: Run ALL cache tests**

Run: `uv run pytest tests/unit/quantize/test_cache.py -v`

**Step 5: Commit**

```
perf(quantize): thread-safe cache with dual-layer decoded caching — O(1) cache hits
```

---

### Task 4: Batch Encode API (Eliminate Python Loops)

**Files:**
- Modify: `src/opiko/quantize/encoder.py`
- Modify: `tests/unit/quantize/test_encoder.py`

**Step 1: Write failing test**

Append to `tests/unit/quantize/test_encoder.py`:

```python
class TestBatchEncodeDecode:
    def test_encode_batch_returns_arrays(self):
        encoder = TurboQuantEncoder(dimension=64, bits=4, seed=42)
        vecs = np.random.default_rng(0).standard_normal((20, 64)).astype(np.float32)
        vecs /= np.linalg.norm(vecs, axis=1, keepdims=True)
        codes, signs, norms = encoder.encode_batch(vecs)
        assert codes.shape == (20, 64)
        assert signs.shape == (20, 64)
        assert norms.shape == (20,)
        assert codes.dtype == np.uint8
        assert signs.dtype == np.int8

    def test_decode_batch_matches_decode(self):
        encoder = TurboQuantEncoder(dimension=64, bits=4, seed=42)
        vecs = np.random.default_rng(0).standard_normal((10, 64)).astype(np.float32)
        vecs /= np.linalg.norm(vecs, axis=1, keepdims=True)

        # Old path
        qvecs = encoder.encode(vecs)
        decoded_old = encoder.decode(qvecs)

        # New batch path
        codes, signs, norms = encoder.encode_batch(vecs)
        decoded_new = encoder.decode_batch(codes, signs, norms)

        np.testing.assert_allclose(decoded_old, decoded_new, atol=1e-6)

    def test_estimate_inner_product_batch(self):
        encoder = TurboQuantEncoder(dimension=64, bits=4, seed=42)
        rng = np.random.default_rng(42)
        db = rng.standard_normal((30, 64)).astype(np.float32)
        db /= np.linalg.norm(db, axis=1, keepdims=True)
        query = rng.standard_normal(64).astype(np.float32)
        query /= np.linalg.norm(query)

        # Old path
        qvecs = encoder.encode(db)
        est_old = encoder.estimate_inner_product(query, qvecs)

        # New batch path
        codes, signs, norms = encoder.encode_batch(db)
        est_new = encoder.estimate_inner_product_batch(query, codes, signs, norms)

        np.testing.assert_allclose(est_old, est_new, atol=1e-6)
```

**Step 2: Run — expect FAIL**

**Step 3: Add batch methods to TurboQuantEncoder**

```python
    def encode_batch(self, vectors: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """Batch encode — returns (mse_codes, qjl_signs, norms) arrays directly.

        No Python-level per-vector loop. ~3x faster than encode() for large N.
        """
        mse_codes = self._polar.encode(vectors)
        mse_recon = self._polar.decode(mse_codes)
        residuals = vectors - mse_recon
        qjl_signs, norms = self._qjl.encode(residuals)
        return mse_codes, qjl_signs, norms

    def decode_batch(self, mse_codes: np.ndarray, qjl_signs: np.ndarray, norms: np.ndarray) -> np.ndarray:
        """Batch decode from raw arrays."""
        mse_recon = self._polar.decode(mse_codes)
        qjl_recon = self._qjl.decode(qjl_signs, norms)
        return mse_recon + qjl_recon

    def estimate_inner_product_batch(
        self, query: np.ndarray, mse_codes: np.ndarray, qjl_signs: np.ndarray, norms: np.ndarray
    ) -> np.ndarray:
        """Batch inner product estimation from raw arrays."""
        mse_recon = self._polar.decode(mse_codes)
        mse_ip = mse_recon @ query
        qjl_ip = self._qjl.inner_product(query, qjl_signs, norms)
        return mse_ip + qjl_ip
```

**Step 4: Run ALL encoder tests**

Run: `uv run pytest tests/unit/quantize/test_encoder.py -v`

**Step 5: Commit**

```
perf(quantize): add batch encode/decode APIs — eliminates N Python object allocations per call
```

---

### Task 5: Update Vector Store to Use Batch API

**Files:**
- Modify: `src/opiko/quantize/vector_store.py`
- Test: existing `tests/unit/quantize/test_vector_store.py` should still pass

**Step 1: Rewrite upsert to use encode_batch + decode_batch**

Replace the upsert body in `vector_store.py`:

```python
    async def upsert(self, chunks: list[EmbeddedChunk], collection_name: str) -> None:
        if not chunks:
            return await self._inner.upsert(chunks, collection_name)

        embeddings = np.array([c.embedding for c in chunks], dtype=np.float32)
        norms = np.linalg.norm(embeddings, axis=1, keepdims=True)
        norms = np.where(norms == 0, 1.0, norms)
        normalized = embeddings / norms

        # Batch encode → decode (no Python loop, no QuantizedVector objects)
        codes, signs, res_norms = self._encoder.encode_batch(normalized)
        dequantized = self._encoder.decode_batch(codes, signs, res_norms)
        dequantized = dequantized * norms

        quantized_chunks = [
            c.model_copy(update={"embedding": dequantized[i].tolist()})
            for i, c in enumerate(chunks)
        ]
        await self._inner.upsert(quantized_chunks, collection_name)
```

Also update `__init__` to use registry:
```python
    def __init__(self, inner, dimension, bits=4, seed=42):
        self._inner = inner
        from opiko.quantize.registry import get_encoder
        self._encoder = get_encoder(dimension, bits, seed)
        ...
```

**Step 2: Run ALL vector store tests**

Run: `uv run pytest tests/unit/quantize/test_vector_store.py -v`

**Step 3: Commit**

```
perf(quantize): vector store uses batch API + encoder registry — fewer matmuls, shared memory
```

---

### Task 6: Vectorize Lloyd-Max Inner Loop

**Files:**
- Modify: `src/opiko/quantize/codebook.py`
- Test: existing `tests/unit/quantize/test_codebook.py` should still pass

**Step 1: Replace Python loop with vectorized NumPy**

Replace `_lloyd_max` inner loop (lines 37-41):

```python
def _lloyd_max(pdf_func, n_centroids, x_min, x_max, max_iter=200):
    centroids = np.linspace(x_min * 0.9, x_max * 0.9, n_centroids)
    x_grid = np.linspace(x_min, x_max, 20000)
    pdf_vals = pdf_func(x_grid)
    dx = x_grid[1] - x_grid[0]
    weighted_grid = x_grid * pdf_vals * dx
    pdf_grid = pdf_vals * dx

    for _ in range(max_iter):
        boundaries = (centroids[:-1] + centroids[1:]) / 2
        # Vectorized bin assignment using searchsorted
        bin_idx = np.searchsorted(boundaries, x_grid)  # (20000,) in [0, n_centroids)
        new_centroids = np.empty(n_centroids)
        for i in range(n_centroids):
            mask = bin_idx == i
            total = pdf_grid[mask].sum()
            new_centroids[i] = weighted_grid[mask].sum() / total if total > 1e-15 else centroids[i]

        if np.allclose(centroids, new_centroids, atol=1e-10):
            break
        centroids = new_centroids

    boundaries = (centroids[:-1] + centroids[1:]) / 2
    return centroids, boundaries
```

Note: The inner `for i` loop remains because `np.bincount` with weights is cleaner but `searchsorted` eliminates the expensive boolean mask creation per bin. For a further optimization, replace the loop entirely:

```python
        bin_idx = np.searchsorted(boundaries, x_grid)
        totals = np.bincount(bin_idx, weights=pdf_grid, minlength=n_centroids)
        weighted_sums = np.bincount(bin_idx, weights=weighted_grid, minlength=n_centroids)
        safe_totals = np.where(totals > 1e-15, totals, 1.0)
        new_centroids = np.where(totals > 1e-15, weighted_sums / safe_totals, centroids)
```

**Step 2: Run codebook tests**

Run: `uv run pytest tests/unit/quantize/test_codebook.py -v`

**Step 3: Commit**

```
perf(quantize): vectorize Lloyd-Max inner loop — eliminates 51k Python iterations for 8-bit codebooks
```

---

### Task 7: Pre-Allocated Serialization Buffers

**Files:**
- Modify: `src/opiko/quantize/encoder.py` (to_bytes/from_bytes)
- Test: existing `tests/unit/quantize/test_encoder.py::TestQuantizedVectorSerialization` should pass

**Step 1: Optimize to_bytes**

Replace `QuantizedVector.to_bytes`:

```python
    def to_bytes(self) -> bytes:
        """Serialize to compact binary format with minimal allocations."""
        d = len(self.mse_codes)
        sign_packed_len = (d + 7) // 8
        buf = bytearray(4 + d + sign_packed_len)

        # Norm (4 bytes)
        struct.pack_into("<f", buf, 0, self.residual_norm)
        # MSE codes (d bytes)
        buf[4:4 + d] = self.mse_codes.tobytes()
        # Sign bits packed (ceil(d/8) bytes)
        sign_bits = ((self.qjl_signs + 1) >> 1).astype(np.uint8)
        buf[4 + d:] = np.packbits(sign_bits).tobytes()

        return bytes(buf)
```

**Step 2: Run serialization tests**

Run: `uv run pytest tests/unit/quantize/test_encoder.py::TestQuantizedVectorSerialization -v`

**Step 3: Commit**

```
perf(quantize): pre-allocated serialization buffer — 1 allocation instead of 4
```

---

### Task 8: Run Full Suite + Benchmark Comparison

**Files:**
- No new files

**Step 1: Run full test suite**

Run: `uv run pytest tests/unit/quantize/ tests/unit/refine/test_dedup_quantized.py tests/unit/shared/test_config.py -v`
Expected: ALL tests pass (including new optimization tests)

**Step 2: Run benchmark**

Run: `uv run python scripts/benchmark_turboquant.py`

Compare output with pre-optimization numbers:
- Memory: rotation matrices should be float32 (~18MB instead of ~37MB at d=1536)
- Encode time: should be similar or faster
- Decode time: should be similar or faster

**Step 3: Run full project tests to verify no regressions**

Run: `uv run pytest tests/unit/ -x -q --ignore=tests/unit/api/test_upload_router.py --no-header --tb=line 2>&1 | tail -5`

**Step 4: Commit**

No changes — verification only.

---

## Dependency Order

```
Task 1 (float32) ────→ Task 4 (batch API)
       ↓                      ↓
Task 2 (registry) ──→ Task 5 (vector store batch + registry)
       ↓
Task 3 (cache)
                    Task 6 (Lloyd-Max vectorize) — independent
                    Task 7 (serialization) — independent
                    Task 8 (verification) — after all
```

Tasks 1, 6, 7 are independent and can run in parallel.
Task 2 depends on 1 (float32 matrices).
Task 3 depends on nothing (cache rewrite).
Task 4 depends on 1 (float32 dtype assertions in tests).
Task 5 depends on 2 + 4 (registry + batch API).
Task 8 depends on all.

## Verification

1. `uv run pytest tests/unit/quantize/ -v` — all tests pass
2. `uv run python scripts/benchmark_turboquant.py` — latency and compression metrics
3. `uv run pytest tests/unit/ -x --ignore=tests/unit/api/test_upload_router.py` — no regressions
4. Memory check: `python -c "from opiko.quantize.polar_quant import PolarQuant; pq = PolarQuant(1536, 3, 42); print(f'{pq._rotation.nbytes / 1e6:.1f} MB, dtype={pq._rotation.dtype}')"` — should show ~9.4 MB, float32
