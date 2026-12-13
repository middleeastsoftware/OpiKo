"""Tests for the combined TurboQuant encoder."""

import numpy as np
import pytest

from opiko.quantize.encoder import QuantizedVector, TurboQuantEncoder


class TestTurboQuantEncoder:
    @pytest.fixture()
    def encoder(self):
        return TurboQuantEncoder(dimension=128, bits=4, seed=42)

    def test_encode_returns_quantized_vectors(self, encoder):
        vecs = np.random.default_rng(0).standard_normal((10, 128))
        vecs /= np.linalg.norm(vecs, axis=1, keepdims=True)
        qvecs = encoder.encode(vecs)
        assert len(qvecs) == 10
        assert all(isinstance(qv, QuantizedVector) for qv in qvecs)

    def test_decode_shape(self, encoder):
        vecs = np.random.default_rng(0).standard_normal((5, 128))
        vecs /= np.linalg.norm(vecs, axis=1, keepdims=True)
        qvecs = encoder.encode(vecs)
        decoded = encoder.decode(qvecs)
        assert decoded.shape == (5, 128)

    def test_inner_product_estimate(self, encoder):
        rng = np.random.default_rng(42)
        db = rng.standard_normal((50, 128))
        db /= np.linalg.norm(db, axis=1, keepdims=True)
        query = rng.standard_normal(128)
        query /= np.linalg.norm(query)

        true_ips = db @ query
        qvecs = encoder.encode(db)
        est_ips = encoder.estimate_inner_product(query, qvecs)

        correlation = np.corrcoef(true_ips, est_ips)[0, 1]
        assert correlation > 0.7, f"Correlation {correlation:.3f} too low"

    def test_mse_distortion_4bit(self, encoder):
        rng = np.random.default_rng(0)
        vecs = rng.standard_normal((200, 128))
        vecs /= np.linalg.norm(vecs, axis=1, keepdims=True)
        qvecs = encoder.encode(vecs)
        decoded = encoder.decode(qvecs)
        mse = np.mean(np.sum((vecs - decoded) ** 2, axis=1))
        assert mse < 0.1, f"MSE {mse:.4f} exceeds bound"


class TestQuantizedVectorSerialization:
    def test_roundtrip_bytes(self):
        qv = QuantizedVector(
            mse_codes=np.array([0, 1, 2, 3], dtype=np.uint8),
            qjl_signs=np.array([1, -1, 1, -1], dtype=np.int8),
            residual_norm=0.123,
        )
        data = qv.to_bytes()
        restored = QuantizedVector.from_bytes(data, dimension=4)
        np.testing.assert_array_equal(restored.mse_codes, qv.mse_codes)
        np.testing.assert_array_equal(restored.qjl_signs, qv.qjl_signs)
        assert abs(restored.residual_norm - qv.residual_norm) < 1e-6

    def test_compression_ratio(self):
        d = 1536
        qv = QuantizedVector(
            mse_codes=np.zeros(d, dtype=np.uint8),
            qjl_signs=np.ones(d, dtype=np.int8),
            residual_norm=1.0,
        )
        raw_size = d * 4  # float32
        quant_size = len(qv.to_bytes())
        ratio = raw_size / quant_size
        assert ratio > 2, f"Compression ratio {ratio:.1f}x too low"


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
        qvecs = encoder.encode(vecs)
        decoded_old = encoder.decode(qvecs)
        codes, signs, norms = encoder.encode_batch(vecs)
        decoded_new = encoder.decode_batch(codes, signs, norms)
        np.testing.assert_allclose(decoded_old, decoded_new, atol=1e-5)

    def test_estimate_inner_product_batch(self):
        encoder = TurboQuantEncoder(dimension=64, bits=4, seed=42)
        rng = np.random.default_rng(42)
        db = rng.standard_normal((30, 64)).astype(np.float32)
        db /= np.linalg.norm(db, axis=1, keepdims=True)
        query = rng.standard_normal(64).astype(np.float32)
        query /= np.linalg.norm(query)
        qvecs = encoder.encode(db)
        est_old = encoder.estimate_inner_product(query, qvecs)
        codes, signs, norms = encoder.encode_batch(db)
        est_new = encoder.estimate_inner_product_batch(query, codes, signs, norms)
        np.testing.assert_allclose(est_old, est_new, atol=1e-5)
