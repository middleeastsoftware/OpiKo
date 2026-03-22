"""Factory for creating cleaner instances."""

from __future__ import annotations

from opiko.ingest.cleaning.base import BaseCleaner
from opiko.ingest.cleaning.cleaners import (
    HeaderFooterRemover,
    HtmlStripper,
    WhitespaceNormalizer,
)
from opiko.ingest.models import CleaningConfig
from opiko.shared.config import OpiKoSettings
from opiko.shared.exceptions import CleanerError

# Values are callables that accept CleaningConfig and return BaseCleaner
_STRATEGY_MAP: dict[str, type] = {
    "html_stripper": HtmlStripper,
    "whitespace_normalizer": WhitespaceNormalizer,
    "header_footer_remover": HeaderFooterRemover,
}


def get_cleaner(
    config: CleaningConfig | None = None,
    settings: OpiKoSettings | None = None,
) -> BaseCleaner:
    """Create a cleaner from config or settings defaults.

    Resolution:
        1. Explicit *config* if provided.
        2. Fall back to *settings* defaults.
    """
    if config is None:
        s = settings or OpiKoSettings()
        config = CleaningConfig(strategy=s.cleaning_strategy)

    if config.strategy not in _STRATEGY_MAP:
        msg = (
            f"Unknown cleaning strategy: {config.strategy!r}. "
            f"Supported: {list(_STRATEGY_MAP)}"
        )
        raise CleanerError(msg)

    cls = _STRATEGY_MAP[config.strategy]
    return cls(config)
