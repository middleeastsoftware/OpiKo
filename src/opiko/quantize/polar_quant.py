"""PolarQuant: random rotation + Lloyd-Max scalar quantization (Stage 1)."""

from __future__ import annotations

import numpy as np

from opiko.quantize.codebook import compute_codebook


class PolarQuant:
    """Stage 1 of TurboQuant: MSE-optimal scalar quantizer with random rotation."""

    def __init__(self, dimension: int, bits: int, seed: int = 42) -> None:
        self._dim = dimension
        self._bits = bits
        self._n_centroids = 2**bits

        # Generate Haar-distributed random rotation via QR of Gaussian matrix
        rng = np.random.default_rng(seed)
        gaussian = rng.standard_normal((dimension, dimension))
        q, r = np.linalg.qr(gaussian)
        signs = np.sign(np.diag(r))
        signs[signs == 0] = 1
        self._rotation = (q * signs[np.newaxis, :]).astype(np.float32)

        # Precompute Lloyd-Max centroids and boundaries
        centroids, boundaries = compute_codebook(bits, dimension)
        self._centroids: np.ndarray = centroids.astype(np.float32)
        self._boundaries = boundaries  # keep float64 for np.digitize precision

    def encode(self, vectors: np.ndarray) -> np.ndarray:
        """Rotate vectors and quantize each coordinate to a code index."""
        rotated = vectors @ self._rotation.T
        codes = np.digitize(rotated, self._boundaries).astype(np.uint8)
        return codes

    def decode(self, codes: np.ndarray) -> np.ndarray:
        """Reconstruct vectors from codes via centroid lookup and inverse rotation."""
        quantized = self._centroids[codes]
        reconstructed = quantized @ self._rotation
        return reconstructed
