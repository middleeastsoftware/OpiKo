"""Tests for ingest API endpoints."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from opiko.api.app import create_app
from opiko.api.deps import (
    get_connections,
    get_embed_job,
    get_ingest_pipeline,
    get_settings,
)
from opiko.ingest.db.pg_models import DocumentStatus, JobStatus
from opiko.ingest.models import Document, IngestJob, IngestReport
from opiko.shared.config import OpiKoSettings


def _make_settings() -> OpiKoSettings:
    return OpiKoSettings(pg_password="test")


def _make_job(
    status: JobStatus = JobStatus.completed,
) -> IngestJob:
    return IngestJob(
        id=uuid.uuid4(),
        status=status,
        total_docs=2,
        succeeded=2,
        started_at=datetime.now(UTC),
        completed_at=datetime.now(UTC),
        duration_seconds=1.5,
    )


def _make_document() -> Document:
    return Document(
        id=uuid.uuid4(),
        source="/test/doc.pdf",
        content="",
        file_type="pdf",
        content_hash="a" * 64,
        status=DocumentStatus.completed,
        total_chunks=3,
        created_at=datetime.now(UTC),
        updated_at=datetime.now(UTC),
    )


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


class TestIngestRun:
    def test_run_returns_report(self, app) -> None:
        job = _make_job()
        report = IngestReport(job=job, errors=[])
        mock_pipeline = AsyncMock()
        mock_pipeline.run = AsyncMock(return_value=report)

        app.dependency_overrides[get_ingest_pipeline] = lambda: mock_pipeline

        client = TestClient(app, raise_server_exceptions=False)
        response = client.post(
            "/ingest/run",
            json={"source": "/test/docs"},
        )

        assert response.status_code == 200
        data = response.json()
        assert data["job"]["status"] == "completed"


class TestListJobs:
    def test_list_jobs(self, app) -> None:
        jobs = [_make_job(), _make_job()]

        with patch(
            "opiko.ingest.repositories.pg_job.PgJobRepo.list",
            new_callable=AsyncMock,
            return_value=jobs,
        ):
            client = TestClient(app, raise_server_exceptions=False)
            response = client.get("/ingest/jobs?limit=10&offset=0")

        assert response.status_code == 200
        assert len(response.json()) == 2


class TestGetJob:
    def test_get_job_found(self, app) -> None:
        job = _make_job()

        with (
            patch(
                "opiko.ingest.repositories.pg_job.PgJobRepo.get_by_id",
                new_callable=AsyncMock,
                return_value=job,
            ),
            patch(
                "opiko.ingest.repositories.pg_job.PgJobRepo.get_errors",
                new_callable=AsyncMock,
                return_value=[],
            ),
        ):
            client = TestClient(app, raise_server_exceptions=False)
            response = client.get(f"/ingest/jobs/{job.id}")

        assert response.status_code == 200
        data = response.json()
        assert data["job"]["status"] == "completed"
        assert data["errors"] == []

    def test_get_job_not_found(self, app) -> None:
        with patch(
            "opiko.ingest.repositories.pg_job.PgJobRepo.get_by_id",
            new_callable=AsyncMock,
            return_value=None,
        ):
            client = TestClient(app, raise_server_exceptions=False)
            response = client.get(f"/ingest/jobs/{uuid.uuid4()}")

        assert response.status_code == 404


class TestEmbed:
    def test_embed_returns_count(self, app) -> None:
        mock_job = AsyncMock()
        mock_job.run = AsyncMock(return_value=15)

        app.dependency_overrides[get_embed_job] = lambda: mock_job

        client = TestClient(app, raise_server_exceptions=False)
        response = client.post("/ingest/embed")

        assert response.status_code == 200
        assert response.json()["count"] == 15


class TestEnrich:
    def test_enrich_returns_count(self, app) -> None:
        with (
            patch(
                "opiko.ingest.enrichment.scheduler.get_enrichers",
                new_callable=AsyncMock,
                return_value=[MagicMock()],
            ),
            patch(
                "opiko.ingest.jobs.enrich_job.EnrichJob.run",
                new_callable=AsyncMock,
                return_value=10,
            ),
        ):
            client = TestClient(app, raise_server_exceptions=False)
            response = client.post(
                "/ingest/enrich",
                json={"force": False},
            )

        assert response.status_code == 200
        assert response.json()["count"] == 10


class TestListDocuments:
    def test_list_documents(self, app) -> None:
        docs = [_make_document()]

        with patch(
            "opiko.ingest.repositories.pg_document.PgDocumentRepo.list",
            new_callable=AsyncMock,
            return_value=docs,
        ):
            client = TestClient(app, raise_server_exceptions=False)
            response = client.get("/ingest/documents")

        assert response.status_code == 200
        assert len(response.json()) == 1


class TestGetDocument:
    def test_get_document_found(self, app) -> None:
        doc = _make_document()

        with (
            patch(
                "opiko.ingest.repositories.pg_document.PgDocumentRepo.get_by_id",
                new_callable=AsyncMock,
                return_value=doc,
            ),
            patch(
                "opiko.ingest.repositories.pg_chunk.PgChunkRepo.get_by_document",
                new_callable=AsyncMock,
                return_value=[],
            ),
        ):
            client = TestClient(app, raise_server_exceptions=False)
            response = client.get(f"/ingest/documents/{doc.id}")

        assert response.status_code == 200
        data = response.json()
        assert data["document"]["source"] == "/test/doc.pdf"
        assert data["chunks"] == []

    def test_get_document_not_found(self, app) -> None:
        with patch(
            "opiko.ingest.repositories.pg_document.PgDocumentRepo.get_by_id",
            new_callable=AsyncMock,
            return_value=None,
        ):
            client = TestClient(app, raise_server_exceptions=False)
            response = client.get(
                f"/ingest/documents/{uuid.uuid4()}",
            )

        assert response.status_code == 404


class TestReset:
    def test_reset_requires_confirm(self, app) -> None:
        client = TestClient(app, raise_server_exceptions=False)
        response = client.post(
            "/ingest/reset",
            json={"confirm": False},
        )
        assert response.status_code == 400
