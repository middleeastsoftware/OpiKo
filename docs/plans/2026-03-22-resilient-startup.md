# Resilient Application Startup Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Make OpiKo start successfully even when individual storage backends are unavailable, and fix MongoDB default credentials to match PG conventions.

**Architecture:** Add per-store initialization with error catching in `ConnectionManager`, track store readiness state, update the lifespan to handle partial initialization gracefully. The health endpoint already handles individual store checks — we just need to survive startup to reach it.

**Tech Stack:** Python 3.13, FastAPI lifespan, Motor (MongoDB), SQLAlchemy async, Qdrant client, loguru

---

### Task 1: Fix MongoDB Default Credentials

**Files:**
- Modify: `src/opiko/shared/config.py:40-41`
- Test: `tests/unit/shared/test_config.py`

**Step 1: Write the failing test**

```python
# In tests/unit/shared/test_config.py — add this test

def test_mongo_dsn_includes_auth_by_default():
    """Default settings should produce an authenticated MongoDB DSN."""
    settings = OpiKoSettings(
        _env_file=None,  # ignore .env
    )
    assert "opiko" in settings.mongo_dsn
    assert "@" in settings.mongo_dsn  # auth credentials present
```

**Step 2: Run test to verify it fails**

Run: `uv run pytest tests/unit/shared/test_config.py::test_mongo_dsn_includes_auth_by_default -v`
Expected: FAIL — current defaults are empty strings, so `@` is not in DSN

**Step 3: Fix the defaults**

In `src/opiko/shared/config.py`, change:

```python
# Before
mongo_user: str = ""
mongo_password: str = ""

# After
mongo_user: str = "opiko"
mongo_password: str = "opiko"
```

**Step 4: Run test to verify it passes**

Run: `uv run pytest tests/unit/shared/test_config.py::test_mongo_dsn_includes_auth_by_default -v`
Expected: PASS

**Step 5: Commit**

```bash
git add src/opiko/shared/config.py tests/unit/shared/test_config.py
git commit -m "fix: set MongoDB default credentials to match PG conventions"
```

---

### Task 2: Add Store Readiness Tracking to ConnectionManager

**Files:**
- Modify: `src/opiko/ingest/db/connections.py`
- Test: `tests/unit/ingest/test_connections_resilient.py` (new)

**Step 1: Write the failing test**

```python
# tests/unit/ingest/test_connections_resilient.py

from unittest.mock import AsyncMock, patch, MagicMock
import pytest
from opiko.ingest.db.connections import ConnectionManager
from opiko.shared.config import OpiKoSettings


@pytest.fixture
def settings() -> OpiKoSettings:
    return OpiKoSettings(_env_file=None)


async def test_initialize_tracks_store_readiness(settings: OpiKoSettings):
    """ConnectionManager should track which stores initialized successfully."""
    cm = ConnectionManager(settings)
    # Before init, nothing is ready
    assert cm.store_status == {}

    # After init (mocked), stores should have status entries
    with (
        patch("opiko.ingest.db.connections.create_engine") as mock_engine,
        patch("opiko.ingest.db.connections.create_session_factory") as mock_sf,
        patch("opiko.ingest.db.connections.create_mongo_client") as mock_mc,
        patch("opiko.ingest.db.connections.get_mongo_database") as mock_mdb,
        patch("opiko.ingest.db.connections.ensure_mongo_indexes", new_callable=AsyncMock),
        patch("opiko.ingest.db.connections.AsyncQdrantClient"),
    ):
        mock_sf.return_value = MagicMock()
        mock_mc.return_value = MagicMock()
        mock_mdb.return_value = MagicMock()
        await cm.initialize()

    assert cm.store_status["postgresql"] is True
    assert cm.store_status["mongodb"] is True
    assert cm.store_status["qdrant"] is True


async def test_initialize_survives_mongo_failure(settings: OpiKoSettings):
    """App should start even if MongoDB is unavailable."""
    cm = ConnectionManager(settings)

    with (
        patch("opiko.ingest.db.connections.create_engine"),
        patch("opiko.ingest.db.connections.create_session_factory") as mock_sf,
        patch("opiko.ingest.db.connections.create_mongo_client") as mock_mc,
        patch("opiko.ingest.db.connections.get_mongo_database") as mock_mdb,
        patch(
            "opiko.ingest.db.connections.ensure_mongo_indexes",
            new_callable=AsyncMock,
            side_effect=Exception("Authentication failed."),
        ),
        patch("opiko.ingest.db.connections.AsyncQdrantClient"),
    ):
        mock_sf.return_value = MagicMock()
        mock_mc.return_value = MagicMock()
        mock_mdb.return_value = MagicMock()
        await cm.initialize()  # should NOT raise

    assert cm.store_status["postgresql"] is True
    assert cm.store_status["mongodb"] is False
    assert cm.store_status["qdrant"] is True


async def test_initialize_survives_pg_failure(settings: OpiKoSettings):
    """App should start even if PostgreSQL is unavailable."""
    cm = ConnectionManager(settings)

    with (
        patch(
            "opiko.ingest.db.connections.create_engine",
            side_effect=Exception("Connection refused"),
        ),
        patch("opiko.ingest.db.connections.create_mongo_client") as mock_mc,
        patch("opiko.ingest.db.connections.get_mongo_database") as mock_mdb,
        patch("opiko.ingest.db.connections.ensure_mongo_indexes", new_callable=AsyncMock),
        patch("opiko.ingest.db.connections.AsyncQdrantClient"),
    ):
        mock_mc.return_value = MagicMock()
        mock_mdb.return_value = MagicMock()
        await cm.initialize()  # should NOT raise

    assert cm.store_status["postgresql"] is False
    assert cm.store_status["mongodb"] is True
    assert cm.store_status["qdrant"] is True


async def test_initialize_survives_all_stores_down(settings: OpiKoSettings):
    """App should start even if all stores are down."""
    cm = ConnectionManager(settings)

    with (
        patch(
            "opiko.ingest.db.connections.create_engine",
            side_effect=Exception("PG down"),
        ),
        patch(
            "opiko.ingest.db.connections.create_mongo_client",
            side_effect=Exception("Mongo down"),
        ),
        patch(
            "opiko.ingest.db.connections.AsyncQdrantClient",
            side_effect=Exception("Qdrant down"),
        ),
    ):
        await cm.initialize()  # should NOT raise

    assert cm.store_status["postgresql"] is False
    assert cm.store_status["mongodb"] is False
    assert cm.store_status["qdrant"] is False
```

