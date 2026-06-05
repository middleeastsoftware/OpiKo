"""Tests for PolarQuant random rotation + scalar quantization."""

import numpy as np
import pytest

from opiko.quantize.polar_quant import PolarQuant


class TestPolarQuantInit:
    def test_rotation_matrix_orthogonal(self):
        pq = PolarQuant(dimension=64, bits=2, seed=42)
        eye = pq._rotation.T @ pq._rotation
        np.testing.assert_allclose(eye, np.eye(64), atol=1e-5)

    def test_deterministic_with_seed(self):
        pq1 = PolarQuant(dimension=64, bits=2, seed=42)
        pq2 = PolarQuant(dimension=64, bits=2, seed=42)
        np.testing.assert_array_equal(pq1._rotation, pq2._rotation)

    def test_different_seed_different_matrix(self):
        pq1 = PolarQuant(dimension=64, bits=2, seed=42)
        pq2 = PolarQuant(dimension=64, bits=2, seed=99)
        assert not np.allclose(pq1._rotation, pq2._rotation)


class TestPolarQuantEncodeDecode:
    @pytest.fixture()
    def pq(self):
        return PolarQuant(dimension=128, bits=3, seed=42)

    def test_encode_shape(self, pq):
        vecs = np.random.default_rng(0).standard_normal((10, 128))
        vecs /= np.linalg.norm(vecs, axis=1, keepdims=True)
        codes = pq.encode(vecs)
        assert codes.shape == (10, 128)
        assert codes.dtype == np.uint8

    def test_encode_values_in_range(self, pq):
        vecs = np.random.default_rng(0).standard_normal((10, 128))
        vecs /= np.linalg.norm(vecs, axis=1, keepdims=True)
        codes = pq.encode(vecs)
        assert codes.max() < 2**3
        assert codes.min() >= 0

    def test_decode_shape(self, pq):
        vecs = np.random.default_rng(0).standard_normal((5, 128))
        vecs /= np.linalg.norm(vecs, axis=1, keepdims=True)
        codes = pq.encode(vecs)
        reconstructed = pq.decode(codes)
        assert reconstructed.shape == (5, 128)

    def test_roundtrip_mse_within_paper_bounds(self, pq):
        rng = np.random.default_rng(123)
        vecs = rng.standard_normal((500, 128))
        vecs /= np.linalg.norm(vecs, axis=1, keepdims=True)
        codes = pq.encode(vecs)
        reconstructed = pq.decode(codes)
        mse = np.mean(np.sum((vecs - reconstructed) ** 2, axis=1))
        assert mse < 0.06, f"MSE {mse:.4f} exceeds 0.06"

    def test_single_vector(self, pq):
        vec = np.random.default_rng(0).standard_normal((1, 128))
        vec /= np.linalg.norm(vec)
        codes = pq.encode(vec)
        recon = pq.decode(codes)
        assert recon.shape == (1, 128)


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
