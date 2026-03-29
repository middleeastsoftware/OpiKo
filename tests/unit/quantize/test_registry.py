"""Tests for encoder singleton registry."""
import threading

import numpy as np
import pytest

from opiko.quantize.registry import clear_registry, get_encoder


class TestEncoderRegistry:
    def setup_method(self) -> None:
        clear_registry()

    def test_same_params_return_same_instance(self) -> None:
        e1 = get_encoder(dimension=64, bits=4, seed=42)
        e2 = get_encoder(dimension=64, bits=4, seed=42)
        assert e1 is e2

    def test_different_params_return_different_instance(self) -> None:
        e1 = get_encoder(dimension=64, bits=4, seed=42)
        e2 = get_encoder(dimension=64, bits=3, seed=42)
        assert e1 is not e2

    def test_different_seed_return_different_instance(self) -> None:
        e1 = get_encoder(dimension=64, bits=4, seed=42)
        e2 = get_encoder(dimension=64, bits=4, seed=99)
        assert e1 is not e2

    def test_different_dimension_return_different_instance(self) -> None:
        e1 = get_encoder(dimension=64, bits=4, seed=42)
        e2 = get_encoder(dimension=128, bits=4, seed=42)
        assert e1 is not e2

    def test_clear_registry(self) -> None:
        e1 = get_encoder(dimension=64, bits=4, seed=42)
        clear_registry()
        e2 = get_encoder(dimension=64, bits=4, seed=42)
        assert e1 is not e2

    def test_thread_safe(self) -> None:
        results: list = []

        def get() -> None:
            results.append(get_encoder(dimension=64, bits=4, seed=42))

        threads = [threading.Thread(target=get) for _ in range(10)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        assert all(r is results[0] for r in results)
