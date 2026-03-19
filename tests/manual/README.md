# OpiKo Manual Test Suite

108 test cases covering all 13 API endpoints, validation boundaries, error paths, and CLI commands.

## Prerequisites

- Docker and Docker Compose
- `uv` package manager
- `jq` command-line JSON processor
- `curl`

## Setup

```bash
# 1. Start infrastructure
docker compose up -d

# 2. Run database migrations
uv run alembic upgrade head

# 3. Start the API server
uv run opiko serve
```

## Running Tests

### Apidog / Postman Collection

1. Import `opiko_api_collection.json` into Apidog or Postman
2. Set the `base_url` variable (default: `http://localhost:8000`)
3. Run folders in order (0-9) — order matters for data dependencies

### curl Test Script

```bash
# Run all tests against localhost:8000
bash tests/manual/curl_tests.sh

# Run against a custom URL
bash tests/manual/curl_tests.sh http://localhost:9000
```

## Execution Order

Order matters because later tests depend on data created by earlier ones:

1. **Sections A-B** (cases 1-9): Docs and health — no dependencies
2. **Section C** (cases 10-21): Ingest files — creates jobs and documents
3. **Sections D-E** (cases 22-39): Jobs and retry — needs jobs from section C
4. **Section F** (cases 40-49): Embed and enrich — needs chunks from section C
5. **Section G** (cases 50-63): Documents — needs documents from section C
6. **Sections I-J** (cases 69-96): Search and history — needs embedded data
7. **Section H** (cases 64-68): Reset — **destructive, run last**
8. **Section K** (cases 97-108): CLI commands — independent

## Test Inventory

| Section | Cases | Endpoint(s) |
|---------|-------|-------------|
| A. OpenAPI & Docs | 1-4 | `/docs`, `/redoc`, `/openapi.json` |
| B. Health | 5-9 | `/health` |
| C. Ingest Run | 10-21 | `POST /ingest/run` |
| D. Ingest Jobs | 22-33 | `GET /ingest/jobs`, `GET /ingest/jobs/{id}` |
| E. Retry | 34-39 | `POST /ingest/jobs/{id}/retry` |
| F. Embed & Enrich | 40-49 | `POST /ingest/embed`, `POST /ingest/enrich` |
| G. Documents | 50-63 | `GET /ingest/documents`, `GET /ingest/documents/{id}` |
| H. Reset | 64-68 | `POST /ingest/reset` |
| I. Search | 69-88 | `POST /retrieve/search` |
| J. Search History | 89-96 | `GET /retrieve/history`, `GET /retrieve/history/{id}` |
| K. CLI Commands | 97-108 | `opiko` CLI |

## Collection Variables

| Variable | Default | Description |
|----------|---------|-------------|
| `base_url` | `http://localhost:8000` | API server URL |
| `job_id` | (set at runtime) | Populated after first ingest run |
| `doc_id` | (set at runtime) | Populated after listing documents |
| `query_id` | (set at runtime) | Populated after first search |
| `random_uuid` | `00000000-0000-0000-0000-000000000000` | Known non-existent UUID |
