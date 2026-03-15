"""Integration tests for MongoMetadataRepo and MongoEnrichmentRepo."""

import uuid

import pytest

from opiko.ingest.db.mongo_client import create_mongo_client, get_mongo_database
from opiko.ingest.repositories.mongo_enrichment import MongoEnrichmentRepo
from opiko.ingest.repositories.mongo_metadata import MongoMetadataRepo
from opiko.shared.config import OpiKoSettings


@pytest.fixture
async def mongo_db():
    settings = OpiKoSettings(mongo_database="opiko_test")
    client = create_mongo_client(settings)
    db = get_mongo_database(client, settings)
    yield db
    await client.drop_database("opiko_test")
    client.close()


@pytest.fixture
def metadata_repo(mongo_db) -> MongoMetadataRepo:
    return MongoMetadataRepo(mongo_db)


@pytest.fixture
def enrichment_repo(mongo_db) -> MongoEnrichmentRepo:
    return MongoEnrichmentRepo(mongo_db)


# -- MongoMetadataRepo --


async def test_metadata_upsert_and_get(metadata_repo: MongoMetadataRepo) -> None:
    doc_id = uuid.uuid4()
    metadata = {
        "document_id": str(doc_id),
        "file_size": 1024,
        "author": "test",
        "custom_tags": ["legal", "contract"],
    }
    await metadata_repo.upsert(doc_id, metadata)

    fetched = await metadata_repo.get(doc_id)
    assert fetched is not None
    assert fetched["file_size"] == 1024
    assert fetched["author"] == "test"


async def test_metadata_upsert_overwrites(
    metadata_repo: MongoMetadataRepo,
) -> None:
    doc_id = uuid.uuid4()
    await metadata_repo.upsert(doc_id, {"document_id": str(doc_id), "v": 1})
    await metadata_repo.upsert(doc_id, {"document_id": str(doc_id), "v": 2})

    fetched = await metadata_repo.get(doc_id)
    assert fetched is not None
    assert fetched["v"] == 2


async def test_metadata_delete(metadata_repo: MongoMetadataRepo) -> None:
    doc_id = uuid.uuid4()
    await metadata_repo.upsert(doc_id, {"document_id": str(doc_id)})
    await metadata_repo.delete(doc_id)
    assert await metadata_repo.get(doc_id) is None


async def test_metadata_search_by_tags(
    metadata_repo: MongoMetadataRepo,
) -> None:
    d1 = uuid.uuid4()
    d2 = uuid.uuid4()
    await metadata_repo.upsert(
        d1, {"document_id": str(d1), "custom_tags": ["legal", "contract"]}
    )
    await metadata_repo.upsert(
        d2, {"document_id": str(d2), "custom_tags": ["legal", "memo"]}
    )

    results = await metadata_repo.search_by_tags(["legal"])
    assert len(results) == 2

    results = await metadata_repo.search_by_tags(["contract"])
    assert len(results) == 1


# -- MongoEnrichmentRepo --


async def test_enrichment_upsert_and_get(
    enrichment_repo: MongoEnrichmentRepo,
) -> None:
    chunk_id = uuid.uuid4()
    enrichment = {
        "chunk_id": str(chunk_id),
        "summary": "A test summary",
        "entities": ["Person:Alice"],
        "keywords": ["test", "summary"],
    }
    await enrichment_repo.upsert(chunk_id, enrichment)

    fetched = await enrichment_repo.get_by_chunk(chunk_id)
    assert fetched is not None
    assert fetched["summary"] == "A test summary"


async def test_enrichment_bulk_upsert(
    enrichment_repo: MongoEnrichmentRepo,
) -> None:
    doc_id = uuid.uuid4()
    chunk_ids = [uuid.uuid4() for _ in range(3)]
    enrichments = [
        {
            "chunk_id": str(cid),
            "document_id": str(doc_id),
            "summary": f"Summary {i}",
        }
        for i, cid in enumerate(chunk_ids)
    ]
    await enrichment_repo.bulk_upsert(enrichments)

    for cid in chunk_ids:
        fetched = await enrichment_repo.get_by_chunk(cid)
        assert fetched is not None


async def test_enrichment_get_by_document(
    enrichment_repo: MongoEnrichmentRepo,
) -> None:
    doc_id = uuid.uuid4()
    for i in range(3):
        cid = uuid.uuid4()
        await enrichment_repo.upsert(
            cid,
            {"chunk_id": str(cid), "document_id": str(doc_id), "idx": i},
        )

    results = await enrichment_repo.get_by_document(doc_id)
    assert len(results) == 3


async def test_enrichment_delete_by_document(
    enrichment_repo: MongoEnrichmentRepo,
) -> None:
    doc_id = uuid.uuid4()
    for _ in range(2):
        cid = uuid.uuid4()
        await enrichment_repo.upsert(
            cid,
            {"chunk_id": str(cid), "document_id": str(doc_id)},
        )

    count = await enrichment_repo.delete_by_document(doc_id)
    assert count == 2
    assert await enrichment_repo.get_by_document(doc_id) == []
