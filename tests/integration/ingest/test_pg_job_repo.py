"""Integration tests for PgJobRepo."""

import uuid
from datetime import UTC, datetime

import pytest

from opiko.ingest.db.pg_models import ErrorStep, JobStatus
from opiko.ingest.models import IngestError, IngestJob
from opiko.ingest.repositories.pg_document import PgDocumentRepo
from opiko.ingest.repositories.pg_job import PgJobRepo

from .conftest import make_document


@pytest.fixture
def doc_repo(pg_session_factory) -> PgDocumentRepo:
    return PgDocumentRepo(pg_session_factory)


@pytest.fixture
def repo(pg_session_factory) -> PgJobRepo:
    return PgJobRepo(pg_session_factory)


def _make_job(**overrides) -> IngestJob:
    defaults = dict(
        id=uuid.uuid4(),
        status=JobStatus.running,
        total_docs=0,
        succeeded=0,
        failed=0,
        skipped=0,
        started_at=datetime.now(UTC),
    )
    defaults.update(overrides)
    return IngestJob(**defaults)


def _make_error(job_id: uuid.UUID, **overrides) -> IngestError:
    defaults = dict(
        id=uuid.uuid4(),
        job_id=job_id,
        error_type="ValueError",
        message="test error",
        step=ErrorStep.loading,
        created_at=datetime.now(UTC),
    )
    defaults.update(overrides)
    return IngestError(**defaults)


async def test_create_and_get_by_id(repo: PgJobRepo) -> None:
    job = _make_job()
    created = await repo.create(job)
    assert created.id == job.id

    fetched = await repo.get_by_id(job.id)
    assert fetched is not None
    assert fetched.status == JobStatus.running


async def test_get_by_id_not_found(repo: PgJobRepo) -> None:
    result = await repo.get_by_id(uuid.uuid4())
    assert result is None


async def test_update_stats(repo: PgJobRepo) -> None:
    job = _make_job()
    await repo.create(job)

    await repo.update_stats(
        job.id,
        total_docs=10,
        succeeded=8,
        failed=2,
        skipped=0,
        status=JobStatus.completed,
    )
    fetched = await repo.get_by_id(job.id)
    assert fetched is not None
    assert fetched.total_docs == 10
    assert fetched.succeeded == 8
    assert fetched.failed == 2
    assert fetched.status == JobStatus.completed


async def test_list_jobs(repo: PgJobRepo) -> None:
    j1 = _make_job()
    j2 = _make_job()
    await repo.create(j1)
    await repo.create(j2)

    jobs = await repo.list()
    assert len(jobs) >= 2


async def test_record_error(
    repo: PgJobRepo, doc_repo: PgDocumentRepo
) -> None:
    job = _make_job()
    await repo.create(job)

    doc = make_document()
    await doc_repo.create(doc)

    err = _make_error(job.id, document_id=doc.id)
    await repo.record_error(err)

    errors = await repo.get_errors(job.id)
    assert len(errors) == 1
    assert errors[0].document_id == doc.id


async def test_get_failed_doc_ids(
    repo: PgJobRepo, doc_repo: PgDocumentRepo
) -> None:
    job = _make_job()
    await repo.create(job)

    doc = make_document()
    await doc_repo.create(doc)

    err = _make_error(job.id, document_id=doc.id)
    await repo.record_error(err)

    failed_ids = await repo.get_failed_doc_ids(job.id)
    assert doc.id in failed_ids
