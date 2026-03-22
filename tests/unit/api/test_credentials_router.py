"""Tests for credentials API endpoints."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient

from opiko.api.app import create_app
from opiko.api.deps import get_connections, get_settings
from opiko.api.routers.credentials import get_credential_repo
from opiko.api.schemas import CredentialValidateResponse
from opiko.shared.config import OpiKoSettings

_NOW = datetime.now(UTC)
_VALID_FERNET_KEY = Fernet.generate_key().decode()

_CREDENTIAL_ROW = {
    "id": str(uuid.uuid4()),
    "provider": "openai",
    "name": "default",
    "is_active": True,
    "base_url": None,
    "created_at": _NOW,
    "last_accessed_at": None,
}


def _settings_with_enc() -> OpiKoSettings:
    return OpiKoSettings(
        pg_password="test", credential_encryption_key=_VALID_FERNET_KEY
    )


def _settings_no_enc() -> OpiKoSettings:
    return OpiKoSettings(pg_password="test", credential_encryption_key=None)


def _mock_conn() -> MagicMock:
    conn = MagicMock()
    conn.pg_session_factory = MagicMock()
    conn.mongo_db = MagicMock()
    conn.qdrant_client = MagicMock()
    return conn


@pytest.fixture
def mock_repo() -> AsyncMock:
    repo = AsyncMock()
    repo.store = AsyncMock()
    repo.list_credentials = AsyncMock(return_value=[_CREDENTIAL_ROW])
    repo.delete = AsyncMock()
    repo.deactivate = AsyncMock()
    repo.get_value = AsyncMock(return_value=None)
    return repo


@pytest.fixture
def app(mock_repo):
    app = create_app()
    app.dependency_overrides[get_connections] = _mock_conn
    app.dependency_overrides[get_settings] = _settings_with_enc
    app.dependency_overrides[get_credential_repo] = lambda: mock_repo
    yield app
    app.dependency_overrides.clear()


@pytest.fixture
def app_no_enc():
    app = create_app()
    app.dependency_overrides[get_connections] = _mock_conn
    app.dependency_overrides[get_settings] = _settings_no_enc
    yield app
    app.dependency_overrides.clear()


# ---------------------------------------------------------------------------
# Store
# ---------------------------------------------------------------------------


class TestStoreCredential:
    def test_store_returns_201(self, app) -> None:
        client = TestClient(app, raise_server_exceptions=False)
        resp = client.post(
            "/credentials",
            json={"provider": "openai", "name": "default", "value": "sk-test"},
        )
        assert resp.status_code == 201
        data = resp.json()
        assert data["provider"] == "openai"
        assert data["name"] == "default"
        assert data["is_active"] is True

    def test_store_503_without_encryption_key(self, app_no_enc) -> None:
        client = TestClient(app_no_enc, raise_server_exceptions=False)
        resp = client.post(
            "/credentials",
            json={"provider": "openai", "name": "default", "value": "sk-test"},
        )
        assert resp.status_code == 503

    def test_store_rejects_empty_value(self, app) -> None:
        client = TestClient(app, raise_server_exceptions=False)
        resp = client.post(
            "/credentials",
            json={"provider": "openai", "name": "default", "value": ""},
        )
        assert resp.status_code == 422

    def test_store_with_base_url(self, app, mock_repo) -> None:
        mock_repo.list_credentials.return_value = [
            {**_CREDENTIAL_ROW, "base_url": "https://proxy.example.com/v1"}
        ]
        client = TestClient(app, raise_server_exceptions=False)
        resp = client.post(
            "/credentials",
            json={
                "provider": "openai",
                "name": "default",
                "value": "sk-test",
                "base_url": "https://proxy.example.com/v1",
            },
        )
        assert resp.status_code == 201
        data = resp.json()
        assert data["base_url"] == "https://proxy.example.com/v1"
        mock_repo.store.assert_called_once_with(
            "openai",
            "default",
            "sk-test",
            base_url="https://proxy.example.com/v1",
        )


# ---------------------------------------------------------------------------
# List
# ---------------------------------------------------------------------------


class TestListCredentials:
    def test_list_returns_metadata(self, app) -> None:
        client = TestClient(app, raise_server_exceptions=False)
        resp = client.get("/credentials")
        assert resp.status_code == 200
        data = resp.json()
        assert len(data) == 1
        assert "encrypted_value" not in data[0]
        assert data[0]["provider"] == "openai"

    def test_list_includes_base_url(self, app, mock_repo) -> None:
        mock_repo.list_credentials.return_value = [
            {**_CREDENTIAL_ROW, "base_url": "https://proxy.example.com/v1"}
        ]
        client = TestClient(app, raise_server_exceptions=False)
        resp = client.get("/credentials")
        assert resp.status_code == 200
        data = resp.json()
        assert data[0]["base_url"] == "https://proxy.example.com/v1"

    def test_list_filters_by_provider(self, app, mock_repo) -> None:
        client = TestClient(app, raise_server_exceptions=False)
        resp = client.get("/credentials?provider=openai")
        assert resp.status_code == 200
        mock_repo.list_credentials.assert_called_with(provider="openai")

    def test_list_503_without_encryption_key(self, app_no_enc) -> None:
        client = TestClient(app_no_enc, raise_server_exceptions=False)
        resp = client.get("/credentials")
        assert resp.status_code == 503


# ---------------------------------------------------------------------------
# Delete
# ---------------------------------------------------------------------------


class TestDeleteCredential:
    def test_delete_returns_204(self, app) -> None:
        client = TestClient(app, raise_server_exceptions=False)
        resp = client.delete("/credentials/openai/default")
        assert resp.status_code == 204

    def test_delete_503_without_encryption_key(self, app_no_enc) -> None:
        client = TestClient(app_no_enc, raise_server_exceptions=False)
        resp = client.delete("/credentials/openai/default")
        assert resp.status_code == 503


# ---------------------------------------------------------------------------
# Deactivate
# ---------------------------------------------------------------------------


class TestDeactivateCredential:
    def test_deactivate_returns_200(self, app, mock_repo) -> None:
        mock_repo.list_credentials.return_value = [
            {**_CREDENTIAL_ROW, "is_active": False}
        ]
        client = TestClient(app, raise_server_exceptions=False)
        resp = client.patch("/credentials/openai/default/deactivate")
        assert resp.status_code == 200
        assert resp.json()["is_active"] is False

    def test_deactivate_503_without_encryption_key(self, app_no_enc) -> None:
        client = TestClient(app_no_enc, raise_server_exceptions=False)
        resp = client.patch("/credentials/openai/default/deactivate")
        assert resp.status_code == 503


# ---------------------------------------------------------------------------
# Validate
# ---------------------------------------------------------------------------


class TestValidateCredential:
    def test_validate_openai_success(self, app) -> None:
        result = CredentialValidateResponse(
            success=True,
            provider="openai",
            model="text-embedding-3-small",
            latency_ms=42.0,
        )
        with patch(
            "opiko.api.routers.credentials.ProviderValidator.validate",
            new_callable=AsyncMock,
            return_value=result,
        ):
            client = TestClient(app, raise_server_exceptions=False)
            resp = client.post(
                "/credentials/validate",
                json={"provider": "openai"},
            )
        assert resp.status_code == 200
        data = resp.json()
        assert data["success"] is True
        assert data["provider"] == "openai"

    def test_validate_openai_failure(self, app) -> None:
        result = CredentialValidateResponse(
            success=False,
            provider="openai",
            model="text-embedding-3-small",
            latency_ms=0.0,
            error="Invalid API key",
        )
        with patch(
            "opiko.api.routers.credentials.ProviderValidator.validate",
            new_callable=AsyncMock,
            return_value=result,
        ):
            client = TestClient(app, raise_server_exceptions=False)
            resp = client.post(
                "/credentials/validate",
                json={"provider": "openai"},
            )
        assert resp.status_code == 200
        data = resp.json()
        assert data["success"] is False
        assert data["error"] == "Invalid API key"

    def test_validate_unknown_provider(self, app) -> None:
        result = CredentialValidateResponse(
            success=False,
            provider="unknown",
            model="unknown",
            latency_ms=0.0,
            error="Unsupported provider: unknown",
        )
        with patch(
            "opiko.api.routers.credentials.ProviderValidator.validate",
            new_callable=AsyncMock,
            return_value=result,
        ):
            client = TestClient(app, raise_server_exceptions=False)
            resp = client.post(
                "/credentials/validate",
                json={"provider": "unknown"},
            )
        assert resp.status_code == 400

    def test_validate_uses_db_credential(self, app) -> None:
        result = CredentialValidateResponse(
            success=True,
            provider="openai",
            model="text-embedding-3-small",
            latency_ms=50.0,
        )
        with (
            patch(
                "opiko.api.routers.credentials.PgCredentialRepo",
            ) as MockRepo,
            patch(
                "opiko.api.routers.credentials.ProviderValidator.validate",
                new_callable=AsyncMock,
                return_value=result,
            ) as mock_validate,
        ):
            MockRepo.return_value.get_value = AsyncMock(return_value="sk-from-db")
            client = TestClient(app, raise_server_exceptions=False)
            resp = client.post(
                "/credentials/validate",
                json={"provider": "openai", "credential_name": "prod-key"},
            )
        assert resp.status_code == 200
        call_args = mock_validate.call_args
        assert call_args[0][1] == "sk-from-db"

    def test_validate_falls_back_to_env(self, app) -> None:
        result = CredentialValidateResponse(
            success=True,
            provider="openai",
            model="text-embedding-3-small",
            latency_ms=30.0,
        )
        with patch(
            "opiko.api.routers.credentials.ProviderValidator.validate",
            new_callable=AsyncMock,
            return_value=result,
        ) as mock_validate:
            client = TestClient(app, raise_server_exceptions=False)
            resp = client.post(
                "/credentials/validate",
                json={"provider": "openai"},
            )
        assert resp.status_code == 200
        call_args = mock_validate.call_args
        assert call_args[0][1] is None
