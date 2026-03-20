"""Watch management endpoints for file system watchers."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException

from opiko.api.schemas import WatchRequest, WatchResponse

router = APIRouter()

# In-memory registry of active watchers
_active_watchers: dict[str, dict] = {}


@router.post(
    "/watch",
    response_model=WatchResponse,
    summary="Start watching a directory",
    description="Register a new file system watcher for the given directory path.",
)
async def start_watch(req: WatchRequest) -> WatchResponse:
    """Start watching a directory for changes."""
    watch_id = str(uuid.uuid4())
    entry = {
        "id": watch_id,
        "path": req.path,
        "collection": req.collection,
        "status": "running",
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    _active_watchers[watch_id] = entry
    return WatchResponse(**entry)


@router.get(
    "/watch",
    response_model=list[WatchResponse],
    summary="List active watchers",
    description="Return all currently registered file system watchers.",
)
async def list_watches() -> list[WatchResponse]:
    """List all active watchers."""
    return [WatchResponse(**w) for w in _active_watchers.values()]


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
    return WatchResponse(**_active_watchers[watch_id])


@router.delete(
    "/watch/{watch_id}",
    summary="Stop a watcher",
    description="Remove and stop a running file system watcher.",
)
async def stop_watch(watch_id: str) -> dict:
    """Stop a running watcher."""
    if watch_id not in _active_watchers:
        raise HTTPException(status_code=404, detail="Watcher not found")
    del _active_watchers[watch_id]
    return {"message": "Watcher stopped", "id": watch_id}
