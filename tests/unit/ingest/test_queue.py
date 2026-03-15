"""Tests for PipelineQueue."""

from __future__ import annotations

import asyncio

import pytest

from opiko.ingest.queue import PipelineQueue


class TestPipelineQueue:
    @pytest.mark.asyncio
    async def test_put_get_roundtrip(self) -> None:
        q: PipelineQueue[str] = PipelineQueue()
        await q.put("hello")
        result = await q.get()
        assert result == "hello"

    @pytest.mark.asyncio
    async def test_sentinel_shutdown(self) -> None:
        q: PipelineQueue[int] = PipelineQueue()
        await q.put(1)
        await q.close()

        assert await q.get() == 1
        assert await q.get() is None

    @pytest.mark.asyncio
    async def test_async_for_stops_on_close(self) -> None:
        q: PipelineQueue[int] = PipelineQueue()
        await q.put(10)
        await q.put(20)
        await q.close()

        items: list[int] = []
        async for item in q:
            items.append(item)

        assert items == [10, 20]

    @pytest.mark.asyncio
    async def test_put_after_close_raises(self) -> None:
        q: PipelineQueue[str] = PipelineQueue()
        await q.close()

        with pytest.raises(RuntimeError, match="closed"):
            await q.put("x")

    @pytest.mark.asyncio
    async def test_multiple_consumers_see_sentinel(self) -> None:
        q: PipelineQueue[int] = PipelineQueue()
        await q.close()

        results = await asyncio.gather(q.get(), q.get())
        assert results == [None, None]
