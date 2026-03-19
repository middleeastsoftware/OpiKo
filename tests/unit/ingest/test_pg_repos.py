"""Tests for PG repo domain <-> ORM conversions."""

import uuid
from datetime import UTC, datetime

from opiko.ingest.db.pg_models import (
    DocumentModel,
    DocumentStatus,
    FileType,
)
from opiko.ingest.models import Document
from opiko.ingest.repositories.pg_document import PgDocumentRepo


def test_document_to_domain() -> None:
    model = DocumentModel(
        id=uuid.uuid4(),
        source="/data/test.pdf",
        file_type=FileType.pdf,
        content_hash="a" * 64,
        status=DocumentStatus.pending,
        total_chunks=5,
        collection="default",
        profile="default",
        created_at=datetime.now(UTC),
        updated_at=datetime.now(UTC),
    )
    doc = PgDocumentRepo._to_domain(model)
    assert doc.id == model.id
    assert doc.source == model.source
    assert doc.content == ""  # not stored in PG
    assert doc.metadata == {}  # not stored in PG
    assert doc.total_chunks == 5


def test_document_to_model() -> None:
    doc = Document(
        id=uuid.uuid4(),
        source="/data/test.pdf",
        content="raw text that should be ignored",
        file_type=FileType.pdf,
        content_hash="a" * 64,
        metadata={"key": "ignored"},
        status=DocumentStatus.pending,
        total_chunks=None,
        profile=None,
        created_at=datetime.now(UTC),
        updated_at=datetime.now(UTC),
    )
    model = PgDocumentRepo._to_model(doc)
    assert model.id == doc.id
    assert model.source == doc.source
    assert model.file_type == FileType.pdf
