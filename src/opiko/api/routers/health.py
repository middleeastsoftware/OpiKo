"""Health check endpoint."""

from __future__ import annotations

import asyncio
import time

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from loguru import logger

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
    start_time = time.perf_counter()
    checker = HealthChecker(conn)
    try:
        report = await asyncio.wait_for(
            checker.check_all(),
            timeout=settings.health_check_timeout,
        )
    except TimeoutError:
        elapsed_ms = (time.perf_counter() - start_time) * 1000
        logger.info("health_check_completed", extra={"response_time_ms": elapsed_ms, "status": "timeout"})
        return JSONResponse(
            content={"stores": [], "overall_healthy": False},
            status_code=503,
        )
    elapsed_ms = (time.perf_counter() - start_time) * 1000
    status_code = 200 if report.overall_healthy else 503
    data = report.model_dump()
    data["overall_healthy"] = report.overall_healthy
    logger.info("health_check_completed", extra={"response_time_ms": elapsed_ms, "status": status_code})
    return JSONResponse(content=data, status_code=status_code)
