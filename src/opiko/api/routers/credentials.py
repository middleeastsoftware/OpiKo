"""Credentials CRUD and provider validation endpoints."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query

from opiko.api.deps import ConnDep, ResolverDep, SettingsDep
from opiko.api.schemas import (
    CredentialMetadata,
    CredentialStoreRequest,
    CredentialValidateRequest,
    CredentialValidateResponse,
    ErrorResponse,
)
from opiko.api.validators import ProviderValidator
from opiko.ingest.repositories.pg_credential import PgCredentialRepo

router = APIRouter()

# ---------------------------------------------------------------------------
# Dependencies
# ---------------------------------------------------------------------------


def require_encryption_key(settings: SettingsDep) -> str:
    """Guard: 503 if no encryption key is configured."""
    if not settings.credential_encryption_key:
        raise HTTPException(
            status_code=503,
            detail="credential_encryption_key not configured",
        )
    return settings.credential_encryption_key


EncKeyDep = Annotated[str, Depends(require_encryption_key)]


def get_credential_repo(conn: ConnDep, enc_key: EncKeyDep) -> PgCredentialRepo:
    """Build a PgCredentialRepo with the encryption key."""
    return PgCredentialRepo(conn.pg_session_factory, enc_key)


CredentialRepoDep = Annotated[PgCredentialRepo, Depends(get_credential_repo)]

# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------


@router.post(
    "",
    response_model=CredentialMetadata,
    status_code=201,
    summary="Store a credential",
    description="Encrypt and upsert a provider API key.",
    responses={503: {"description": "Encryption key not configured."}},
)
async def store_credential(
    body: CredentialStoreRequest,
    repo: CredentialRepoDep,
) -> CredentialMetadata:
    await repo.store(body.provider, body.name, body.value, base_url=body.base_url)
    rows = await repo.list_credentials(provider=body.provider)
    row = next((r for r in rows if r["name"] == body.name), None)
    if row is None:
        raise HTTPException(
            status_code=500,
            detail="Credential not found after creation",
        )
    return CredentialMetadata(**row)


@router.get(
    "",
    response_model=list[CredentialMetadata],
    summary="List credentials",
    description="Return metadata for all credentials (no decrypted values).",
    responses={503: {"description": "Encryption key not configured."}},
)
async def list_credentials(
    repo: CredentialRepoDep,
    provider: str | None = Query(None, description="Filter by provider name."),
) -> list[CredentialMetadata]:
    rows = await repo.list_credentials(provider=provider)
    return [CredentialMetadata(**r) for r in rows]


@router.delete(
    "/{provider}/{name}",
    status_code=204,
    summary="Delete a credential",
    description="Hard-delete a credential by provider and name.",
    responses={503: {"description": "Encryption key not configured."}},
)
async def delete_credential(
    provider: str,
    name: str,
    repo: CredentialRepoDep,
) -> None:
    await repo.delete(provider, name)


@router.patch(
    "/{provider}/{name}/deactivate",
    response_model=CredentialMetadata,
    summary="Deactivate a credential",
    description="Soft-disable a credential without deleting it.",
    responses={
        404: {"model": ErrorResponse, "description": "Credential not found."},
        503: {"description": "Encryption key not configured."},
    },
)
async def deactivate_credential(
    provider: str,
    name: str,
    repo: CredentialRepoDep,
) -> CredentialMetadata:
    await repo.deactivate(provider, name)
    rows = await repo.list_credentials(provider=provider)
    row = next((r for r in rows if r["name"] == name), None)
    if row is None:
        raise HTTPException(status_code=404, detail="Credential not found.")
    return CredentialMetadata(**row)


@router.post(
    "/validate",
    response_model=CredentialValidateResponse,
    summary="Validate a provider credential",
    description=(
        "Test a credential with a real API call. "
        "If credential_name is provided, looks up the key from the DB; "
        "otherwise the resolver chain (DB → env) is used."
    ),
    responses={
        400: {"model": ErrorResponse, "description": "Unsupported provider."},
        503: {"model": ErrorResponse, "description": "Encryption key not configured."},
    },
)
async def validate_credential(
    body: CredentialValidateRequest,
    conn: ConnDep,
    settings: SettingsDep,
    resolver: ResolverDep,
) -> CredentialValidateResponse:
    api_key: str | None = None

    if body.credential_name is not None:
        enc_key = settings.credential_encryption_key
        if not enc_key:
            raise HTTPException(
                status_code=503,
                detail="credential_encryption_key not configured",
            )
        repo = PgCredentialRepo(conn.pg_session_factory, enc_key)
        api_key = await repo.get_value(body.provider, body.credential_name)

    validator = ProviderValidator()
    result = await validator.validate(body.provider, api_key, resolver)

    if not result.success and result.error and result.error.startswith("Unsupported"):
        raise HTTPException(status_code=400, detail=result.error)

    return result
