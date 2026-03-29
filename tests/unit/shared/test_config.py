"""Tests for shared config utilities."""

from opiko.shared.config import OpiKoSettings, qdrant_collection_name


def test_mongo_dsn_includes_auth_by_default() -> None:
    """Default settings should produce an authenticated MongoDB DSN."""
    settings = OpiKoSettings(_env_file=None)
    assert "opiko" in settings.mongo_dsn
    assert "@" in settings.mongo_dsn


class TestQdrantCollectionName:
    def test_simple(self) -> None:
        assert qdrant_collection_name("my-model") == "opiko_my-model"

    def test_slashes_replaced(self) -> None:
        assert qdrant_collection_name("org/model-v2") == "opiko_org_model-v2"

    def test_spaces_replaced(self) -> None:
        assert qdrant_collection_name("my model") == "opiko_my_model"

    def test_combined(self) -> None:
        assert qdrant_collection_name("org/my model v2") == "opiko_org_my_model_v2"


class TestQuantizeSettings:
    def test_defaults(self) -> None:
        s = OpiKoSettings(_env_file=None)
        assert s.quantize_enabled is False
        assert s.quantize_bits == 4
        assert s.quantize_seed == 42
        assert s.quantize_cache_enabled is False
        assert s.quantize_cache_max_size == 10000

    def test_override(self) -> None:
        s = OpiKoSettings(_env_file=None, quantize_enabled=True, quantize_bits=3)
        assert s.quantize_enabled is True
        assert s.quantize_bits == 3
