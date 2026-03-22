"""Tests for MCP server creation and lifespan."""

from __future__ import annotations

from opiko.mcp.server import mcp


class TestMCPServer:
    def test_server_exists(self) -> None:
        assert mcp is not None

    def test_server_name(self) -> None:
        assert mcp.name == "OpiKo"

    def test_server_has_instructions(self) -> None:
        assert mcp.instructions is not None
        assert "OpiKo" in mcp.instructions
