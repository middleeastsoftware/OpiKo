"""Lloyd-Max codebook generation for Beta-distributed coordinates."""

from __future__ import annotations

from collections.abc import Callable
from functools import lru_cache

import numpy as np
from scipy.special import gammaln


def beta_pdf(x: np.ndarray, d: int) -> np.ndarray:
    """PDF of a coordinate after random rotation on the unit sphere.

    f_X(x) = Gamma(d/2) / (sqrt(pi) * Gamma((d-1)/2)) * (1 - x^2)^((d-3)/2)
    """
    log_norm = gammaln(d / 2) - 0.5 * np.log(np.pi) - gammaln((d - 1) / 2)
    log_pdf = log_norm + ((d - 3) / 2) * np.log(np.maximum(1 - x**2, 1e-300))
    return np.exp(log_pdf)


def _lloyd_max(
    pdf_func: Callable[[np.ndarray], np.ndarray],
    n_centroids: int,
    x_min: float,
    x_max: float,
    max_iter: int = 200,
) -> tuple[np.ndarray, np.ndarray]:
    """Lloyd-Max optimal scalar quantizer via iterative algorithm."""
    centroids = np.linspace(x_min * 0.9, x_max * 0.9, n_centroids)
    x_grid = np.linspace(x_min, x_max, 20000)
    pdf_vals = pdf_func(x_grid)
    dx = x_grid[1] - x_grid[0]
    weighted_grid = x_grid * pdf_vals * dx
    pdf_grid = pdf_vals * dx

    for _ in range(max_iter):
        boundaries = (centroids[:-1] + centroids[1:]) / 2
        # Vectorized: assign each grid point to nearest centroid
        bin_idx = np.searchsorted(boundaries, x_grid)
        # Accumulate weighted sums and totals per bin
        totals = np.bincount(bin_idx, weights=pdf_grid, minlength=n_centroids)
        weighted_sums = np.bincount(
            bin_idx, weights=weighted_grid, minlength=n_centroids
        )
        safe_totals = np.where(totals > 1e-15, totals, 1.0)
        new_centroids = np.where(totals > 1e-15, weighted_sums / safe_totals, centroids)

        if np.allclose(centroids, new_centroids, atol=1e-10):
            break
        centroids = new_centroids

    boundaries = (centroids[:-1] + centroids[1:]) / 2
    return centroids, boundaries


@lru_cache(maxsize=32)
def compute_codebook(bits: int, d: int) -> tuple[np.ndarray, np.ndarray]:
    """Compute Lloyd-Max codebook for given bit-width and dimension."""
    if bits < 1 or bits > 8:
        raise ValueError(f"bits must be 1-8, got {bits}")
    if d < 2:
        raise ValueError(f"dimension must be >= 2, got {d}")

    n_centroids = 2**bits
    x_max = min(1.0 - 1e-8, 4.0 / np.sqrt(d))

    return _lloyd_max(lambda x: beta_pdf(x, d), n_centroids, -x_max, x_max)
