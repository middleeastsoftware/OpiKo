"""Integration tests for PgDocumentRepo against real PostgreSQL."""

import uuid

import pytest

from opiko.ingest.db.pg_models import DocumentStatus
from opiko.ingest.repositories.pg_document import PgDocumentRepo

from .conftest import make_document


@pytest.fixture
def repo(pg_session_factory) -> PgDocumentRepo:
    return PgDocumentRepo(pg_session_factory)


async def test_create_and_get_by_id(repo: PgDocumentRepo) -> None:
    doc = make_document()
    created = await repo.create(doc)
    assert created.id == doc.id

    fetched = await repo.get_by_id(doc.id)
    assert fetched is not None
    assert fetched.source == doc.source


async def test_get_by_id_not_found(repo: PgDocumentRepo) -> None:
    result = await repo.get_by_id(uuid.uuid4())
    assert result is None


async def test_get_by_hash(repo: PgDocumentRepo) -> None:
    doc = make_document()
    await repo.create(doc)
    found = await repo.get_by_hash(doc.content_hash)
    assert found is not None
    assert found.id == doc.id


async def test_list_with_status_filter(repo: PgDocumentRepo) -> None:
    d1 = make_document(status=DocumentStatus.pending)
    d2 = make_document(status=DocumentStatus.completed)
    await repo.create(d1)
    await repo.create(d2)

    pending = await repo.list(status=DocumentStatus.pending)
    assert any(d.id == d1.id for d in pending)


async def test_update_status(repo: PgDocumentRepo) -> None:
    doc = make_document()
    await repo.create(doc)
    await repo.update_status(doc.id, DocumentStatus.loading)
    fetched = await repo.get_by_id(doc.id)
    assert fetched is not None
    assert fetched.status == DocumentStatus.loading


async def test_delete(repo: PgDocumentRepo) -> None:
    doc = make_document()
    await repo.create(doc)
    await repo.delete(doc.id)
    assert await repo.get_by_id(doc.id) is None


async def test_count(repo: PgDocumentRepo) -> None:
    doc = make_document()
    await repo.create(doc)
    total = await repo.count()
    assert total >= 1

    status_count = await repo.count(status=DocumentStatus.pending)
    assert status_count >= 1
