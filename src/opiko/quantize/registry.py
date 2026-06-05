"""Thread-safe singleton registry for TurboQuantEncoder instances."""

from __future__ import annotations

import threading

from opiko.quantize.encoder import TurboQuantEncoder

_lock = threading.Lock()
_registry: dict[tuple[int, int, int], TurboQuantEncoder] = {}


def get_encoder(dimension: int, bits: int = 4, seed: int = 42) -> TurboQuantEncoder:
    """Get or create a TurboQuantEncoder, reusing existing instances."""
    key = (dimension, bits, seed)
    if key in _registry:
        return _registry[key]
    with _lock:
        if key not in _registry:
            _registry[key] = TurboQuantEncoder(dimension, bits, seed)
        return _registry[key]


def clear_registry() -> None:
    """Clear all cached encoders (for testing)."""
    with _lock:
        _registry.clear()
