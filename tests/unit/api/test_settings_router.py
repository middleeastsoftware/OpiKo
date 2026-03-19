"""Tests for settings API endpoints."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient

from opiko.api.app import create_app
from opiko.api.deps import get_connections, get_settings
from opiko.shared.config import OpiKoSettings

_VALID_FERNET_KEY = Fernet.generate_key().decode()


def _make_settings(**overrides) -> OpiKoSettings:
    defaults = {
        "pg_password": "secret123",
        "openai_api_key": "sk-test-key",
        "credential_encryption_key": _VALID_FERNET_KEY,
    }
    defaults.update(overrides)
    return OpiKoSettings(**defaults)


@pytest.fixture
def app():
    app = create_app()
    mock_conn = MagicMock()
    mock_conn.pg_session_factory = MagicMock()
    mock_conn.mongo_db = MagicMock()
    mock_conn.qdrant_client = MagicMock()
    app.dependency_overrides[get_connections] = lambda: mock_conn
    app.dependency_overrides[get_settings] = lambda: _make_settings()
    yield app
    app.dependency_overrides.clear()


# ---------------------------------------------------------------------------
# GET /settings
# ---------------------------------------------------------------------------


class TestGetSettings:
    def test_returns_masked_settings(self, app) -> None:
        client = TestClient(app, raise_server_exceptions=False)
        resp = client.get("/settings")
        assert resp.status_code == 200
        data = resp.json()["settings"]
        assert data["pg_password"] == "********"
        assert data["openai_api_key"] == "********"
        assert data["credential_encryption_key"] == "********"

    def test_null_secrets_return_null(self, app) -> None:
        app.dependency_overrides[get_settings] = lambda: _make_settings(
            openai_api_key=None,
            cohere_api_key=None,
            anthropic_api_key=None,
            credential_encryption_key=None,
        )
        client = TestClient(app, raise_server_exceptions=False)
        resp = client.get("/settings")
        data = resp.json()["settings"]
        assert data["openai_api_key"] is None
        assert data["cohere_api_key"] is None
        assert data["anthropic_api_key"] is None
        assert data["credential_encryption_key"] is None

    def test_non_secret_fields_visible(self, app) -> None:
        client = TestClient(app, raise_server_exceptions=False)
        resp = client.get("/settings")
        data = resp.json()["settings"]
        assert data["pg_host"] == "localhost"
        assert data["chunk_size"] == 512
        assert data["embedding_provider"] == "openai"


# ---------------------------------------------------------------------------
# GET /settings/providers
# ---------------------------------------------------------------------------


class TestGetProviderStatus:
    def test_providers_returns_all(self, app) -> None:
        with patch(
            "opiko.api.routers.settings.PgCredentialRepo",
        ) as MockRepo:
            MockRepo.return_value.list_credentials = AsyncMock(return_value=[])
            client = TestClient(app, raise_server_exceptions=False)
            resp = client.get("/settings/providers")
        assert resp.status_code == 200
        providers = {p["provider"] for p in resp.json()["providers"]}
        expected = {"openai", "cohere", "local", "anthropic", "azure", "ollama"}
        assert providers == expected

    def test_has_env_key_true_when_set(self, app) -> None:
        with patch(
            "opiko.api.routers.settings.PgCredentialRepo",
        ) as MockRepo:
            MockRepo.return_value.list_credentials = AsyncMock(return_value=[])
            client = TestClient(app, raise_server_exceptions=False)
            resp = client.get("/settings/providers")
        data = resp.json()["providers"]
        openai = next(p for p in data if p["provider"] == "openai")
        assert openai["has_env_key"] is True
        cohere = next(p for p in data if p["provider"] == "cohere")
        assert cohere["has_env_key"] is False

    def test_has_db_credential_checks_repo(self, app) -> None:
        db_rows = [
            {"provider": "openai", "name": "default", "is_active": True},
        ]
        with patch(
            "opiko.api.routers.settings.PgCredentialRepo",
        ) as MockRepo:
            MockRepo.return_value.list_credentials = AsyncMock(return_value=db_rows)
            client = TestClient(app, raise_server_exceptions=False)
            resp = client.get("/settings/providers")
        data = resp.json()["providers"]
        openai = next(p for p in data if p["provider"] == "openai")
        assert openai["has_db_credential"] is True
        cohere = next(p for p in data if p["provider"] == "cohere")
        assert cohere["has_db_credential"] is False

    def test_configured_as_reflects_settings(self, app) -> None:
        with patch(
            "opiko.api.routers.settings.PgCredentialRepo",
        ) as MockRepo:
            MockRepo.return_value.list_credentials = AsyncMock(return_value=[])
            client = TestClient(app, raise_server_exceptions=False)
            resp = client.get("/settings/providers")
        data = resp.json()["providers"]
        openai = next(p for p in data if p["provider"] == "openai")
        assert "embedding_provider" in openai["configured_as"]
        assert "enrichment_summary_provider" in openai["configured_as"]
        local = next(p for p in data if p["provider"] == "local")
        assert local["configured_as"] == []