**Step 2: Run tests to verify they fail**

Run: `uv run pytest tests/unit/ingest/test_connections_resilient.py -v`
Expected: FAIL — `store_status` attribute doesn't exist, and `initialize()` will raise on failure

**Step 3: Implement resilient initialization**

In `src/opiko/ingest/db/connections.py`, refactor `initialize()`:

```python
"""Manages lifecycle of all storage connections."""

from __future__ import annotations

from types import TracebackType
from typing import TYPE_CHECKING

from loguru import logger
from motor.motor_asyncio import AsyncIOMotorClient, AsyncIOMotorDatabase
from qdrant_client import AsyncQdrantClient
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from opiko.ingest.db.mongo_client import (
    create_mongo_client,
    ensure_mongo_indexes,
    get_mongo_database,
)
from opiko.ingest.db.pg_session import create_engine, create_session_factory
from opiko.shared.config import OpiKoSettings

if TYPE_CHECKING:
    from opiko.ingest.repositories.object_store import BaseObjectStore


class ConnectionManager:
    """Manages lifecycle of all storage connections."""

    def __init__(self, settings: OpiKoSettings) -> None:
        self._settings = settings
        self._pg_engine: AsyncEngine | None = None
        self._pg_session_factory: async_sessionmaker[AsyncSession] | None = None
        self._mongo_client: AsyncIOMotorClient | None = None  # type: ignore[type-arg]
        self._mongo_db: AsyncIOMotorDatabase | None = None  # type: ignore[type-arg]
        self._qdrant_client: AsyncQdrantClient | None = None
        self._object_store: BaseObjectStore | None = None
        self._store_status: dict[str, bool] = {}

    @property
    def store_status(self) -> dict[str, bool]:
        """Per-store initialization status."""
        return dict(self._store_status)

    async def initialize(self) -> None:
        """Initialize all storage connections.

        Each store is initialized independently — a failure in one store
        does not prevent the others from starting.  The application can
        serve health-check and diagnostic traffic even in a degraded state.
        """
        await self._init_pg()
        await self._init_mongo()
        await self._init_qdrant()
        await self._init_object_store()

        healthy = [k for k, v in self._store_status.items() if v]
        degraded = [k for k, v in self._store_status.items() if not v]
        if degraded:
            logger.warning(
                "Degraded startup — some stores failed to initialize",
                healthy=healthy,
                degraded=degraded,
            )
        else:
            logger.info("All stores initialized successfully", stores=healthy)

    async def _init_pg(self) -> None:
        try:
            self._pg_engine = create_engine(self._settings)
            self._pg_session_factory = create_session_factory(self._pg_engine)
            self._store_status["postgresql"] = True
        except Exception:
            logger.exception("PostgreSQL initialization failed")
            self._store_status["postgresql"] = False

    async def _init_mongo(self) -> None:
        try:
            self._mongo_client = create_mongo_client(self._settings)
            self._mongo_db = get_mongo_database(self._mongo_client, self._settings)
            await ensure_mongo_indexes(self._mongo_db)
            self._store_status["mongodb"] = True
        except Exception:
            logger.exception("MongoDB initialization failed")
            self._store_status["mongodb"] = False

    async def _init_qdrant(self) -> None:
        try:
            self._qdrant_client = AsyncQdrantClient(
                host=self._settings.qdrant_host,
                port=self._settings.qdrant_port,
            )
            self._store_status["qdrant"] = True
        except Exception:
            logger.exception("Qdrant initialization failed")
            self._store_status["qdrant"] = False

    async def _init_object_store(self) -> None:
        if not self._settings.object_store_enabled:
            return
        try:
            from opiko.ingest.repositories.object_store import S3ObjectStore

            self._object_store = S3ObjectStore(
                endpoint=self._settings.object_store_endpoint,
                access_key=self._settings.object_store_access_key,
                secret_key=self._settings.object_store_secret_key,
                bucket=self._settings.object_store_bucket,
                region=self._settings.object_store_region,
            )
            self._store_status["object_store"] = True
        except Exception:
            logger.exception("Object store initialization failed")
            self._store_status["object_store"] = False

    # ... close(), __aenter__, __aexit__, and properties remain unchanged
```

