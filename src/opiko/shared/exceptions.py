"""Custom exception hierarchy for the OpiKo RAG system."""


class OpikoError(Exception):
    """Base exception for all OpiKo errors."""


class LoaderError(OpikoError):
    """Raised when document loading fails."""


class ChunkerError(OpikoError):
    """Raised when chunking a document fails."""


class EmbedderError(OpikoError):
    """Raised when embedding generation fails."""


class StoreError(OpikoError):
    """Raised when a store operation fails."""
