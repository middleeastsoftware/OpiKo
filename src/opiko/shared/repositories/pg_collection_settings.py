"""Repository for per-collection settings overrides."""

from __future__ import annotations

from typing import Any, cast

from sqlalchemy import CursorResult, delete, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.sql import func

from opiko.ingest.repositories.pg_base import PgRepoBase
from opiko.shared.db.pg_models import CollectionSettingModel


class PgCollectionSettingsRepo(PgRepoBase):
    """CRUD for per-collection settings stored in ``collection_settings``."""

    async def get_all(self, collection: str) -> dict[str, Any]:
        """Get all settings for a collection as a flat dict.

        Values are unwrapped from the ``{"v": ...}`` JSONB envelope.
        """
        async with self._session_scope() as session:
            result = await session.execute(
                select(CollectionSettingModel).where(
                    CollectionSettingModel.collection == collection
                )
            )
            rows = result.scalars().all()
            return {row.key: self._unwrap(row.value) for row in rows}

    async def get(self, collection: str, key: str) -> Any | None:
        """Get a single setting value, or ``None`` if not set."""
        async with self._session_scope() as session:
            result = await session.execute(
                select(CollectionSettingModel).where(
                    CollectionSettingModel.collection == collection,
                    CollectionSettingModel.key == key,
                )
            )
            row = result.scalar_one_or_none()
            return self._unwrap(row.value) if row else None

    async def set(self, collection: str, key: str, value: Any) -> None:
        """Set a setting value (upsert).

        The value is wrapped in a ``{"v": ...}`` envelope for safe JSONB
        storage of scalars.
        """
        wrapped = {"v": value}
        async with self._session_scope() as session:
            stmt = pg_insert(CollectionSettingModel).values(
                collection=collection,
                key=key,
                value=wrapped,
            )
            stmt = stmt.on_conflict_do_update(
                index_elements=["collection", "key"],
                set_={"value": wrapped, "updated_at": func.now()},
            )
            await session.execute(stmt)

    async def set_many(self, collection: str, settings: dict[str, Any]) -> None:
        """Set multiple settings at once."""
        async with self._session_scope() as session:
            for key, value in settings.items():
                wrapped = {"v": value}
                stmt = pg_insert(CollectionSettingModel).values(
                    collection=collection,
                    key=key,
                    value=wrapped,
                )
                stmt = stmt.on_conflict_do_update(
                    index_elements=["collection", "key"],
                    set_={"value": wrapped, "updated_at": func.now()},
                )
                await session.execute(stmt)

    async def delete(self, collection: str, key: str) -> bool:
        """Remove a collection setting (reverts to global).

        Returns ``True`` if a row was deleted.
        """
        async with self._session_scope() as session:
            result = await session.execute(
                delete(CollectionSettingModel).where(
                    CollectionSettingModel.collection == collection,
                    CollectionSettingModel.key == key,
                )
            )
            return cast("CursorResult[Any]", result).rowcount > 0

    async def delete_all(self, collection: str) -> int:
        """Remove all settings for a collection.

        Returns the number of rows deleted.
        """
        async with self._session_scope() as session:
            result = await session.execute(
                delete(CollectionSettingModel).where(
                    CollectionSettingModel.collection == collection,
                )
            )
            return cast("CursorResult[Any]", result).rowcount

    @staticmethod
    def _unwrap(wrapped: dict | None) -> Any:
        """Unwrap a JSONB-stored value from ``{"v": <actual>}``."""
        if wrapped is None:
            return None
        return wrapped.get("v")
