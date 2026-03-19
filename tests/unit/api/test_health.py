"""Tests for the health endpoint."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from opiko.api.app import create_app
from opiko.api.deps import get_connections, get_settings
from opiko.health import HealthReport, StoreHealth
from opiko.shared.config import OpiKoSettings


def _make_report(overall_healthy: bool = True) -> HealthReport:
    stores = [
        StoreHealth(name="postgresql", healthy=True, latency_ms=1.0),
        StoreHealth(name="mongodb", healthy=True, latency_ms=2.0),
        StoreHealth(name="qdrant", healthy=overall_healthy, latency_ms=3.0),
    ]
    return HealthReport(stores=stores)


@pytest.fixture
def app():
    app = create_app()
    mock_conn = MagicMock()
    mock_settings = OpiKoSettings()
    app.dependency_overrides[get_connections] = lambda: mock_conn
    app.dependency_overrides[get_settings] = lambda: mock_settings
    yield app
    app.dependency_overrides.clear()


class TestHealthEndpoint:
    def test_healthy_returns_200(self, app) -> None:
        report = _make_report(overall_healthy=True)

        with patch(
            "opiko.api.routers.health.HealthChecker",
        ) as MockChecker:
            instance = MockChecker.return_value
            instance.check_all = AsyncMock(return_value=report)

            client = TestClient(app, raise_server_exceptions=False)
            response = client.get("/health")

        assert response.status_code == 200
        data = response.json()
        assert data["stores"][0]["name"] == "postgresql"
        assert data["stores"][0]["healthy"] is True
        assert data["overall_healthy"] is True

    def test_unhealthy_returns_503(self, app) -> None:
        report = _make_report(overall_healthy=False)

        with patch(
            "opiko.api.routers.health.HealthChecker",
        ) as MockChecker:
            instance = MockChecker.return_value
            instance.check_all = AsyncMock(return_value=report)

            client = TestClient(app, raise_server_exceptions=False)
            response = client.get("/health")

        assert response.status_code == 503
        data = response.json()
        assert data["overall_healthy"] is False
