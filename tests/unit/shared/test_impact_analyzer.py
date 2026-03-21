"""Tests for SettingsImpactAnalyzer."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from opiko.shared.impact_analyzer import SettingsImpactAnalyzer


def _mock_session_factory():
    return MagicMock()


class TestAnalyze:
    @pytest.mark.asyncio
    async def test_embedding_setting_returns_impact(self) -> None:
        analyzer = SettingsImpactAnalyzer(_mock_session_factory())

        with patch(
            "opiko.shared.impact_analyzer.get_session",
        ) as mock_get_session:
            mock_session = AsyncMock()
            mock_ctx = AsyncMock()
            mock_ctx.__aenter__ = AsyncMock(return_value=mock_session)
            mock_ctx.__aexit__ = AsyncMock(return_value=False)
            mock_get_session.return_value = mock_ctx

            # Mock count queries
            mock_result_docs = MagicMock()
            mock_result_docs.scalar_one.return_value = 10
            mock_result_chunks = MagicMock()
            mock_result_chunks.scalar_one.return_value = 200

            mock_session.execute = AsyncMock(
                side_effect=[mock_result_docs, mock_result_chunks]
            )

            result = await analyzer.analyze(
                "embedding_model", "text-embedding-3-large"
            )

        assert result["affected_documents"] == 10
        assert result["affected_chunks"] == 200
        assert result["requires_reprocessing"] is True
        assert "embedding_model" in result["description"]

    @pytest.mark.asyncio
    async def test_chunking_setting_returns_impact(self) -> None:
        analyzer = SettingsImpactAnalyzer(_mock_session_factory())

        with patch(
            "opiko.shared.impact_analyzer.get_session",
        ) as mock_get_session:
            mock_session = AsyncMock()
            mock_ctx = AsyncMock()
            mock_ctx.__aenter__ = AsyncMock(return_value=mock_session)
            mock_ctx.__aexit__ = AsyncMock(return_value=False)
            mock_get_session.return_value = mock_ctx

            mock_result_docs = MagicMock()
            mock_result_docs.scalar_one.return_value = 5
            mock_result_chunks = MagicMock()
            mock_result_chunks.scalar_one.return_value = 100

            mock_session.execute = AsyncMock(
                side_effect=[mock_result_docs, mock_result_chunks]
            )

            result = await analyzer.analyze("chunk_size", 256)

        assert result["affected_documents"] == 5
        assert result["affected_chunks"] == 100
        assert result["requires_reprocessing"] is True
        assert "chunk_size" in result["description"]

    @pytest.mark.asyncio
    async def test_unknown_setting_returns_no_impact(self) -> None:
        analyzer = SettingsImpactAnalyzer(_mock_session_factory())
        result = await analyzer.analyze("some_other_setting", "value")
        assert result["affected_documents"] == 0
        assert result["affected_chunks"] == 0
        assert result["requires_reprocessing"] is False

    @pytest.mark.asyncio
    async def test_no_data_returns_no_reprocessing(self) -> None:
        analyzer = SettingsImpactAnalyzer(_mock_session_factory())

        with patch(
            "opiko.shared.impact_analyzer.get_session",
        ) as mock_get_session:
            mock_session = AsyncMock()
            mock_ctx = AsyncMock()
            mock_ctx.__aenter__ = AsyncMock(return_value=mock_session)
            mock_ctx.__aexit__ = AsyncMock(return_value=False)
            mock_get_session.return_value = mock_ctx

            mock_result = MagicMock()
            mock_result.scalar_one.return_value = 0

            mock_session.execute = AsyncMock(return_value=mock_result)

            result = await analyzer.analyze("embedding_provider", "cohere")

        assert result["requires_reprocessing"] is False
