"""Unit tests for S3ObjectStore with mocked aiobotocore."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest

from opiko.ingest.repositories.object_store import S3ObjectStore
from opiko.shared.exceptions import StoreError


@pytest.fixture
def mock_client() -> AsyncMock:
    client = AsyncMock()
    client.put_object = AsyncMock()
    client.get_object = AsyncMock()
    client.delete_object = AsyncMock()
    client.head_object = AsyncMock()
    client.head_bucket = AsyncMock()
    client.delete_objects = AsyncMock()
    return client


@pytest.fixture
def store(mock_client: AsyncMock) -> S3ObjectStore:
    """Create an S3ObjectStore with a mocked session."""
    s3 = S3ObjectStore(
        endpoint="http://localhost:3900",
        access_key="test-key",
        secret_key="test-secret",
        bucket="test-bucket",
        region="garage",
    )

    # Replace the real session with a mock that yields our mock_client
    mock_session = MagicMock()
    cm = AsyncMock()
    cm.__aenter__.return_value = mock_client
    cm.__aexit__.return_value = False
    mock_session.create_client.return_value = cm
    s3._session = mock_session

    return s3


async def test_put_success(store: S3ObjectStore, mock_client: AsyncMock) -> None:
    await store.put("docs/test.pdf", b"pdf-data", "application/pdf")
    mock_client.put_object.assert_awaited_once_with(
        Bucket="test-bucket",
        Key="docs/test.pdf",
        Body=b"pdf-data",
        ContentType="application/pdf",
    )


async def test_put_failure_raises_store_error(
    store: S3ObjectStore,
    mock_client: AsyncMock,
) -> None:
    mock_client.put_object.side_effect = RuntimeError("connection refused")
    with pytest.raises(StoreError, match="S3 put failed"):
        await store.put("key", b"data", "text/plain")


async def test_get_success(store: S3ObjectStore, mock_client: AsyncMock) -> None:
    body_mock = AsyncMock()
    body_mock.read.return_value = b"file-content"
    mock_client.get_object.return_value = {"Body": body_mock}

    result = await store.get("docs/test.pdf")
    assert result == b"file-content"
    mock_client.get_object.assert_awaited_once_with(
        Bucket="test-bucket",
        Key="docs/test.pdf",
    )


async def test_get_failure_raises_store_error(
    store: S3ObjectStore,
    mock_client: AsyncMock,
) -> None:
    mock_client.get_object.side_effect = RuntimeError("not found")
    with pytest.raises(StoreError, match="S3 get failed"):
        await store.get("missing-key")


async def test_delete_success(store: S3ObjectStore, mock_client: AsyncMock) -> None:
    await store.delete("docs/test.pdf")
    mock_client.delete_object.assert_awaited_once_with(
        Bucket="test-bucket",
        Key="docs/test.pdf",
    )


async def test_delete_failure_raises_store_error(
    store: S3ObjectStore,
    mock_client: AsyncMock,
) -> None:
    mock_client.delete_object.side_effect = RuntimeError("access denied")
    with pytest.raises(StoreError, match="S3 delete failed"):
        await store.delete("key")


async def test_exists_true(store: S3ObjectStore, mock_client: AsyncMock) -> None:
    result = await store.exists("docs/test.pdf")
    assert result is True
    mock_client.head_object.assert_awaited_once_with(
        Bucket="test-bucket",
        Key="docs/test.pdf",
    )


async def test_exists_false(store: S3ObjectStore, mock_client: AsyncMock) -> None:
    mock_client.head_object.side_effect = RuntimeError("404")
    result = await store.exists("missing-key")
    assert result is False


async def test_health_check_success(
    store: S3ObjectStore,
    mock_client: AsyncMock,
) -> None:
    result = await store.health_check()
    assert result is True
    mock_client.head_bucket.assert_awaited_once_with(Bucket="test-bucket")


async def test_health_check_failure(
    store: S3ObjectStore,
    mock_client: AsyncMock,
) -> None:
    mock_client.head_bucket.side_effect = RuntimeError("unreachable")
    with pytest.raises(StoreError, match="S3 health check failed"):
        await store.health_check()
