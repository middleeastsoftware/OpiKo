"""QJL: 1-bit Quantized Johnson-Lindenstrauss residual correction (Stage 2)."""

from __future__ import annotations

import numpy as np


class QJL:
    """Stage 2 of TurboQuant: sign-bit JL transform for unbiased inner products."""

    def __init__(self, dimension: int, seed: int = 43) -> None:
        self._dim = dimension
        rng = np.random.default_rng(seed)
        self._projection = rng.standard_normal((dimension, dimension)).astype(
            np.float32
        )
        self._scale = np.float32(np.sqrt(np.pi / 2) / dimension)

    def encode(self, residuals: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        norms = np.linalg.norm(residuals, axis=1)
        projected = residuals @ self._projection.T
        signs = np.sign(projected)
        signs[signs == 0] = 1
        return signs.astype(np.int8), norms

    def decode(self, signs: np.ndarray, norms: np.ndarray) -> np.ndarray:
        return (self._scale * norms[:, np.newaxis]) * (signs @ self._projection)

    def inner_product(
        self, query: np.ndarray, signs: np.ndarray, norms: np.ndarray
    ) -> np.ndarray:
        q_proj = query @ self._projection
        raw = signs @ q_proj
        return self._scale * norms * raw
