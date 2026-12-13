"""Tests for validation/benchmark utilities."""

import numpy as np

from opiko.quantize.encoder import TurboQuantEncoder
from opiko.quantize.validation import measure_mse_distortion, measure_recall_at_k


class TestMSEDistortion:
    def test_returns_float(self):
        original = np.random.default_rng(0).standard_normal((10, 64))
        reconstructed = (
            original + np.random.default_rng(1).standard_normal((10, 64)) * 0.1
        )
        result = measure_mse_distortion(original, reconstructed)
        assert isinstance(result, float)
        assert result > 0


class TestRecallAtK:
    def test_perfect_recall_without_quantization(self):
        rng = np.random.default_rng(42)
        db = rng.standard_normal((100, 64))
        db /= np.linalg.norm(db, axis=1, keepdims=True)
        queries = rng.standard_normal((10, 64))
        queries /= np.linalg.norm(queries, axis=1, keepdims=True)
        recall = measure_recall_at_k(queries, db, db, k=10)
        assert recall == 1.0

    def test_quantized_recall_reasonable(self):
        rng = np.random.default_rng(42)
        db = rng.standard_normal((200, 64))
        db /= np.linalg.norm(db, axis=1, keepdims=True)
        queries = rng.standard_normal((20, 64))
        queries /= np.linalg.norm(queries, axis=1, keepdims=True)
        encoder = TurboQuantEncoder(dimension=64, bits=4, seed=42)
        qvecs = encoder.encode(db)
        decoded = encoder.decode(qvecs)
        recall = measure_recall_at_k(queries, db, decoded, k=10)
        assert recall > 0.5, f"Recall@10 = {recall:.3f} too low"