**Step 4: Run tests to verify they pass**

Run: `uv run pytest tests/unit/ingest/test_connections_resilient.py -v`
Expected: PASS (all 4 tests)

**Step 5: Run full test suite to check for regressions**

Run: `uv run pytest tests/unit/ -x -q`
Expected: All passing

**Step 6: Commit**

```bash
git add src/opiko/ingest/db/connections.py tests/unit/ingest/test_connections_resilient.py
git commit -m "feat: resilient per-store initialization with readiness tracking"
```

---

### Task 3: Update Lifespan to Handle Degraded Startup

**Files:**
- Modify: `src/opiko/api/app.py:107-125`

**Step 1: Write the failing test**

```python
# tests/unit/api/test_lifespan_resilient.py

from unittest.mock import AsyncMock, MagicMock, patch
import pytest
from httpx import ASGITransport, AsyncClient


async def test_app_starts_with_degraded_mongo():
    """App should start and serve /health even with MongoDB down."""
    from opiko.api.app import create_app

    mock_conn = MagicMock()
    mock_conn.store_status = {"postgresql": True, "mongodb": False, "qdrant": True}
    mock_conn.pg_session_factory = MagicMock()
    mock_conn.initialize = AsyncMock()
    mock_conn.close = AsyncMock()

    with patch("opiko.api.app.ConnectionManager", return_value=mock_conn):
        with patch("opiko.api.app.SettingsResolver") as mock_resolver_cls:
            mock_resolver = MagicMock()
            mock_resolver.load_overrides = AsyncMock()
            mock_resolver_cls.return_value = mock_resolver

            with patch("opiko.api.app.PgSettingsOverrideRepo"):
                app = create_app()
                transport = ASGITransport(app=app)
                async with AsyncClient(transport=transport, base_url="http://test") as client:
                    resp = await client.get("/health")
                    assert resp.status_code in (200, 503)
                    # App started — that's the important thing
```

**Step 2: Run test to verify it fails**

Run: `uv run pytest tests/unit/api/test_lifespan_resilient.py -v`
Expected: FAIL — imports may not match, `store_status` not used yet

**Step 3: Update the lifespan function**

In `src/opiko/api/app.py`, wrap lifespan with error handling for settings resolver (which needs PG):

```python
@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
    from opiko.shared.repositories.pg_settings import PgSettingsOverrideRepo
    from opiko.shared.settings_resolver import SettingsResolver

    settings = get_settings()
    conn = ConnectionManager(settings)
    await conn.initialize()

    app.state.connections = conn
    app.state.settings = settings
    app.state.store_status = conn.store_status

    # Settings resolver needs PG — skip if PG is down
    if conn.store_status.get("postgresql"):
        try:
            override_repo = PgSettingsOverrideRepo(conn.pg_session_factory)
            settings_resolver = SettingsResolver(settings, override_repo)
            await settings_resolver.load_overrides()
            app.state.settings_resolver = settings_resolver
        except Exception:
            from loguru import logger
            logger.exception("Failed to load settings overrides — using defaults")
            app.state.settings_resolver = SettingsResolver(settings, None)
    else:
        from loguru import logger
        logger.warning("PostgreSQL unavailable — settings overrides disabled")
        app.state.settings_resolver = SettingsResolver(settings, None)

    yield
    await conn.close()
```

**Note:** This requires `SettingsResolver` to accept `None` for the repo (fallback to base settings only). Check if it already does — if not, a small tweak is needed.

