"""Pipeline API endpoints — run the retrieval pipeline end-to-end and inspect
per-stage traces.

Three endpoints back the frontend pipeline inspector:

* ``POST /pipeline/run`` — execute the pipeline for a query and return the full
  :class:`~opiko.pipeline.models.PipelineRun` (header + ordered stage traces).
* ``GET /pipeline/runs`` — paginated list of run *headers* (stages omitted).
* ``GET /pipeline/runs/{run_id}`` — a single run with stage traces merged from
  Mongo onto the PG header (the detail / replay view).
"""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from opiko.api.deps import (
    PipelineRunnerDep,
    PipelineRunRepoDep,
    PipelineTraceRepoDep,
)
from opiko.api.schemas import ErrorResponse
from opiko.pipeline.models import PipelineRun, PipelineRunConfig

router = APIRouter()


class PipelineRunRequest(BaseModel):
    """Request body for running the retrieval pipeline end-to-end."""

    query: str = Field(..., min_length=1, description="The search query to run.")
    collection: str | None = Field(
        default=None, description="Optional collection to scope retrieval."
    )
    top_k: int = Field(default=5, ge=1, description="Number of results to retrieve.")
    score_threshold: float = Field(
        default=0.3, ge=0.0, le=1.0, description="Minimum cosine similarity."
    )
    rerank_enabled: bool = Field(
        default=True, description="Whether to run the refine (rerank) stage."
    )


@router.post(
    "/run",
    response_model=PipelineRun,
    summary="Run the retrieval pipeline",
    description=(
        "Execute the retrieval pipeline (route → pre_retrieve → retrieve → "
        "refine) for a query and return the full run with per-stage traces."
    ),
    responses={422: {"model": ErrorResponse, "description": "Validation error."}},
)
async def run_pipeline(
    body: PipelineRunRequest,
    runner: PipelineRunnerDep,
) -> PipelineRun:
    """Run the pipeline for *body.query* and return the assembled run."""
    config = PipelineRunConfig(
        collection=body.collection,
        top_k=body.top_k,
        score_threshold=body.score_threshold,
        rerank_enabled=body.rerank_enabled,
    )
    return await runner.run(body.query, config)


@router.get(
    "/runs",
    response_model=list[PipelineRun],
    summary="List pipeline runs",
    description=(
        "Retrieve a paginated list of recent pipeline run headers, most recent "
        "first. Stage traces are omitted from the list view — fetch a single "
        "run to inspect its stages."
    ),
)
async def list_runs(
    pg_repo: PipelineRunRepoDep,
    limit: Annotated[
        int, Query(ge=1, le=100, description="Maximum number of runs to return.")
    ] = 20,
    offset: Annotated[int, Query(ge=0, description="Number of runs to skip.")] = 0,
) -> list[PipelineRun]:
    """List recent pipeline run headers (newest first)."""
    return await pg_repo.list(limit=limit, offset=offset)


@router.get(
    "/runs/{run_id}",
    response_model=PipelineRun,
    summary="Get a pipeline run with stage traces",
    description=(
        "Fetch a single pipeline run by id. The header is read from PostgreSQL "
        "and the per-stage traces are merged in from MongoDB."
    ),
    responses={404: {"model": ErrorResponse, "description": "Run not found."}},
)
async def get_run(
    run_id: uuid.UUID,
    pg_repo: PipelineRunRepoDep,
    mongo_repo: PipelineTraceRepoDep,
) -> PipelineRun:
    """Return a run header (PG) merged with its stage traces (Mongo)."""
    run = await pg_repo.get(run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="Pipeline run not found")

    stages = await mongo_repo.get(run_id)
    # PipelineRun is frozen — produce a new instance with the merged stages.
    return run.model_copy(update={"stages": stages})
