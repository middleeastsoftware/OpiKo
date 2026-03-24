"""Custom exception hierarchy for the OpiKo RAG system."""


class OpikoError(Exception):
    """Base exception for all OpiKo errors."""


class LoaderError(OpikoError):
    """Raised when document loading fails."""


class CleanerError(OpikoError):
    """Raised when cleaning a document fails."""


class ChunkerError(OpikoError):
    """Raised when chunking a document fails."""


class EmbedderError(OpikoError):
    """Raised when embedding generation fails."""


class StoreError(OpikoError):
    """Raised when a store operation fails."""


class EnricherError(OpikoError):
    """Raised when an enrichment operation fails."""


class WatcherError(OpikoError):
    """Raised when file watching fails."""


class CredentialError(OpikoError):
    """Raised when a required credential cannot be resolved."""


class RetrieveError(OpikoError):
    """Raised when a retrieve operation fails."""


class FilterError(RetrieveError):
    """Raised when search filter resolution fails."""


class HydrationError(RetrieveError):
    """Raised when result hydration fails."""


class LLMClientError(OpikoError):
    """Raised when an LLM client operation fails."""


class EvaluateError(OpikoError):
    """Raised when an evaluation operation fails."""


class UploadError(OpikoError):
    """Raised when a file upload fails."""


class RouteError(OpikoError):
    """Raised when query routing fails."""


class PreRetrieveError(OpikoError):
    """Raised when a pre-retrieval transformation fails."""


class SettingsError(OpikoError):
    """Raised when a settings override operation fails."""


class SessionError(OpikoError):
    """Raised when a session operation fails."""
