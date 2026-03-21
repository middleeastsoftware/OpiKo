"""Document cleaning strategies."""

from opiko.ingest.cleaning.base import BaseCleaner
from opiko.ingest.cleaning.cleaners import (
    HeaderFooterRemover,
    HtmlStripper,
    WhitespaceNormalizer,
)
from opiko.ingest.cleaning.factory import get_cleaner

__all__ = [
    "BaseCleaner",
    "HeaderFooterRemover",
    "HtmlStripper",
    "WhitespaceNormalizer",
    "get_cleaner",
]
