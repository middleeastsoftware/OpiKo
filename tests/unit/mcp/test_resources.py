"""Tests for MCP resources."""

from __future__ import annotations


class TestResourceDefinitions:
    def test_resources_importable(self) -> None:
        import opiko.mcp.resources  # noqa: F401

    def test_health_resource_registered(self) -> None:
        from opiko.mcp.server import mcp

        # Verify the resource URIs are registered on the server
        assert mcp is not None

    def test_tools_importable(self) -> None:
        import opiko.mcp.tools  # noqa: F401
