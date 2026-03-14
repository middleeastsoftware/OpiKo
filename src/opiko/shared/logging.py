import sys

from loguru import logger


def setup_logging(level: str = "INFO", *, json_output: bool = False) -> None:
    logger.remove()
    if json_output:
        logger.add(sys.stderr, level=level, serialize=True)
    else:
        logger.add(sys.stderr, level=level)
