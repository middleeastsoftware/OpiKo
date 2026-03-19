"""Tests for embedding providers and factory."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from opiko.ingest.embeddings.factory import get_embedder
from opiko.shared.config import OpiKoSettings
from opiko.shared.exceptions import EmbedderError


class TestOpenAIEmbedder:
    @pytest.mark.asyncio
    async def test_embed(self) -> None:
        mock_resp = MagicMock()
        item1 = MagicMock()
        item1.embedding = [0.1, 0.2, 0.3]
        item2 = MagicMock()
        item2.embedding = [0.4, 0.5, 0.6]
        mock_resp.data = [item1, item2]

        with patch(
            "opiko.ingest.embeddings.openai.AsyncOpenAI",
        ) as mock_cls:
            mock_client = MagicMock()
            mock_client.embeddings.create = AsyncMock(
                return_value=mock_resp,
            )
            mock_cls.return_value = mock_client

            from opiko.ingest.embeddings.openai import (
                OpenAIEmbedder,
            )

            embedder = OpenAIEmbedder(api_key="test-key")
            result = await embedder.embed(["hello", "world"])

        assert result == [[0.1, 0.2, 0.3], [0.4, 0.5, 0.6]]
        assert embedder.model_name == "text-embedding-3-small"
        assert embedder.dimensions == 1536


class TestCohereEmbedder:
    @pytest.mark.asyncio
    async def test_embed(self) -> None:
        mock_resp = MagicMock()
        mock_resp.embeddings.float_ = [
            [0.1, 0.2],
            [0.3, 0.4],
        ]

        with patch(
            "opiko.ingest.embeddings.cohere.AsyncClientV2",
        ) as mock_cls:
            mock_client = MagicMock()
            mock_client.embed = AsyncMock(
                return_value=mock_resp,
            )
            mock_cls.return_value = mock_client

            from opiko.ingest.embeddings.cohere import (
                CohereEmbedder,
            )

            embedder = CohereEmbedder(api_key="test-key")
            result = await embedder.embed(["a", "b"])

        assert result == [[0.1, 0.2], [0.3, 0.4]]
        assert embedder.model_name == "embed-english-v3.0"
        assert embedder.dimensions == 1024


class TestGetEmbedder:
    @pytest.mark.asyncio
    async def test_openai_from_env(self) -> None:
        settings = OpiKoSettings(
            embedding_provider="openai",
            openai_api_key="sk-test",
            pg_password="test",
        )
        with patch(
            "opiko.ingest.embeddings.openai.AsyncOpenAI",
        ):
            embedder = await get_embedder(settings)

        from opiko.ingest.embeddings.openai import (
            OpenAIEmbedder,
        )

        assert isinstance(embedder, OpenAIEmbedder)

    @pytest.mark.asyncio
    async def test_cohere_from_env(self) -> None:
        settings = OpiKoSettings(
            embedding_provider="cohere",
            cohere_api_key="co-test",
            pg_password="test",
        )
        with patch(
            "opiko.ingest.embeddings.cohere.AsyncClientV2",
        ):
            embedder = await get_embedder(settings)

        from opiko.ingest.embeddings.cohere import (
            CohereEmbedder,
        )

        assert isinstance(embedder, CohereEmbedder)

    @pytest.mark.asyncio
    async def test_openai_missing_key_raises(self) -> None:
        settings = OpiKoSettings(
            embedding_provider="openai",
            openai_api_key=None,
            pg_password="test",
        )
        with pytest.raises(EmbedderError, match="openai API key required"):
            await get_embedder(settings)

    @pytest.mark.asyncio
    async def test_openai_from_credential_repo(self) -> None:
        from opiko.shared.credentials import CredentialResolver

        settings = OpiKoSettings(
            embedding_provider="openai",
            openai_api_key=None,
            pg_password="test",
        )
        cred_repo = AsyncMock()
        cred_repo.get_credential = AsyncMock(
            return_value=MagicMock(api_key="sk-from-db", base_url=None),
        )
        resolver = CredentialResolver(settings, credential_repo=cred_repo)

        with patch(
            "opiko.ingest.embeddings.openai.AsyncOpenAI",
        ):
            embedder = await get_embedder(
                settings,
                resolver=resolver,
            )

        from opiko.ingest.embeddings.openai import (
            OpenAIEmbedder,
        )

        assert isinstance(embedder, OpenAIEmbedder)
        cred_repo.get_credential.assert_awaited_once_with("openai", None)

    @pytest.mark.asyncio
    async def test_unknown_provider_raises(self) -> None:
        settings = OpiKoSettings(
            embedding_provider="unknown",
            pg_password="test",
        )
        with pytest.raises(
            EmbedderError,
            match="Unknown embedding provider",
        ):
            await get_embedder(settings)
