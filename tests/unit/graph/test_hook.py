"""Tests for opiko.graph.hook."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from opiko.graph.hook import KnowledgeGraphIngestHook


class TestKnowledgeGraphIngestHook:
    def test_strips_trailing_slash(self) -> None:
        hook = KnowledgeGraphIngestHook(
            kg_api_base_url="http://localhost:8000/",
            kg_api_key="key",
        )
        assert hook._base_url == "http://localhost:8000"

    async def test_empty_content_returns_immediately(self) -> None:
        hook = KnowledgeGraphIngestHook(
            kg_api_base_url="http://localhost:8000",
            kg_api_key="key",
        )
        # Should not make any HTTP call for empty content
        with patch("opiko.graph.hook.httpx") as mock_httpx:
            await hook("source.txt", "", None)
            mock_httpx.AsyncClient.assert_not_called()

    async def test_blank_content_returns_immediately(self) -> None:
        hook = KnowledgeGraphIngestHook(
            kg_api_base_url="http://localhost:8000",
            kg_api_key="key",
        )
        with patch("opiko.graph.hook.httpx") as mock_httpx:
            await hook("source.txt", "   ", None)
            mock_httpx.AsyncClient.assert_not_called()

    @patch("opiko.graph.hook.httpx.AsyncClient")
    async def test_sends_correct_payload(self, mock_client_cls: MagicMock) -> None:
        mock_response = MagicMock()
        mock_response.raise_for_status = MagicMock()
        mock_response.json.return_value = {"task_id": "abc-123"}

        mock_client = AsyncMock()
        mock_client.post = AsyncMock(return_value=mock_response)
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=False)
        mock_client_cls.return_value = mock_client

        hook = KnowledgeGraphIngestHook(
            kg_api_base_url="http://localhost:8000",
            kg_api_key="test-key",
        )
        await hook("/data/docs/report.pdf", "document content", None)

        mock_client.post.assert_called_once()
        call_args = mock_client.post.call_args
        assert call_args[0][0] == "http://localhost:8000/ingest"
        assert call_args[1]["json"] == {
            "type": "text",
            "content": "document content",
            "filename": "report.pdf",
        }
        assert call_args[1]["headers"] == {"X-API-Key": "test-key"}

    @patch("opiko.graph.hook.httpx.AsyncClient")
    async def test_failure_never_propagates(self, mock_client_cls: MagicMock) -> None:
        """Hook failures must NEVER propagate — catch all exceptions, log, return."""
        mock_client = AsyncMock()
        mock_client.post = AsyncMock(side_effect=ConnectionError("KG API down"))
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=False)
        mock_client_cls.return_value = mock_client

        hook = KnowledgeGraphIngestHook(
            kg_api_base_url="http://localhost:8000",
            kg_api_key="key",
        )
        # Should NOT raise
        await hook("/data/report.pdf", "content", None)

    @patch("opiko.graph.hook.httpx.AsyncClient")
    async def test_http_error_never_propagates(self, mock_client_cls: MagicMock) -> None:
        """HTTP errors (4xx, 5xx) must also be swallowed."""
        import httpx

        mock_response = MagicMock()
        mock_response.raise_for_status.side_effect = httpx.HTTPStatusError(
            "500", request=MagicMock(), response=MagicMock()
        )

        mock_client = AsyncMock()
        mock_client.post = AsyncMock(return_value=mock_response)
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=False)
        mock_client_cls.return_value = mock_client

        hook = KnowledgeGraphIngestHook(
            kg_api_base_url="http://localhost:8000",
            kg_api_key="key",
        )
        # Should NOT raise
        await hook("/data/report.pdf", "content", None)

    @patch("opiko.graph.hook.httpx.AsyncClient")
    async def test_extracts_basename_from_path(self, mock_client_cls: MagicMock) -> None:
        mock_response = MagicMock()
        mock_response.raise_for_status = MagicMock()
        mock_response.json.return_value = {"task_id": "xyz"}

        mock_client = AsyncMock()
        mock_client.post = AsyncMock(return_value=mock_response)
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=False)
        mock_client_cls.return_value = mock_client

        hook = KnowledgeGraphIngestHook(
            kg_api_base_url="http://localhost:8000",
            kg_api_key="key",
        )
        await hook("/long/nested/path/to/file.md", "content", None)

        call_args = mock_client.post.call_args
        assert call_args[1]["json"]["filename"] == "file.md"
