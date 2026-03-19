"""PostgreSQL repository for encrypted credentials."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime

from cryptography.fernet import Fernet
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from opiko.ingest.db.pg_models import CredentialModel
from opiko.ingest.repositories.pg_base import PgRepoBase


@dataclass(frozen=True, slots=True)
class CredentialRecord:
    """Decrypted credential with optional base URL."""

    api_key: str
    base_url: str | None = None


class PgCredentialRepo(PgRepoBase):
    """CRUD for encrypted API credentials in PostgreSQL."""

    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        encryption_key: str,
    ) -> None:
        super().__init__(session_factory)
        self._fernet = Fernet(encryption_key.encode("utf-8"))

    def _encrypt(self, value: str) -> str:
        return self._fernet.encrypt(
            value.encode("utf-8"),
        ).decode("utf-8")

    def _decrypt(self, token: str) -> str:
        return self._fernet.decrypt(
            token.encode("utf-8"),
        ).decode("utf-8")

    async def store(
        self,
        provider: str,
        name: str,
        raw_value: str,
        *,
        base_url: str | None = None,
        session: AsyncSession | None = None,
    ) -> None:
        """Encrypt and store a credential (upsert)."""
        encrypted = self._encrypt(raw_value)
        async with self._session_scope(session) as s:
            stmt = select(CredentialModel).where(
                CredentialModel.provider == provider,
                CredentialModel.name == name,
            )
            existing = await s.scalar(stmt)
            if existing is not None:
                existing.encrypted_value = encrypted
                existing.base_url = base_url
                existing.updated_at = datetime.now(UTC)
            else:
                model = CredentialModel(
                    id=uuid.uuid4(),
                    provider=provider,
                    name=name,
                    encrypted_value=encrypted,
                    base_url=base_url,
                )
                s.add(model)
            await s.flush()

    async def get_value(
        self,
        provider: str,
        name: str | None = None,
        *,
        session: AsyncSession | None = None,
    ) -> str | None:
        """Decrypt and return a credential value.

        If *name* is None, returns the first active credential
        for *provider*.
        """
        async with self._session_scope(session) as s:
            stmt = select(CredentialModel).where(
                CredentialModel.provider == provider,
                CredentialModel.is_active.is_(True),
            )
            if name is not None:
                stmt = stmt.where(
                    CredentialModel.name == name,
                )
            stmt = stmt.limit(1)
            model = await s.scalar(stmt)
            if model is None:
                return None

            now = datetime.now(UTC)
            await s.execute(
                update(CredentialModel)
                .where(CredentialModel.id == model.id)
                .values(last_accessed_at=now),
            )
            return self._decrypt(model.encrypted_value)

    async def get_credential(
        self,
        provider: str,
        name: str | None = None,
        *,
        session: AsyncSession | None = None,
    ) -> CredentialRecord | None:
        """Decrypt and return a full credential record.

        If *name* is None, returns the first active credential
        for *provider*.
        """
        async with self._session_scope(session) as s:
            stmt = select(CredentialModel).where(
                CredentialModel.provider == provider,
                CredentialModel.is_active.is_(True),
            )
            if name is not None:
                stmt = stmt.where(
                    CredentialModel.name == name,
                )
            stmt = stmt.limit(1)
            model = await s.scalar(stmt)
            if model is None:
                return None

            now = datetime.now(UTC)
            await s.execute(
                update(CredentialModel)
                .where(CredentialModel.id == model.id)
                .values(last_accessed_at=now),
            )
            return CredentialRecord(
                api_key=self._decrypt(model.encrypted_value),
                base_url=model.base_url,
            )

    async def list_credentials(
        self,
        provider: str | None = None,
        *,
        session: AsyncSession | None = None,
    ) -> list[dict[str, object]]:
        """Return metadata for credentials (no decrypted values)."""
        async with self._session_scope(session) as s:
            stmt = select(CredentialModel)
            if provider is not None:
                stmt = stmt.where(
                    CredentialModel.provider == provider,
                )
            stmt = stmt.order_by(CredentialModel.provider)
            results = await s.scalars(stmt)
            return [
                {
                    "id": str(m.id),
                    "provider": m.provider,
                    "name": m.name,
                    "is_active": m.is_active,
                    "base_url": m.base_url,
                    "created_at": m.created_at,
                    "last_accessed_at": m.last_accessed_at,
                }
                for m in results
            ]

    async def delete(
        self,
        provider: str,
        name: str,
        *,
        session: AsyncSession | None = None,
    ) -> None:
        """Delete a credential."""
        async with self._session_scope(session) as s:
            stmt = delete(CredentialModel).where(
                CredentialModel.provider == provider,
                CredentialModel.name == name,
            )
            await s.execute(stmt)

    async def deactivate(
        self,
        provider: str,
        name: str,
        *,
        session: AsyncSession | None = None,
    ) -> None:
        """Soft-disable a credential."""
        async with self._session_scope(session) as s:
            stmt = (
                update(CredentialModel)
                .where(
                    CredentialModel.provider == provider,
                    CredentialModel.name == name,
                )
                .values(is_active=False)
            )
            await s.execute(stmt)
