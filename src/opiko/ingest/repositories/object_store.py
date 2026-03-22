"""Object storage repository for raw document archival."""

from __future__ import annotations

import abc
from typing import Any

from loguru import logger

from opiko.shared.exceptions import StoreError


class BaseObjectStore(abc.ABC):
    """Abstract interface for S3-compatible object storage."""

    @abc.abstractmethod
    async def put(self, key: str, data: bytes, content_type: str) -> None:
        """Upload an object."""
        ...

    @abc.abstractmethod
    async def get(self, key: str) -> bytes:
        """Download an object."""
        ...

    @abc.abstractmethod
    async def delete(self, key: str) -> None:
        """Delete a single object."""
        ...

    @abc.abstractmethod
    async def delete_prefix(self, prefix: str) -> int:
        """Delete all objects with the given key prefix. Returns count deleted."""
        ...

    @abc.abstractmethod
    async def exists(self, key: str) -> bool:
        """Check whether an object exists."""
        ...

    @abc.abstractmethod
    async def health_check(self) -> bool:
        """Verify connectivity. Returns True or raises."""
        ...


class S3ObjectStore(BaseObjectStore):
    """S3-compatible object storage using aiobotocore."""

    def __init__(
        self,
        endpoint: str,
        access_key: str,
        secret_key: str,
        bucket: str,
        region: str,
    ) -> None:
        self._endpoint = endpoint
        self._access_key = access_key
        self._secret_key = secret_key
        self._bucket = bucket
        self._region = region

        import aiobotocore.session

        self._session = aiobotocore.session.AioSession()

    def _client(self) -> Any:
        """Create an S3 client context manager."""
        return self._session.create_client(
            "s3",
            endpoint_url=self._endpoint,
            aws_access_key_id=self._access_key,
            aws_secret_access_key=self._secret_key,
            region_name=self._region,
        )

    async def put(self, key: str, data: bytes, content_type: str) -> None:
        try:
            async with self._client() as client:
                await client.put_object(
                    Bucket=self._bucket,
                    Key=key,
                    Body=data,
                    ContentType=content_type,
                )
        except Exception as exc:
            raise StoreError(f"S3 put failed for {key}: {exc}") from exc

    async def get(self, key: str) -> bytes:
        try:
            async with self._client() as client:
                resp = await client.get_object(Bucket=self._bucket, Key=key)
                return await resp["Body"].read()
        except Exception as exc:
            raise StoreError(f"S3 get failed for {key}: {exc}") from exc

    async def delete(self, key: str) -> None:
        try:
            async with self._client() as client:
                await client.delete_object(Bucket=self._bucket, Key=key)
        except Exception as exc:
            raise StoreError(f"S3 delete failed for {key}: {exc}") from exc

    async def delete_prefix(self, prefix: str) -> int:
        deleted = 0
        try:
            async with self._client() as client:
                paginator = client.get_paginator("list_objects_v2")
                async for page in paginator.paginate(
                    Bucket=self._bucket, Prefix=prefix
                ):
                    contents = page.get("Contents", [])
                    if not contents:
                        continue
                    objects = [{"Key": obj["Key"]} for obj in contents]
                    await client.delete_objects(
                        Bucket=self._bucket,
                        Delete={"Objects": objects},
                    )
                    deleted += len(objects)
        except Exception as exc:
            logger.warning(
                "S3 delete_prefix partially failed at {deleted} objects: {error}",
                deleted=deleted,
                error=str(exc),
            )
        return deleted

    async def exists(self, key: str) -> bool:
        try:
            async with self._client() as client:
                await client.head_object(Bucket=self._bucket, Key=key)
                return True
        except Exception:
            return False

    async def health_check(self) -> bool:
        try:
            async with self._client() as client:
                await client.head_bucket(Bucket=self._bucket)
                return True
        except Exception as exc:
            raise StoreError(f"S3 health check failed: {exc}") from exc
