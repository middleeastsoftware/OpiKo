"""Health check endpoint."""

from __future__ import annotations

import asyncio

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from opiko.api.deps import ConnDep, SettingsDep
from opiko.api.schemas import HealthResponse
from opiko.health import HealthChecker

router = APIRouter()


@router.get(
    "/health",
    response_model=HealthResponse,
    summary="Check storage backend health",
    description=(
        "Ping PostgreSQL, MongoDB, and Qdrant to verify connectivity.\n\n"
        "Returns **200** if all stores are reachable, **503** if any store is down."
    ),
    responses={
        503: {
            "model": HealthResponse,
            "description": "One or more stores are unreachable.",
        },
    },
)
async def health_check(
    conn: ConnDep,
    settings: SettingsDep,
    request: Request,
) -> JSONResponse:
    """Check connectivity to all storage backends."""
    checker = HealthChecker(conn)
    try:
        report = await asyncio.wait_for(
            checker.check_all(),
            timeout=settings.health_check_timeout,
        )
    except TimeoutError:
        return JSONResponse(
            content={"stores": [], "overall_healthy": False},
            status_code=503,
        )
    status_code = 200 if report.overall_healthy else 503
    data = report.model_dump()
    data["overall_healthy"] = report.overall_healthy
    return JSONResponse(content=data, status_code=status_code)
