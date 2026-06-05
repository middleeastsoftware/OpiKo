"""MCP resources — read-only data exposed by URI."""

from __future__ import annotations

import json

from fastmcp import Context

from opiko.mcp.server import mcp


@mcp.resource("opiko://health")
async def health_resource(ctx: Context) -> str:
    """Current health status of all storage backends."""
    request_context = ctx.request_context
    assert request_context is not None  # always set within a request
    conn = request_context.lifespan_context["conn"]
    from opiko.health import HealthChecker

    checker = HealthChecker(conn)
    report = await checker.check_all()
    return json.dumps(
        {
            "overall_healthy": report.overall_healthy,
            "stores": [
                {
                    "name": s.name,
                    "healthy": s.healthy,
                    "latency_ms": round(s.latency_ms, 1),
                }
                for s in report.stores
            ],
        },
        indent=2,
    )


@mcp.resource("opiko://collections")
async def collections_resource(ctx: Context) -> str:
    """All document collections with counts."""
    request_context = ctx.request_context
    assert request_context is not None  # always set within a request
    conn = request_context.lifespan_context["conn"]
    from sqlalchemy import func, select

    from opiko.ingest.db.pg_models import DocumentModel

    async with conn.pg_session_factory() as session:
        result = await session.execute(
            select(
                DocumentModel.collection,
                func.count(DocumentModel.id).label("count"),
            ).group_by(DocumentModel.collection)
        )
        collections = [
            {"collection": row.collection, "documents": row.count}
            for row in result.all()
        ]
    return json.dumps(collections, indent=2)
