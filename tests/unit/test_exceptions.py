"""Tests for custom exception hierarchy."""

import pytest

from opiko.shared.exceptions import (
    ChunkerError,
    EmbedderError,
    LoaderError,
    OpikoError,
    StoreError,
)


class TestExceptionHierarchy:
    """Each custom exception is a subclass of the correct parent."""

    def test_opiko_error_is_exception(self) -> None:
        assert issubclass(OpikoError, Exception)

    def test_loader_error_is_opiko_error(self) -> None:
        assert issubclass(LoaderError, OpikoError)

    def test_chunker_error_is_opiko_error(self) -> None:
        assert issubclass(ChunkerError, OpikoError)

    def test_embedder_error_is_opiko_error(self) -> None:
        assert issubclass(EmbedderError, OpikoError)

    def test_store_error_is_opiko_error(self) -> None:
        assert issubclass(StoreError, OpikoError)


class TestMessagePropagation:
    """Messages propagate correctly through exceptions."""

    @pytest.mark.parametrize(
        "exc_class",
        [OpikoError, LoaderError, ChunkerError, EmbedderError, StoreError],
    )
    def test_message_propagates(self, exc_class: type[OpikoError]) -> None:
        msg = f"test message for {exc_class.__name__}"
        exc = exc_class(msg)
        assert str(exc) == msg

    @pytest.mark.parametrize(
        "exc_class",
        [OpikoError, LoaderError, ChunkerError, EmbedderError, StoreError],
    )
    def test_message_in_args(self, exc_class: type[OpikoError]) -> None:
        msg = "something went wrong"
        exc = exc_class(msg)
        assert exc.args == (msg,)


class TestCatchAllBehavior:
    """Catching OpikoError catches all subtypes."""

    @pytest.mark.parametrize(
        "exc_class",
        [LoaderError, ChunkerError, EmbedderError, StoreError],
    )
    def test_catching_opiko_error_catches_subtype(
        self, exc_class: type[OpikoError]
    ) -> None:
        with pytest.raises(OpikoError):
            raise exc_class("caught by parent")

    def test_catching_opiko_error_catches_base(self) -> None:
        with pytest.raises(OpikoError):
            raise OpikoError("caught directly")

    @pytest.mark.parametrize(
        "exc_class",
        [LoaderError, ChunkerError, EmbedderError, StoreError],
    )
    def test_subtype_not_caught_by_sibling(
        self, exc_class: type[OpikoError]
    ) -> None:
        """Subtypes are independent -- one does not catch another."""
        other_classes = {LoaderError, ChunkerError, EmbedderError, StoreError} - {
            exc_class
        }
        for other in other_classes:
            with pytest.raises(exc_class):
                # Raising exc_class should NOT be caught by 'other'
                try:
                    raise exc_class("independent")
                except other:
                    pytest.fail(
                        f"{other.__name__} should not catch {exc_class.__name__}"
                    )
