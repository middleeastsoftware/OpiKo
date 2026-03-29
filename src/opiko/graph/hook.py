"""Post-ingest hook that sends documents to the Knowledge Graph API."""

from __future__ import annotations

from pathlib import PurePosixPath
from typing import TYPE_CHECKING

import httpx
from loguru import logger

if TYPE_CHECKING:
    from opiko.ingest.models import IngestReport


class KnowledgeGraphIngestHook:
    """Fire-and-forget hook that triggers KG entity extraction after ingest.

    Parameters
    ----------
    kg_api_base_url:
        Base URL of the Knowledge Graph API (trailing slash stripped).
    kg_api_key:
        Value for the ``X-API-Key`` header.
    timeout:
        HTTP request timeout in seconds.
    """

    def __init__(
        self,
        kg_api_base_url: str,
        kg_api_key: str,
        timeout: float = 60.0,
    ) -> None:
        self._base_url = kg_api_base_url.rstrip("/")
        self._api_key = kg_api_key
        self._timeout = timeout

    async def __call__(
        self,
        source: str,
        content: str,
        report: IngestReport | None,
    ) -> None:
        """Send document content to the KG API for extraction.

        Any failure is logged and swallowed — never re-raised.
        """
        try:
            if not content or not content.strip():
                logger.debug("KG hook: empty content for {}, skipping", source)
                return

            filename = PurePosixPath(source).name
            payload = {
                "type": "text",
                "content": content,
                "filename": filename,
            }

            async with httpx.AsyncClient(timeout=self._timeout) as client:
                response = await client.post(
                    f"{self._base_url}/ingest",
                    json=payload,
                    headers={"X-API-Key": self._api_key},
                )
                response.raise_for_status()

            task_id = response.json().get("task_id", "unknown")
            logger.info(
                "KG hook: submitted {} → task_id={}",
                filename,
                task_id,
            )
        except Exception:
            logger.exception("KG ingest hook failed for source={}", source)
