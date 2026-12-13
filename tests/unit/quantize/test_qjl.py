"""Tests for QJL 1-bit Johnson-Lindenstrauss residual correction."""

import numpy as np
import pytest

from opiko.quantize.qjl import QJL


class TestQJLInit:
    def test_deterministic_with_seed(self):
        q1 = QJL(dimension=64, seed=42)
        q2 = QJL(dimension=64, seed=42)
        np.testing.assert_array_equal(q1._projection, q2._projection)


class TestQJLEncodeDecode:
    @pytest.fixture()
    def qjl(self):
        return QJL(dimension=128, seed=42)

    def test_encode_returns_signs_and_norms(self, qjl):
        residuals = np.random.default_rng(0).standard_normal((10, 128))
        signs, norms = qjl.encode(residuals)
        assert signs.shape == (10, 128)
        assert norms.shape == (10,)
        assert np.all((signs == -1) | (signs == 1))
        assert np.all(norms >= 0)

    def test_decode_shape(self, qjl):
        residuals = np.random.default_rng(0).standard_normal((5, 128))
        signs, norms = qjl.encode(residuals)
        decoded = qjl.decode(signs, norms)
        assert decoded.shape == (5, 128)

    def test_inner_product_unbiased(self, qjl):
        rng = np.random.default_rng(42)
        x = rng.standard_normal(128)
        y = rng.standard_normal(128)
        true_ip = x @ y

        estimates = []
        for seed in range(200):
            q = QJL(dimension=128, seed=seed)
            signs, norms = q.encode(x[np.newaxis, :])
            est = q.inner_product(y, signs, norms)
            estimates.append(est[0])

        mean_est = np.mean(estimates)
        assert abs(mean_est - true_ip) < 0.5 * abs(true_ip), (
            f"Bias too large: est={mean_est:.4f}, true={true_ip:.4f}"
        )


class TestQJLInnerProduct:
    def test_batch_inner_product(self):
        qjl = QJL(dimension=64, seed=42)
        residuals = np.random.default_rng(0).standard_normal((20, 64))
        query = np.random.default_rng(1).standard_normal(64)
        signs, norms = qjl.encode(residuals)
        scores = qjl.inner_product(query, signs, norms)
        assert scores.shape == (20,)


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
