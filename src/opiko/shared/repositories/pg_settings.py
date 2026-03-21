"""Repository for settings overrides and audit logging."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert as pg_insert

from opiko.ingest.repositories.pg_base import PgRepoBase
from opiko.shared.db.pg_models import SettingsAuditLogModel, SettingsOverrideModel


@dataclass(frozen=True, slots=True)
class SettingsOverrideRecord:
    """Deserialized settings override."""

    key: str
    value: Any
    category: str
    updated_at: datetime
    updated_by: str | None


class PgSettingsOverrideRepo(PgRepoBase):
    """CRUD + audit logging for settings overrides."""

    async def get_all(self) -> list[SettingsOverrideRecord]:
        """Load all overrides from the database."""
        async with self._session_scope() as session:
            result = await session.execute(
                select(SettingsOverrideModel)
            )
            rows = result.scalars().all()
            return [self._to_record(r) for r in rows]

    async def get(self, key: str) -> SettingsOverrideRecord | None:
        """Load a single override by key."""
        async with self._session_scope() as session:
            result = await session.execute(
                select(SettingsOverrideModel).where(
                    SettingsOverrideModel.key == key
                )
            )
            row = result.scalar_one_or_none()
            return self._to_record(row) if row else None

    async def upsert(
        self,
        key: str,
        value: Any,
        category: str,
        updated_by: str | None = None,
        reason: str | None = None,
    ) -> tuple[Any | None, Any]:
        """Insert or update an override and write an audit log entry.

        Returns (old_value, new_value).
        """
        wrapped = {"v": value}

        async with self._session_scope() as session:
            # Read existing
            result = await session.execute(
                select(SettingsOverrideModel).where(
                    SettingsOverrideModel.key == key
                )
            )
            existing = result.scalar_one_or_none()
            old_value = self._unwrap(existing.value) if existing else None
            old_wrapped = existing.value if existing else None

            # Upsert
            stmt = pg_insert(SettingsOverrideModel).values(
                key=key,
                value=wrapped,
                category=category,
                updated_by=updated_by,
            )
            stmt = stmt.on_conflict_do_update(
                index_elements=["key"],
                set_={
                    "value": wrapped,
                    "category": category,
                    "updated_by": updated_by,
                    "updated_at": SettingsOverrideModel.updated_at.default,
                },
            )
            await session.execute(stmt)

            # Audit log
            session.add(
                SettingsAuditLogModel(
                    key=key,
                    old_value=old_wrapped,
                    new_value=wrapped,
                    category=category,
                    changed_by=updated_by,
                    reason=reason,
                )
            )

            return old_value, value

    async def delete(
        self,
        key: str,
        deleted_by: str | None = None,
        reason: str | None = None,
    ) -> bool:
        """Remove an override and write an audit log entry.

        Returns True if a row was deleted.
        """
        async with self._session_scope() as session:
            # Read existing for audit
            result = await session.execute(
                select(SettingsOverrideModel).where(
                    SettingsOverrideModel.key == key
                )
            )
            existing = result.scalar_one_or_none()
            if existing is None:
                return False

            old_wrapped = existing.value
            category = existing.category

            await session.execute(
                delete(SettingsOverrideModel).where(
                    SettingsOverrideModel.key == key
                )
            )

            # Audit log: new_value records deletion
            session.add(
                SettingsAuditLogModel(
                    key=key,
                    old_value=old_wrapped,
                    new_value={"v": None, "_deleted": True},
                    category=category,
                    changed_by=deleted_by,
                    reason=reason or "Setting override removed",
                )
            )

            return True

    async def get_audit_log(
        self,
        key: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        """Retrieve audit log entries, optionally filtered by key."""
        async with self._session_scope() as session:
            stmt = select(SettingsAuditLogModel).order_by(
                SettingsAuditLogModel.created_at.desc()
            )
            if key:
                stmt = stmt.where(SettingsAuditLogModel.key == key)
            stmt = stmt.offset(offset).limit(limit)

            result = await session.execute(stmt)
            rows = result.scalars().all()
            return [
                {
                    "id": str(r.id),
                    "key": r.key,
                    "old_value": self._unwrap(r.old_value) if r.old_value else None,
                    "new_value": self._unwrap(r.new_value),
                    "category": r.category,
                    "changed_by": r.changed_by,
                    "reason": r.reason,
                    "created_at": r.created_at.isoformat() if r.created_at else None,
                }
                for r in rows
            ]

    @staticmethod
    def _unwrap(wrapped: dict | None) -> Any:
        """Unwrap a JSONB-stored value from {"v": <actual>}."""
        if wrapped is None:
            return None
        return wrapped.get("v")

    @staticmethod
    def _to_record(row: SettingsOverrideModel) -> SettingsOverrideRecord:
        return SettingsOverrideRecord(
            key=row.key,
            value=PgSettingsOverrideRepo._unwrap(row.value),
            category=row.category,
            updated_at=row.updated_at,
            updated_by=row.updated_by,
        )
