"""Tests for settings overrides API endpoints."""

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
# GET /settings/overrides
# ---------------------------------------------------------------------------


class TestListOverrides:
    def test_returns_all_overridable_settings(self, app) -> None:
        with patch(
            "opiko.api.routers.settings_overrides.PgSettingsOverrideRepo",
        ) as MockRepo:
            MockRepo.return_value.get_all = AsyncMock(return_value=[])
            client = TestClient(app, raise_server_exceptions=False)
            resp = client.get("/settings/overrides")

        assert resp.status_code == 200
        overrides = resp.json()["overrides"]
        assert len(overrides) == len(
            __import__(
                "opiko.shared.settings_registry", fromlist=["SETTINGS_CATEGORIES"]
            ).SETTINGS_CATEGORIES
        )

    def test_includes_category_and_source(self, app) -> None:
        with patch(
            "opiko.api.routers.settings_overrides.PgSettingsOverrideRepo",
        ) as MockRepo:
            MockRepo.return_value.get_all = AsyncMock(return_value=[])
            client = TestClient(app, raise_server_exceptions=False)
            resp = client.get("/settings/overrides")

        overrides = resp.json()["overrides"]
        top_k = next(o for o in overrides if o["key"] == "retrieve_top_k")
        assert top_k["category"] == "safe"
        assert top_k["source"] in ("default", "environment")
        assert top_k["value"] == 5


# ---------------------------------------------------------------------------
# PUT /settings/overrides
# ---------------------------------------------------------------------------


class TestWriteOverride:
    def test_safe_setting_writes_directly(self, app) -> None:
        with patch(
            "opiko.api.routers.settings_overrides.PgSettingsOverrideRepo",
        ) as MockRepo:
            repo_instance = MockRepo.return_value
            repo_instance.upsert = AsyncMock(return_value=(5, 10))
            repo_instance.get_all = AsyncMock(return_value=[])

            client = TestClient(app, raise_server_exceptions=False)
            resp = client.put(
                "/settings/overrides",
                json={"key": "retrieve_top_k", "value": 10},
            )

        assert resp.status_code == 200
        data = resp.json()
        assert data["key"] == "retrieve_top_k"
        assert data["old_value"] == 5
        assert data["new_value"] == 10
        assert data["category"] == "safe"
        assert data["warning"] is None

    def test_careful_setting_includes_warning(self, app) -> None:
        with patch(
            "opiko.api.routers.settings_overrides.PgSettingsOverrideRepo",
        ) as MockRepo:
            repo_instance = MockRepo.return_value
            repo_instance.upsert = AsyncMock(return_value=("gpt-4o", "gpt-4"))
            repo_instance.get_all = AsyncMock(return_value=[])

            client = TestClient(app, raise_server_exceptions=False)
            resp = client.put(
                "/settings/overrides",
                json={"key": "evaluate_judge_model", "value": "gpt-4"},
            )

        assert resp.status_code == 200
        data = resp.json()
        assert data["category"] == "careful"
        assert data["warning"] is not None
        assert "Future evaluations" in data["warning"]

    def test_protected_without_confirm_returns_preview(self, app) -> None:
        with patch(
            "opiko.api.routers.settings_overrides.SettingsImpactAnalyzer",
        ) as MockAnalyzer:
            MockAnalyzer.return_value.analyze = AsyncMock(
                return_value={
                    "affected_documents": 10,
                    "affected_chunks": 200,
                    "description": "Test impact",
                    "requires_reprocessing": True,
                }
            )

            client = TestClient(app, raise_server_exceptions=False)
            resp = client.put(
                "/settings/overrides",
                json={
                    "key": "embedding_model",
                    "value": "text-embedding-3-large",
                    "confirm": False,
                },
            )

        assert resp.status_code == 200
        data = resp.json()
        assert data["key"] == "embedding_model"
        assert data["impact"]["affected_documents"] == 10
        assert data["impact"]["requires_reprocessing"] is True
        # No old_value/new_value — it's a preview
        assert "old_value" not in data

    def test_protected_with_confirm_writes(self, app) -> None:
        with (
            patch(
                "opiko.api.routers.settings_overrides.PgSettingsOverrideRepo",
            ) as MockRepo,
            patch(
                "opiko.api.routers.settings_overrides.SettingsImpactAnalyzer",
            ) as MockAnalyzer,
        ):
            repo_instance = MockRepo.return_value
            repo_instance.upsert = AsyncMock(
                return_value=("text-embedding-3-small", "text-embedding-3-large")
            )
            repo_instance.get_all = AsyncMock(return_value=[])
            MockAnalyzer.return_value.analyze = AsyncMock(
                return_value={
                    "affected_documents": 10,
                    "affected_chunks": 200,
                    "description": "Test impact",
                    "requires_reprocessing": True,
                }
            )

            client = TestClient(app, raise_server_exceptions=False)
            resp = client.put(
                "/settings/overrides",
                json={
                    "key": "embedding_model",
                    "value": "text-embedding-3-large",
                    "confirm": True,
                },
            )

        assert resp.status_code == 200
        data = resp.json()
        assert data["old_value"] == "text-embedding-3-small"
        assert data["new_value"] == "text-embedding-3-large"
        assert data["impact"] is not None

    def test_non_overridable_returns_400(self, app) -> None:
        client = TestClient(app, raise_server_exceptions=False)
        resp = client.put(
            "/settings/overrides",
            json={"key": "pg_host", "value": "newhost"},
        )
        assert resp.status_code == 400
        assert "not overridable" in resp.json()["detail"]

    def test_invalid_type_returns_422(self, app) -> None:
        client = TestClient(app, raise_server_exceptions=False)
        resp = client.put(
            "/settings/overrides",
            json={"key": "retrieve_top_k", "value": "not_a_number"},
        )
        assert resp.status_code == 422


