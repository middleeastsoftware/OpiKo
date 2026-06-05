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
        with self._lock:
            if key not in self._codes:
                return None
            self._codes.move_to_end(key)
            if key in self._decoded:
                return self._decoded[key]
            qv = self._codes[key]

        # Decode outside lock (CPU-intensive, but rare — only first access)
        decoded = self._encoder.decode([qv])
        result = decoded[0].tolist()

        with self._lock:
            if key in self._codes:
                self._decoded[key] = result
        return result

    def put(self, key: str, vector: list[float]) -> None:
        arr = np.array(vector, dtype=np.float32).reshape(1, -1)
        norm = np.linalg.norm(arr)
        if norm > 0:
            arr = arr / norm
        qvecs = self._encoder.encode(arr)

        with self._lock:
            self._codes[key] = qvecs[0]
            self._decoded[key] = vector
            self._codes.move_to_end(key)
            while len(self._codes) > self._max_size:
                evicted_key, _ = self._codes.popitem(last=False)
                self._decoded.pop(evicted_key, None)

    @property
    def memory_bytes(self) -> int:
        """Quantized storage footprint.

        Excludes the decoded cache, which is a speed optimization.
        """
        with self._lock:
            if not self._codes:
                return 0
            sample = next(iter(self._codes.values()))
            per_entry = len(sample.to_bytes()) + 64
            return per_entry * len(self._codes)

    def __len__(self) -> int:
        with self._lock:
            return len(self._codes)
