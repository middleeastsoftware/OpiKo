"""Benchmark TurboQuant distortion and recall across dimensions and bit-widths."""
from __future__ import annotations

import time

import numpy as np

from opiko.quantize.encoder import TurboQuantEncoder
from opiko.quantize.validation import measure_mse_distortion, measure_recall_at_k


def main() -> None:
    rng = np.random.default_rng(42)
    dims = [384, 768, 1024, 1536]
    bits_list = [2, 3, 4]
    n_db, n_queries, k = 1000, 50, 10

    print(f"{'dim':>6} {'bits':>4} {'MSE':>8} {'R@10':>6} {'enc_ms':>8} {'dec_ms':>8} {'ratio':>6}")
    print("-" * 56)

    for d in dims:
        db = rng.standard_normal((n_db, d))
        db /= np.linalg.norm(db, axis=1, keepdims=True)
        queries = rng.standard_normal((n_queries, d))
        queries /= np.linalg.norm(queries, axis=1, keepdims=True)

        for bits in bits_list:
            encoder = TurboQuantEncoder(dimension=d, bits=bits, seed=42)
            t0 = time.perf_counter()
            qvecs = encoder.encode(db)
            enc_ms = (time.perf_counter() - t0) * 1000
            t0 = time.perf_counter()
            decoded = encoder.decode(qvecs)
            dec_ms = (time.perf_counter() - t0) * 1000
            mse = measure_mse_distortion(db, decoded)
            recall = measure_recall_at_k(queries, db, decoded, k=k)
            raw_bytes = n_db * d * 4
            quant_bytes = sum(len(qv.to_bytes()) for qv in qvecs)
            ratio = raw_bytes / quant_bytes
            print(f"{d:>6} {bits:>4} {mse:>8.5f} {recall:>6.3f} {enc_ms:>8.1f} {dec_ms:>8.1f} {ratio:>5.1f}x")


if __name__ == "__main__":
    main()