# ---------------------------------------------------------------------------
# DELETE /settings/overrides/{key}
# ---------------------------------------------------------------------------


class TestDeleteOverride:
    def test_delete_existing_override(self, app) -> None:
        with patch(
            "opiko.api.routers.settings_overrides.PgSettingsOverrideRepo",
        ) as MockRepo:
            repo_instance = MockRepo.return_value
            repo_instance.delete = AsyncMock(return_value=True)
            repo_instance.get_all = AsyncMock(return_value=[])

            client = TestClient(app, raise_server_exceptions=False)
            resp = client.delete("/settings/overrides/retrieve_top_k")

        assert resp.status_code == 200
        data = resp.json()
        assert data["key"] == "retrieve_top_k"
        assert data["deleted"] is True
        assert data["reverted_to"] == 5

    def test_delete_nonexistent_returns_false(self, app) -> None:
        with patch(
            "opiko.api.routers.settings_overrides.PgSettingsOverrideRepo",
        ) as MockRepo:
            repo_instance = MockRepo.return_value
            repo_instance.delete = AsyncMock(return_value=False)
            repo_instance.get_all = AsyncMock(return_value=[])

            client = TestClient(app, raise_server_exceptions=False)
            resp = client.delete("/settings/overrides/retrieve_top_k")

        assert resp.status_code == 200
        assert resp.json()["deleted"] is False

    def test_delete_non_overridable_returns_400(self, app) -> None:
        client = TestClient(app, raise_server_exceptions=False)
        resp = client.delete("/settings/overrides/pg_host")
        assert resp.status_code == 400


# ---------------------------------------------------------------------------
# POST /settings/overrides/preview
# ---------------------------------------------------------------------------


class TestPreviewOverride:
    def test_preview_returns_impact(self, app) -> None:
        with patch(
            "opiko.api.routers.settings_overrides.SettingsImpactAnalyzer",
        ) as MockAnalyzer:
            MockAnalyzer.return_value.analyze = AsyncMock(
                return_value={
                    "affected_documents": 5,
                    "affected_chunks": 100,
                    "description": "Test",
                    "requires_reprocessing": True,
                }
            )

            client = TestClient(app, raise_server_exceptions=False)
            resp = client.post(
                "/settings/overrides/preview",
                json={"key": "chunk_size", "value": 256},
            )

        assert resp.status_code == 200
        data = resp.json()
        assert data["impact"]["affected_chunks"] == 100

    def test_preview_non_overridable_returns_400(self, app) -> None:
        client = TestClient(app, raise_server_exceptions=False)
        resp = client.post(
            "/settings/overrides/preview",
            json={"key": "pg_host", "value": "x"},
        )
        assert resp.status_code == 400


# ---------------------------------------------------------------------------
# GET /settings/overrides/audit
# ---------------------------------------------------------------------------


class TestAuditLog:
    def test_audit_returns_entries(self, app) -> None:
        with patch(
            "opiko.api.routers.settings_overrides.PgSettingsOverrideRepo",
        ) as MockRepo:
            MockRepo.return_value.get_audit_log = AsyncMock(
                return_value=[
                    {
                        "id": "abc-123",
                        "key": "retrieve_top_k",
                        "old_value": 5,
                        "new_value": 10,
                        "category": "safe",
                        "changed_by": "admin",
                        "reason": "tuning",
                        "created_at": "2026-03-20T00:00:00",
                    }
                ]
            )

            client = TestClient(app, raise_server_exceptions=False)
            resp = client.get("/settings/overrides/audit")

        assert resp.status_code == 200
        data = resp.json()
        assert len(data["entries"]) == 1
        assert data["entries"][0]["key"] == "retrieve_top_k"

    def test_audit_with_key_filter(self, app) -> None:
        with patch(
            "opiko.api.routers.settings_overrides.PgSettingsOverrideRepo",
        ) as MockRepo:
            MockRepo.return_value.get_audit_log = AsyncMock(return_value=[])

            client = TestClient(app, raise_server_exceptions=False)
            resp = client.get("/settings/overrides/audit?key=retrieve_top_k")

        assert resp.status_code == 200
        MockRepo.return_value.get_audit_log.assert_called_once_with(
            key="retrieve_top_k", limit=50, offset=0
        )


# ---------------------------------------------------------------------------
# Updated GET /settings (source field)
# ---------------------------------------------------------------------------


class TestGetSettingsWithSource:
    def test_settings_include_source_field(self, app) -> None:
        client = TestClient(app, raise_server_exceptions=False)
        resp = client.get("/settings")
        assert resp.status_code == 200
        data = resp.json()["settings"]
        # Each setting now has value + source
        pg_host = data["pg_host"]
        assert "value" in pg_host
        assert "source" in pg_host
        assert pg_host["source"] in ("default", "environment", "database")

    def test_secrets_still_masked(self, app) -> None:
        client = TestClient(app, raise_server_exceptions=False)
        resp = client.get("/settings")
        data = resp.json()["settings"]
        assert data["pg_password"]["value"] == "********"
        assert data["openai_api_key"]["value"] == "********"
