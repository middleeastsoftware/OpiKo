"""Tests for Lloyd-Max codebook generation."""
import numpy as np
import pytest

from opiko.quantize.codebook import compute_codebook, beta_pdf


class TestBetaPdf:
    def test_integrates_to_one(self):
        """PDF of random rotation coordinates integrates to ~1."""
        x = np.linspace(-0.99, 0.99, 10000)
        pdf = beta_pdf(x, d=1536)
        integral = np.trapezoid(pdf, x)
        assert abs(integral - 1.0) < 0.01

    def test_symmetric(self):
        """PDF is symmetric around 0."""
        x = np.linspace(0.01, 0.99, 500)
        pdf_pos = beta_pdf(x, d=1536)
        pdf_neg = beta_pdf(-x, d=1536)
        np.testing.assert_allclose(pdf_pos, pdf_neg, rtol=1e-10)


class TestComputeCodebook:
    def test_1bit_two_centroids(self):
        centroids, boundaries = compute_codebook(bits=1, d=1536)
        assert len(centroids) == 2
        assert len(boundaries) == 1

    def test_2bit_four_centroids(self):
        centroids, boundaries = compute_codebook(bits=2, d=1536)
        assert len(centroids) == 4
        assert len(boundaries) == 3

    def test_4bit_sixteen_centroids(self):
        centroids, boundaries = compute_codebook(bits=4, d=1536)
        assert len(centroids) == 16
        assert len(boundaries) == 15

    def test_centroids_sorted(self):
        centroids, _ = compute_codebook(bits=3, d=1536)
        assert all(centroids[i] < centroids[i + 1] for i in range(len(centroids) - 1))

    def test_centroids_symmetric(self):
        centroids, _ = compute_codebook(bits=2, d=1536)
        np.testing.assert_allclose(centroids, -centroids[::-1], atol=1e-6)

    def test_1bit_matches_paper(self):
        centroids, _ = compute_codebook(bits=1, d=1536)
        expected = np.sqrt(2.0 / (np.pi * 1536))
        np.testing.assert_allclose(abs(centroids[1]), expected, rtol=0.05)
