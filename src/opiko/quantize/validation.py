"""Validation utilities for TurboQuant distortion and recall measurement."""

from __future__ import annotations

import numpy as np


def measure_mse_distortion(original: np.ndarray, reconstructed: np.ndarray) -> float:
    """Mean squared error between original and reconstructed vectors."""
    return float(np.mean(np.sum((original - reconstructed) ** 2, axis=1)))


def measure_recall_at_k(
    queries: np.ndarray,
    db_original: np.ndarray,
    db_decoded: np.ndarray,
    k: int = 10,
) -> float:
    """Measure recall@k: fraction of true top-k neighbors found in decoded top-k."""
    true_scores = queries @ db_original.T
    true_topk = np.argsort(-true_scores, axis=1)[:, :k]
    approx_scores = queries @ db_decoded.T
    approx_topk = np.argsort(-approx_scores, axis=1)[:, :k]
    recalls = []
    for i in range(len(queries)):
        true_set = set(true_topk[i])
        approx_set = set(approx_topk[i])
        recalls.append(len(true_set & approx_set) / k)
    return float(np.mean(recalls))
