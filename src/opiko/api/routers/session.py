"""Session management API endpoints."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query

from opiko.api.deps import ConnDep, SettingsDep, SettingsResolverDep
from opiko.api.schemas import (
    ErrorResponse,
    SessionCreateRequest,
    SessionDetailResponse,
    SessionInfoResponse,
    SessionTurnResponse,
)
from opiko.session.models import SessionCreate
from opiko.session.repository import PgSessionRepo
from opiko.session.service import SessionService
from opiko.shared.exceptions import SessionError

router = APIRouter()


def _get_session_service(conn: ConnDep) -> SessionService:
    repo = PgSessionRepo(conn.pg_session_factory)
    return SessionService(repo)


SessionServiceDep = Annotated[SessionService, Depends(_get_session_service)]


@router.post(
    "/",
    response_model=SessionInfoResponse,
    summary="Create session",
    description="Create a new conversation session for context-aware search.",
    status_code=201,
    responses={400: {"model": ErrorResponse}},
)
async def create_session(
    body: SessionCreateRequest,
    svc: SessionServiceDep,
    settings: SettingsDep,
    sr: SettingsResolverDep,
) -> SessionInfoResponse:
    """Create a new conversation session."""
    effective = sr if sr is not None else settings
    req = SessionCreate(
        collection=body.collection,
        metadata=body.metadata or {},
        ttl_minutes=body.ttl_minutes,
    )
    info = await svc.create_session(
        req, default_ttl_minutes=effective.session_ttl_minutes
    )
    return SessionInfoResponse(
        session_id=info.id,
        status=info.status,
        collection=info.collection,
        turn_count=info.turn_count,
        created_at=info.created_at,
        updated_at=info.updated_at,
        expires_at=info.expires_at,
        metadata=info.metadata,
    )


@router.get(
    "/",
    response_model=list[SessionInfoResponse],
    summary="List sessions",
    description="List conversation sessions, optionally filtered by status.",
)
async def list_sessions(
    svc: SessionServiceDep,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
    active_only: bool = True,
) -> list[SessionInfoResponse]:
    """List sessions."""
    sessions = await svc.list_sessions(
        limit=limit, offset=offset, active_only=active_only
    )
    return [
        SessionInfoResponse(
            session_id=s.id,
            status=s.status,
            collection=s.collection,
            turn_count=s.turn_count,
            created_at=s.created_at,
            updated_at=s.updated_at,
            expires_at=s.expires_at,
            metadata=s.metadata,
        )
        for s in sessions
    ]


@router.get(
    "/{session_id}",
    response_model=SessionDetailResponse,
    summary="Get session detail",
    description="Get session details including recent conversation turns.",
    responses={404: {"model": ErrorResponse}},
)
async def get_session(
    session_id: uuid.UUID,
    svc: SessionServiceDep,
) -> SessionDetailResponse:
    """Get session detail with turns."""
    try:
        detail = await svc.get_session(session_id)
    except SessionError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return SessionDetailResponse(
        session_id=detail.id,
        status=detail.status,
        collection=detail.collection,
        turn_count=detail.turn_count,
        created_at=detail.created_at,
        updated_at=detail.updated_at,
        expires_at=detail.expires_at,
        metadata=detail.metadata,
        turns=[
            SessionTurnResponse(
                turn_index=t.turn_index,
                query_text=t.query_text,
                rewritten_query=t.rewritten_query,
                result_summary=t.result_summary,
                result_chunk_ids=t.result_chunk_ids,
                created_at=t.created_at,
            )
            for t in detail.turns
        ],
    )


@router.post(
    "/{session_id}/close",
    response_model=SessionInfoResponse,
    summary="Close session",
    description="Close an active session. Closed sessions retain their history.",
    responses={
        404: {"model": ErrorResponse},
        409: {"model": ErrorResponse},
    },
)
async def close_session(
    session_id: uuid.UUID,
    svc: SessionServiceDep,
) -> SessionInfoResponse:
    """Close an active session."""
    try:
        info = await svc.close_session(session_id)
    except SessionError as exc:
        status = 404 if "not found" in str(exc) else 409
        raise HTTPException(status_code=status, detail=str(exc)) from exc
    return SessionInfoResponse(
        session_id=info.id,
        status=info.status,
        collection=info.collection,
        turn_count=info.turn_count,
        created_at=info.created_at,
        updated_at=info.updated_at,
        expires_at=info.expires_at,
        metadata=info.metadata,
    )
