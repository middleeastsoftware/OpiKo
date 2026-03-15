"""Tests for CLI commands (status, retry, reset, health, validate)."""

from __future__ import annotations

from unittest.mock import AsyncMock, patch

from click.testing import CliRunner

from opiko.cli import cli


@patch("opiko.cli._show_status", new_callable=AsyncMock)
def test_status_list(mock_status: AsyncMock) -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["ingest", "status"])
    assert result.exit_code == 0
    mock_status.assert_called_once_with(None)


@patch("opiko.cli._show_status", new_callable=AsyncMock)
def test_status_detail(mock_status: AsyncMock) -> None:
    runner = CliRunner()
    job_id = "12345678-1234-1234-1234-123456789abc"
    result = runner.invoke(cli, ["ingest", "status", job_id])
    assert result.exit_code == 0
    mock_status.assert_called_once_with(job_id)


@patch("opiko.cli._retry_job", new_callable=AsyncMock)
def test_retry_command(mock_retry: AsyncMock) -> None:
    runner = CliRunner()
    job_id = "12345678-1234-1234-1234-123456789abc"
    result = runner.invoke(cli, ["ingest", "retry", job_id])
    assert result.exit_code == 0
    mock_retry.assert_called_once_with(job_id, None)


def test_reset_without_confirm() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["ingest", "reset"], input="n\n")
    assert result.exit_code != 0
    assert "Delete ALL" in result.output


@patch("opiko.cli._reset_stores", new_callable=AsyncMock)
def test_reset_with_confirm(mock_reset: AsyncMock) -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["ingest", "reset", "--confirm"])
    assert result.exit_code == 0
    mock_reset.assert_called_once()


@patch("opiko.cli._check_health", new_callable=AsyncMock)
def test_validate_command(mock_health: AsyncMock) -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["ingest", "validate"])
    assert result.exit_code == 0
    mock_health.assert_called_once()


@patch("opiko.cli._check_health", new_callable=AsyncMock)
def test_health_command(mock_health: AsyncMock) -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["health"])
    assert result.exit_code == 0
    mock_health.assert_called_once()


def test_enrich_stub() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["ingest", "enrich"])
    assert result.exit_code == 0
    assert "not yet implemented" in result.output


def test_watch_stub() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["ingest", "watch", "--source", "/tmp"])
    assert result.exit_code == 0
    assert "not yet implemented" in result.output
