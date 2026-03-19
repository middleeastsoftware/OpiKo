"""Auto evaluator — polls generation_logs for new entries.

Note: This is a stub implementation. Full functionality requires
the generate module to be implemented with a generation_logs table.
The expected contract from generation_logs:
- generation_log_id (UUID)
- query_text (str)
- answer (str)
- context_chunk_ids (list[UUID])
- search_log_id (UUID, optional)
- refine_log_id (UUID, optional)
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from loguru import logger

from opiko.evaluate.engine import EvalEngine
from opiko.evaluate.models import EvalResult
from opiko.shared.config import OpiKoSettings

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker


class AutoEvaluator:
    """Automatically evaluate new generation log entries.

    Currently a stub — logs a warning when started because
    the generation_logs table doesn't exist yet.
    """

    def __init__(
        self,
        engine: EvalEngine,
        settings: OpiKoSettings,
        pg_session_factory: async_sessionmaker[AsyncSession],
    ) -> None:
        self._engine = engine
        self._settings = settings
        self._session_factory = pg_session_factory
        self._running = False
        self._poll_interval = settings.evaluate_auto_poll_interval
        self._sample_rate = settings.evaluate_auto_sample_rate

    async def start(self) -> None:
        """Start polling for new generation logs.

        Gracefully degrades if generation_logs table doesn't exist.
        """
        if not self._settings.evaluate_auto:
            logger.info("AutoEvaluator disabled (OPIKO_EVALUATE_AUTO=false)")
            return

        logger.warning(
            "AutoEvaluator: generation_logs table not found. "
            "Auto-evaluation requires the generate module. "
            "Falling back to manual evaluation only.",
        )

    async def stop(self) -> None:
        """Stop the auto evaluator gracefully."""
        self._running = False

    async def evaluate_latest(
        self,
        limit: int = 10,
    ) -> list[EvalResult]:
        """Evaluate latest generation logs (ignores sample rate).

        Currently returns empty list — requires generate module.
        """
        logger.warning(
            "AutoEvaluator.evaluate_latest: generate module not implemented",
        )
        return []