**Step 4: Run test to verify it passes**

Run: `uv run pytest tests/unit/api/test_lifespan_resilient.py -v`
Expected: PASS

**Step 5: Run full test suite**

Run: `uv run pytest tests/unit/ -x -q`
Expected: All passing

**Step 6: Commit**

```bash
git add src/opiko/api/app.py tests/unit/api/test_lifespan_resilient.py
git commit -m "feat: graceful degradation in app lifespan when stores are unavailable"
```

---

### Task 4: Verify SettingsResolver Handles None Repo Gracefully

**Files:**
- Modify: `src/opiko/shared/settings_resolver.py` (if needed)
- Test: existing tests or new test

**Step 1: Read SettingsResolver to check if it handles None repo**

Read `src/opiko/shared/settings_resolver.py` and check the constructor and `load_overrides()`.

**Step 2: If repo=None is not handled, add a guard**

```python
# In SettingsResolver.__init__
def __init__(self, settings: OpiKoSettings, override_repo: PgSettingsOverrideRepo | None) -> None:
    self._settings = settings
    self._override_repo = override_repo
    self._overrides: dict = {}

# In SettingsResolver.load_overrides
async def load_overrides(self) -> None:
    if self._override_repo is None:
        return
    # ... existing logic
```

**Step 3: Write a test if needed**

```python
async def test_settings_resolver_with_no_repo():
    from opiko.shared.settings_resolver import SettingsResolver
    from opiko.shared.config import OpiKoSettings

    settings = OpiKoSettings(_env_file=None)
    resolver = SettingsResolver(settings, None)
    await resolver.load_overrides()  # should not raise
    # Should return base settings for any collection
```

**Step 4: Run test, commit**

```bash
git add src/opiko/shared/settings_resolver.py tests/...
git commit -m "fix: SettingsResolver gracefully handles missing override repo"
```

---

### Task 5: Add Startup Log Banner with Store Status

**Files:**
- Modify: `src/opiko/api/app.py`

**Step 1: Add a startup status log after initialization**

After `conn.initialize()` in the lifespan, log a clear status summary:

```python
from loguru import logger

status = conn.store_status
ready = [k for k, v in status.items() if v]
down = [k for k, v in status.items() if not v]

if down:
    logger.warning(
        "OpiKo started in DEGRADED mode — "
        f"ready: {ready}, unavailable: {down}"
    )
else:
    logger.info(f"OpiKo started — all stores ready: {ready}")
```

This is a small addition — no separate test needed since the ConnectionManager tests already cover the status tracking.

**Step 2: Commit**

```bash
git add src/opiko/api/app.py
git commit -m "feat: log store readiness status on startup"
```

---

### Task 6: Run Full Test Suite and Lint

**Step 1: Run all tests**

Run: `uv run pytest tests/ -x -q`
Expected: All passing (existing + new)

**Step 2: Run linter**

Run: `uv run ruff check src/ tests/ --fix && uv run ruff format src/ tests/`
Expected: Clean

**Step 3: Run type checker**

Run: `uv run mypy src/opiko/ingest/db/connections.py src/opiko/api/app.py src/opiko/shared/config.py`
Expected: Clean (or only pre-existing issues)

**Step 4: Final commit if any lint fixes**

```bash
git add -u
git commit -m "style: lint and format fixes"
```

---

## Summary of Changes

| File | Change | Why |
|------|--------|-----|
| `src/opiko/shared/config.py` | `mongo_user`/`mongo_password` default to `"opiko"` | Match PG convention, prevent unauthenticated connections |
| `src/opiko/ingest/db/connections.py` | Per-store init with try/except, `store_status` property | Survive individual store failures |
| `src/opiko/api/app.py` | Lifespan handles degraded state, skip settings resolver if PG down | App starts even with stores down |
| `src/opiko/shared/settings_resolver.py` | Accept `None` repo | Support degraded mode without PG |
| `tests/unit/ingest/test_connections_resilient.py` | 4 tests for resilient init | Verify graceful degradation |
| `tests/unit/api/test_lifespan_resilient.py` | 1 test for degraded startup | Verify app starts with stores down |
| `tests/unit/shared/test_config.py` | 1 test for mongo defaults | Verify auth credentials in DSN |

## Design Decisions

1. **Log + continue, never crash**: Matches the existing OpiKo principle ("skip + log, never crash the pipeline") applied to startup.
2. **Per-store isolation**: Each store initializes independently. PG failure doesn't prevent Mongo from starting.
3. **Health endpoint always reachable**: The existing `HealthChecker` already handles individual store checks gracefully — we just need to survive long enough to serve it.
4. **No retry loop at startup**: Retries belong in orchestration (Tilt/K8s liveness probes), not in the app. The app reports its state honestly.
