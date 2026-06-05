"""Tests for quantized embedding cache."""

import hashlib
import threading

import numpy as np
import pytest

from opiko.quantize.cache import QuantizedEmbeddingCache
from opiko.quantize.encoder import TurboQuantEncoder


@pytest.fixture()
def cache():
    encoder = TurboQuantEncoder(dimension=64, bits=4, seed=42)
    return QuantizedEmbeddingCache(encoder, max_size=5)


class TestCache:
    def test_put_and_get(self, cache):
        vec = np.random.default_rng(0).standard_normal(64).tolist()
        key = hashlib.sha256(b"hello").hexdigest()
        cache.put(key, vec)
        result = cache.get(key)
        assert result is not None
        assert len(result) == 64

    def test_miss_returns_none(self, cache):
        assert cache.get("nonexistent") is None

    def test_lru_eviction(self, cache):
        vecs = [np.random.default_rng(i).standard_normal(64).tolist() for i in range(6)]
        keys = [f"key_{i}" for i in range(6)]
        for k, v in zip(keys, vecs, strict=True):
            cache.put(k, v)
        assert cache.get(keys[0]) is None
        assert cache.get(keys[5]) is not None

    def test_approximate_reconstruction(self, cache):
        vec = np.random.default_rng(0).standard_normal(64)
        vec /= np.linalg.norm(vec)
        key = "test"
        cache.put(key, vec.tolist())
        result = np.array(cache.get(key))
        cosine = (vec @ result) / (np.linalg.norm(vec) * np.linalg.norm(result))
        assert cosine > 0.9

    def test_memory_savings(self, cache):
        vecs = [np.random.default_rng(i).standard_normal(64).tolist() for i in range(5)]
        for i, v in enumerate(vecs):
            cache.put(f"k{i}", v)
        # Compare against naive float64 storage (8 bytes per element)
        raw_bytes = 5 * 64 * 8
        assert cache.memory_bytes < raw_bytes


class TestCacheThreadSafety:
    def test_concurrent_put_get(self):
        encoder = TurboQuantEncoder(dimension=64, bits=4, seed=42)
        cache = QuantizedEmbeddingCache(encoder, max_size=100)
        errors: list[Exception] = []

        def writer(start: int) -> None:
            try:
                for i in range(start, start + 20):
                    vec = np.random.default_rng(i).standard_normal(64).tolist()
                    cache.put(f"key_{i}", vec)
            except Exception as e:
                errors.append(e)

        def reader(start: int) -> None:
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
