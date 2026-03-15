"""Smoke test for CLI boot."""

from click.testing import CliRunner

from opiko.cli import cli


def test_cli_help() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["--help"])
    assert result.exit_code == 0
    assert "OpiKo" in result.output


def test_ingest_help() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["ingest", "--help"])
    assert result.exit_code == 0
    assert "run" in result.output
    assert "status" in result.output
