"""Tests for settings API endpoints."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient

from opiko.api.app import create_app
from opiko.api.deps import get_connections, get_settings, get_settings_resolver
from opiko.shared.config import OpiKoSettings
from opiko.shared.settings_resolver import SettingsResolver

_VALID_FERNET_KEY = Fernet.generate_key().decode()


def _make_settings(**overrides) -> OpiKoSettings:
    defaults = {
        "pg_password": "secret123",
        "openai_api_key": "sk-test-key",
        "credential_encryption_key": _VALID_FERNET_KEY,
    }
    defaults.update(overrides)
    return OpiKoSettings(**defaults)


def _make_resolver(settings: OpiKoSettings | None = None) -> SettingsResolver:
    if settings is None:
        settings = _make_settings()
    return SettingsResolver(settings, override_repo=None)


@pytest.fixture
def app():
    app = create_app()
    mock_conn = MagicMock()
    mock_conn.pg_session_factory = MagicMock()
    mock_conn.mongo_db = MagicMock()
    mock_conn.qdrant_client = MagicMock()
    settings = _make_settings()
    resolver = _make_resolver(settings)

    app.dependency_overrides[get_connections] = lambda: mock_conn
    app.dependency_overrides[get_settings] = lambda: settings
    app.dependency_overrides[get_settings_resolver] = lambda: resolver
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
        assert data["pg_password"]["value"] == "********"
        assert data["openai_api_key"]["value"] == "********"
        assert data["credential_encryption_key"]["value"] == "********"

    def test_null_secrets_return_null(self, app) -> None:
        settings = _make_settings(
            openai_api_key=None,
            cohere_api_key=None,
            anthropic_api_key=None,
            credential_encryption_key=None,
        )
        resolver = _make_resolver(settings)
        app.dependency_overrides[get_settings] = lambda: settings
        app.dependency_overrides[get_settings_resolver] = lambda: resolver
        client = TestClient(app, raise_server_exceptions=False)
        resp = client.get("/settings")
        data = resp.json()["settings"]
        assert data["openai_api_key"]["value"] is None
        assert data["cohere_api_key"]["value"] is None
        assert data["anthropic_api_key"]["value"] is None
        assert data["credential_encryption_key"]["value"] is None

    def test_non_secret_fields_visible(self, app) -> None:
        client = TestClient(app, raise_server_exceptions=False)
        resp = client.get("/settings")
        data = resp.json()["settings"]
        assert data["pg_host"]["value"] == "localhost"
        assert data["chunk_size"]["value"] == 512
        assert data["embedding_provider"]["value"] == "openai"

    def test_includes_source_field(self, app) -> None:
        client = TestClient(app, raise_server_exceptions=False)
        resp = client.get("/settings")
        data = resp.json()["settings"]
        assert data["pg_host"]["source"] in ("default", "environment")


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
