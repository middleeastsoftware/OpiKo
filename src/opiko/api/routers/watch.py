"""Watch management endpoints for file system watchers."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import os
import uuid
from datetime import UTC, datetime
from pathlib import Path

from fastapi import APIRouter, HTTPException

from opiko.api.schemas import WatchRequest, WatchResponse

router = APIRouter()

logger = logging.getLogger("opiko.watch")

# Active watcher registry: id -> { metadata + task }
_active_watchers: dict[str, dict] = {}


async def _watch_loop(
    watch_id: str,
    path: str,
    recursive: bool,
) -> None:
    """Poll filesystem for mtime changes.

    First scan records current mtimes without triggering events.
    Subsequent scans detect modifications and log them.
    """
    seen_mtimes: dict[str, float] = {}
    first_scan = True

    while True:
        try:
            if recursive:
                entries = (
                    os.path.join(root, fname)
                    for root, _dirs, files in os.walk(path)
                    for fname in files
                )
            else:
                entries = (
                    os.path.join(path, fname)
                    for fname in os.listdir(path)
                    if os.path.isfile(os.path.join(path, fname))
                )

            for fpath in entries:
                try:
                    mtime = os.path.getmtime(fpath)
                except OSError:
                    continue

                prev = seen_mtimes.get(fpath)
                if prev is None:
                    # Record on first encounter; only trigger on subsequent scans
                    seen_mtimes[fpath] = mtime
                    if not first_scan:
                        logger.info(
                            "New file detected: %s (watcher %s)", fpath, watch_id
                        )
                elif mtime > prev:
                    seen_mtimes[fpath] = mtime
                    logger.info("File changed: %s (watcher %s)", fpath, watch_id)

            first_scan = False

        except asyncio.CancelledError:
            raise
        except Exception:
            logger.error("Watch error in watcher %s", watch_id, exc_info=True)

        await asyncio.sleep(2)


@router.post(
    "/watch",
    response_model=WatchResponse,
    summary="Start watching a directory",
    description="Register a new file system watcher for the given directory path.",
)
async def start_watch(req: WatchRequest) -> WatchResponse:
    """Start watching a directory for changes."""
    path = Path(req.path)
    if not path.exists() or not path.is_dir():
        raise HTTPException(status_code=400, detail=f"Directory not found: {req.path}")

    watch_id = str(uuid.uuid4())

    task = asyncio.create_task(
        _watch_loop(watch_id, req.path, req.recursive),
        name=f"watcher-{watch_id}",
    )

    entry = {
        "id": watch_id,
        "path": req.path,
        "collection": req.collection,
        "profile": req.profile,
        "recursive": req.recursive,
        "status": "running",
        "created_at": datetime.now(UTC).isoformat(),
        "task": task,
    }
    _active_watchers[watch_id] = entry

    return WatchResponse(
        id=watch_id,
        path=req.path,
        collection=req.collection,
        status="running",
        created_at=entry["created_at"],
    )


@router.get(
    "/watch",
    response_model=list[WatchResponse],
    summary="List active watchers",
    description="Return all currently registered file system watchers.",
)
async def list_watches() -> list[WatchResponse]:
    """List all active watchers."""
    return [
        WatchResponse(
            id=w["id"],
            path=w["path"],
            collection=w["collection"],
            status="running" if not w["task"].done() else "stopped",
            created_at=w["created_at"],
        )
        for w in _active_watchers.values()
    ]


@router.get(
    "/watch/{watch_id}",
    response_model=WatchResponse,
    summary="Get a specific watcher",
    description="Return details for a single watcher by its ID.",
)
async def get_watch(watch_id: str) -> WatchResponse:
    """Get a specific watcher."""
    if watch_id not in _active_watchers:
        raise HTTPException(status_code=404, detail="Watcher not found")
    w = _active_watchers[watch_id]
    return WatchResponse(
        id=w["id"],
        path=w["path"],
        collection=w["collection"],
        status="running" if not w["task"].done() else "stopped",
        created_at=w["created_at"],
    )


@router.delete(
    "/watch/{watch_id}",
    summary="Stop a watcher",
    description="Remove and stop a running file system watcher.",
)
async def stop_watch(watch_id: str) -> dict:
    """Stop a running watcher."""
    if watch_id not in _active_watchers:
        raise HTTPException(status_code=404, detail="Watcher not found")
    w = _active_watchers.pop(watch_id)
    w["task"].cancel()
    with contextlib.suppress(asyncio.CancelledError):
        await w["task"]
    return {"message": "Watcher stopped", "id": watch_id}
