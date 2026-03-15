"""Typed async queue with sentinel-based shutdown."""

from __future__ import annotations

import asyncio
from typing import Any

_SENTINEL = object()


class PipelineQueue[T]:
    """Async queue that supports graceful shutdown via sentinel."""

    def __init__(self, maxsize: int = 100) -> None:
        self._queue: asyncio.Queue[Any] = asyncio.Queue(
            maxsize=maxsize,
        )
        self._closed = False

    async def put(self, item: T) -> None:
        """Add an item. Raises RuntimeError if closed."""
        if self._closed:
            msg = "Cannot put into a closed queue"
            raise RuntimeError(msg)
        await self._queue.put(item)

    async def get(self) -> T | None:
        """Get next item, or None if shutdown sentinel received."""
        item = await self._queue.get()
        if item is _SENTINEL:
            # Re-put so other consumers also see shutdown
            await self._queue.put(_SENTINEL)
            return None
        return item  # type: ignore[no-any-return]

    async def close(self) -> None:
        """Send shutdown sentinel."""
        self._closed = True
        await self._queue.put(_SENTINEL)

    def __aiter__(self) -> PipelineQueue[T]:
        return self

    async def __anext__(self) -> T:
        item = await self.get()
        if item is None:
            raise StopAsyncIteration
        return item
