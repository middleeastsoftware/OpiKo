"""Tests for CLI commands (status, retry, reset, health, validate)."""

from __future__ import annotations

from unittest.mock import AsyncMock, patch

from click.testing import CliRunner

from opiko.cli import cli


@patch("opiko.cli._run_pipeline", new_callable=AsyncMock)
def test_run_command(mock_run: AsyncMock) -> None:
    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["ingest", "run", "--source", "/data"],
    )
    assert result.exit_code == 0
    mock_run.assert_called_once_with("/data", None, "default", False)


@patch("opiko.cli._run_pipeline", new_callable=AsyncMock)
def test_run_command_with_collection(mock_run: AsyncMock) -> None:
    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["ingest", "run", "--source", "/data", "--collection", "legal"],
    )
    assert result.exit_code == 0
    mock_run.assert_called_once_with("/data", None, "legal", False)


@patch("opiko.cli._interactive_ingest", new_callable=AsyncMock)
def test_run_without_source_triggers_interactive(
    mock_interactive: AsyncMock,
) -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["ingest", "run"])
    assert result.exit_code == 0
    mock_interactive.assert_called_once_with(None, "default", False)


@patch("opiko.cli._interactive_ingest", new_callable=AsyncMock)
def test_run_without_source_with_yes_flag(
    mock_interactive: AsyncMock,
) -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["ingest", "run", "--yes"])
    assert result.exit_code == 0
    mock_interactive.assert_called_once_with(None, "default", True)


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


@patch("opiko.cli._run_enrich", new_callable=AsyncMock)
def test_enrich_command(mock_enrich: AsyncMock) -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["ingest", "enrich"])
    assert result.exit_code == 0
    mock_enrich.assert_called_once_with(None, False)


@patch("opiko.cli._run_enrich", new_callable=AsyncMock)
def test_enrich_with_type_and_force(mock_enrich: AsyncMock) -> None:
    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["ingest", "enrich", "--type", "summary", "--force"],
    )
    assert result.exit_code == 0
    mock_enrich.assert_called_once_with("summary", True)


@patch("opiko.cli._run_watcher", new_callable=AsyncMock)
def test_watch_command(mock_watcher: AsyncMock) -> None:
    runner = CliRunner()
    result = runner.invoke(
        cli,
        ["ingest", "watch", "--source", "/tmp"],
    )
    assert result.exit_code == 0
    mock_watcher.assert_called_once_with("/tmp", None, "default", False)


@patch("opiko.cli._run_watcher", new_callable=AsyncMock)
def test_watch_with_options(mock_watcher: AsyncMock) -> None:
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "ingest",
            "watch",
            "--source",
            "/tmp",
            "--profile",
            "legal",
            "--collection",
            "legal_docs",
            "--no-initial-scan",
        ],
    )
    assert result.exit_code == 0
    mock_watcher.assert_called_once_with("/tmp", "legal", "legal_docs", True)


class TestSelectionParsing:
    def test_parse_single(self) -> None:
        from opiko.cli import _parse_selection

        assert _parse_selection("2", 5) == [2]

    def test_parse_comma_separated(self) -> None:
        from opiko.cli import _parse_selection

        assert _parse_selection("1,3", 5) == [1, 3]

    def test_parse_range(self) -> None:
        from opiko.cli import _parse_selection

        assert _parse_selection("2-4", 5) == [2, 3, 4]

    def test_parse_all(self) -> None:
        from opiko.cli import _parse_selection

        assert _parse_selection("all", 3) == [1, 2, 3]

    def test_parse_out_of_range(self) -> None:
        from opiko.cli import _parse_selection

        result = _parse_selection("0,6", 5)
        assert result == []

    def test_parse_mixed(self) -> None:
        from opiko.cli import _parse_selection

        result = _parse_selection("1,3-5", 5)
        assert result == [1, 3, 4, 5]
