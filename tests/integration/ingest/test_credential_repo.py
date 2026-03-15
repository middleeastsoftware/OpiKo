"""Integration tests for PgCredentialRepo with real PostgreSQL."""

from __future__ import annotations

import pytest
from cryptography.fernet import Fernet

from opiko.ingest.repositories.pg_credential import (
    PgCredentialRepo,
)


@pytest.fixture
def encryption_key() -> str:
    return Fernet.generate_key().decode("utf-8")


@pytest.fixture
def repo(pg_session_factory, encryption_key: str) -> PgCredentialRepo:  # type: ignore[no-untyped-def]
    return PgCredentialRepo(pg_session_factory, encryption_key)


async def test_store_and_get(repo: PgCredentialRepo) -> None:
    await repo.store("openai", "prod-key", "sk-secret-123")
    value = await repo.get_value("openai", "prod-key")
    assert value == "sk-secret-123"


async def test_get_returns_none_for_missing(
    repo: PgCredentialRepo,
) -> None:
    value = await repo.get_value("nonexistent")
    assert value is None


async def test_upsert_overwrites(repo: PgCredentialRepo) -> None:
    await repo.store("openai", "key1", "old-value")
    await repo.store("openai", "key1", "new-value")
    value = await repo.get_value("openai", "key1")
    assert value == "new-value"


async def test_list_no_decrypted_values(
    repo: PgCredentialRepo,
) -> None:
    await repo.store("openai", "k1", "secret")
    creds = await repo.list_credentials(provider="openai")
    assert len(creds) >= 1
    for c in creds:
        assert "encrypted_value" not in c
        assert c["provider"] == "openai"


async def test_deactivate(repo: PgCredentialRepo) -> None:
    await repo.store("openai", "deact", "value")
    await repo.deactivate("openai", "deact")
    # get_value only returns active credentials
    value = await repo.get_value("openai", "deact")
    assert value is None


async def test_delete(repo: PgCredentialRepo) -> None:
    await repo.store("cohere", "del-key", "val")
    await repo.delete("cohere", "del-key")
    value = await repo.get_value("cohere", "del-key")
    assert value is None


async def test_get_first_active_for_provider(
    repo: PgCredentialRepo,
) -> None:
    await repo.store("openai", "first", "key-1")
    await repo.store("openai", "second", "key-2")
    # Without specifying name, returns first active
    value = await repo.get_value("openai")
    assert value in ("key-1", "key-2")
