"""Tests for upload API endpoints."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi.testclient import TestClient

from opiko.api.app import create_app
from opiko.api.deps import (
    get_connections,
    get_settings,
    get_settings_resolver,
    get_upload_handler,
)
from opiko.ingest.db.pg_models import JobStatus
from opiko.ingest.models import IngestJob, IngestReport
from opiko.shared.config import OpiKoSettings
from opiko.shared.exceptions import UploadError


def _make_settings() -> OpiKoSettings:
    return OpiKoSettings(pg_password="test")


def _make_report() -> IngestReport:
    job = IngestJob(
        id=uuid.uuid4(),
        status=JobStatus.completed,
        total_docs=1,
        succeeded=1,
        started_at=datetime.now(UTC),
        completed_at=datetime.now(UTC),
        duration_seconds=0.5,
    )
    return IngestReport(job=job, errors=[])


@pytest.fixture
def app():
    app = create_app()
    mock_conn = MagicMock()
    mock_conn.pg_session_factory = MagicMock()
    mock_conn.mongo_db = MagicMock()
    mock_conn.qdrant_client = MagicMock()

    # The upload endpoint resolves collection-level chunking settings; provide
    # a stub resolver so the dependency doesn't read unset app.state.
    mock_resolver = MagicMock()
    mock_resolver.get_effective_for_collection = AsyncMock(return_value={})

    app.dependency_overrides[get_connections] = lambda: mock_conn
    app.dependency_overrides[get_settings] = lambda: _make_settings()
    app.dependency_overrides[get_settings_resolver] = lambda: mock_resolver
    yield app
    app.dependency_overrides.clear()


class TestUploadSingle:
    def test_upload_single_file(self, app) -> None:
        report = _make_report()
        mock_handler = AsyncMock()
        mock_handler.handle_upload = AsyncMock(return_value=report)

        app.dependency_overrides[get_upload_handler] = lambda: mock_handler

        client = TestClient(app, raise_server_exceptions=False)
        response = client.post(
            "/ingest/upload",
            files={"file": ("test.pdf", b"fake pdf content", "application/pdf")},
            data={"collection": "docs"},
        )

        assert response.status_code == 200
        data = response.json()
        assert data["original_filename"] == "test.pdf"
        assert data["file_size_bytes"] == len(b"fake pdf content")
        assert data["report"]["job"]["status"] == "completed"

    def test_upload_unsupported_type(self, app) -> None:
        mock_handler = AsyncMock()
        mock_handler.handle_upload = AsyncMock(
            side_effect=UploadError("Unsupported file type: data.csv"),
        )

        app.dependency_overrides[get_upload_handler] = lambda: mock_handler

        client = TestClient(app, raise_server_exceptions=False)
        response = client.post(
            "/ingest/upload",
            files={"file": ("data.csv", b"a,b,c", "text/csv")},
        )

        assert response.status_code == 400
        assert "UPLOAD_ERROR" in response.json()["error_code"]


class TestUploadBatch:
    def test_upload_batch(self, app) -> None:
        report = _make_report()
        mock_handler = AsyncMock()
        mock_handler.handle_upload = AsyncMock(return_value=report)

        app.dependency_overrides[get_upload_handler] = lambda: mock_handler

        client = TestClient(app, raise_server_exceptions=False)
        response = client.post(
            "/ingest/upload-batch",
            files=[
                ("files", ("a.pdf", b"aaa", "application/pdf")),
                ("files", ("b.md", b"bbb", "text/markdown")),
            ],
            data={"collection": "default"},
        )

        assert response.status_code == 200
        data = response.json()
        assert data["total_files"] == 2
        assert data["succeeded"] == 2
        assert data["failed"] == 0
        assert len(data["results"]) == 2

    def test_upload_batch_partial_failure(self, app) -> None:
        report = _make_report()
        mock_handler = AsyncMock()

        call_count = 0

        async def _side_effect(*args, **kwargs):
            nonlocal call_count
            call_count += 1
            if call_count == 2:
                raise UploadError("File too large")
            return report

        mock_handler.handle_upload = AsyncMock(side_effect=_side_effect)

        app.dependency_overrides[get_upload_handler] = lambda: mock_handler

        client = TestClient(app, raise_server_exceptions=False)
        response = client.post(
            "/ingest/upload-batch",
            files=[
                ("files", ("a.pdf", b"aaa", "application/pdf")),
                ("files", ("b.pdf", b"bbb", "application/pdf")),
            ],
        )

        assert response.status_code == 200
        data = response.json()
        assert data["total_files"] == 2
        assert data["succeeded"] == 1
        assert data["failed"] == 1
