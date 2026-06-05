"""TurboQuant combined encoder: PolarQuant (Stage 1) + QJL (Stage 2)."""

from __future__ import annotations

import struct
from dataclasses import dataclass

import numpy as np

from opiko.quantize.polar_quant import PolarQuant
from opiko.quantize.qjl import QJL


@dataclass
class QuantizedVector:
    """Compact representation of a TurboQuant-encoded vector."""

    mse_codes: np.ndarray  # (d,) uint8 — MSE quantization indices
    qjl_signs: np.ndarray  # (d,) int8 — QJL sign bits {-1, +1}
    residual_norm: float  # ‖r‖₂ scalar

    def to_bytes(self) -> bytes:
        """Serialize to compact binary format with minimal allocations."""
        d = len(self.mse_codes)
        sign_packed_len = (d + 7) // 8
        buf = bytearray(4 + d + sign_packed_len)
        # Norm (4 bytes)
        struct.pack_into("<f", buf, 0, self.residual_norm)
        # MSE codes (d bytes)
        buf[4 : 4 + d] = self.mse_codes.tobytes()
        # Sign bits packed (ceil(d/8) bytes)
        sign_bits = ((self.qjl_signs + 1) >> 1).astype(np.uint8)
        buf[4 + d :] = np.packbits(sign_bits).tobytes()
        return bytes(buf)

    @classmethod
    def from_bytes(cls, data: bytes, dimension: int) -> QuantizedVector:
        """Deserialize from binary format."""
        norm = struct.unpack("<f", data[:4])[0]
        code_end = 4 + dimension
        codes = np.frombuffer(data[4:code_end], dtype=np.uint8).copy()
        sign_packed = np.frombuffer(data[code_end:], dtype=np.uint8)
        sign_bits = np.unpackbits(sign_packed)[:dimension]
        signs: np.ndarray = sign_bits.astype(np.int8) * 2 - 1
        return cls(mse_codes=codes, qjl_signs=signs, residual_norm=norm)


class TurboQuantEncoder:
    """Combined TurboQuant encoder: (b-1)-bit MSE + 1-bit QJL residual."""

    def __init__(self, dimension: int, bits: int = 4, seed: int = 42) -> None:
        if bits < 2:
            raise ValueError("TurboQuant requires bits >= 2 (1 for QJL + rest for MSE)")
        self._dim = dimension
        self._bits = bits
        self._polar = PolarQuant(dimension, bits - 1, seed)
        self._qjl = QJL(dimension, seed + 1_000_000)

    @property
    def dimension(self) -> int:
        return self._dim

    @property
    def bits(self) -> int:
        return self._bits

    def encode(self, vectors: np.ndarray) -> list[QuantizedVector]:
        """Encode vectors through PolarQuant (Stage 1) then QJL residual (Stage 2)."""
        mse_codes = self._polar.encode(vectors)
        mse_recon = self._polar.decode(mse_codes)
        residuals = vectors - mse_recon
        qjl_signs, norms = self._qjl.encode(residuals)
        return [
            QuantizedVector(
                mse_codes=mse_codes[i],
                qjl_signs=qjl_signs[i],
                residual_norm=float(norms[i]),
            )
            for i in range(len(vectors))
        ]

    def decode(self, qvecs: list[QuantizedVector]) -> np.ndarray:
        """Reconstruct vectors from quantized representations."""
        mse_codes = np.stack([qv.mse_codes for qv in qvecs])
        qjl_signs = np.stack([qv.qjl_signs for qv in qvecs])
        norms = np.array([qv.residual_norm for qv in qvecs])
        mse_recon = self._polar.decode(mse_codes)
        qjl_recon = self._qjl.decode(qjl_signs, norms)
        return mse_recon + qjl_recon

    def estimate_inner_product(
        self, query: np.ndarray, qvecs: list[QuantizedVector]
    ) -> np.ndarray:
        """Estimate inner products between query and quantized database vectors."""
        mse_codes = np.stack([qv.mse_codes for qv in qvecs])
        qjl_signs = np.stack([qv.qjl_signs for qv in qvecs])
        norms = np.array([qv.residual_norm for qv in qvecs])
        mse_recon = self._polar.decode(mse_codes)
        mse_ip = mse_recon @ query
        qjl_ip = self._qjl.inner_product(query, qjl_signs, norms)
        return mse_ip + qjl_ip

    def encode_batch(
        self, vectors: np.ndarray
    ) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """Batch encode — returns (mse_codes, qjl_signs, norms) arrays directly.

        No per-vector Python loop. Use for bulk operations.
        """
        mse_codes = self._polar.encode(vectors)
        mse_recon = self._polar.decode(mse_codes)
        residuals = vectors - mse_recon
        qjl_signs, norms = self._qjl.encode(residuals)
        return mse_codes, qjl_signs, norms

    def decode_batch(
        self, mse_codes: np.ndarray, qjl_signs: np.ndarray, norms: np.ndarray
    ) -> np.ndarray:
        """Batch decode from raw arrays."""
        mse_recon = self._polar.decode(mse_codes)
        qjl_recon = self._qjl.decode(qjl_signs, norms)
        return mse_recon + qjl_recon

    def estimate_inner_product_batch(
        self,
        query: np.ndarray,
        mse_codes: np.ndarray,
        qjl_signs: np.ndarray,
        norms: np.ndarray,
    ) -> np.ndarray:
        """Batch inner product estimation from raw arrays."""
        mse_recon = self._polar.decode(mse_codes)
        mse_ip = mse_recon @ query
        qjl_ip = self._qjl.inner_product(query, qjl_signs, norms)
        return mse_ip + qjl_ip
