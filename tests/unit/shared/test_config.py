"""Tests for shared config utilities."""

from opiko.shared.config import qdrant_collection_name


class TestQdrantCollectionName:
    def test_simple(self) -> None:
        assert qdrant_collection_name("my-model") == "opiko_my-model"

    def test_slashes_replaced(self) -> None:
        assert qdrant_collection_name("org/model-v2") == "opiko_org_model-v2"

    def test_spaces_replaced(self) -> None:
        assert qdrant_collection_name("my model") == "opiko_my_model"

    def test_combined(self) -> None:
        assert (
            qdrant_collection_name("org/my model v2")
            == "opiko_org_my_model_v2"
        )
