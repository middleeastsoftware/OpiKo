"""Loguru configuration for OpiKo."""

import sys

from loguru import logger


def setup_logging(level: str = "INFO", fmt: str = "json") -> None:
    """Configure loguru with structured logging."""
    logger.remove()

    if fmt == "json":
        logger.add(
            sys.stderr,
            level=level,
            serialize=True,
        )
    else:
        logger.add(
            sys.stderr,
            level=level,
            format=(
                "<green>{time:YYYY-MM-DD HH:mm:ss}</green> | "
                "<level>{level: <8}</level> | "
                "<cyan>{name}</cyan>:<cyan>{function}</cyan>:<cyan>{line}</cyan> | "
                "{message}"
            ),
        )
