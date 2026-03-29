# 09 — Health: Neo4j Connectivity Check

Add Neo4j to Opiko's `/health` endpoint so that monitoring systems can detect
when the graph store is unavailable.

---

## Design Notes

- Follow the exact same pattern used for `check_object_store` — it already handles the optional-store case
- When `neo4j_enabled = False`, Neo4j is not included in the health report at all — `overall_healthy` is unaffected
- When Neo4j is enabled but the driver failed to initialize, it still appears in the report as `healthy: false`
- The `health_check_timeout` setting already covers the entire `check_all` call — no separate timeout needed

---

## `src/opiko/health.py` — Add `check_neo4j`

### New method: `check_neo4j`

Add this method after `check_object_store`. Behaviour:

1. Get `driver = self._conn.neo4j_driver`
2. If `driver is None`: return `None` — Neo4j is disabled or unavailable, do not include in report
3. Record start time
4. In a try block: open a session, run `RETURN 1 AS ok`, read one record
5. On success: return `StoreHealth(name="neo4j", healthy=True, latency_ms=elapsed)`
6. On any exception: return `StoreHealth(name="neo4j", healthy=False, latency_ms=elapsed, error=str(exc))`

### Update `check_all`

After `obj_health = await self.check_object_store()` and its append block, add:

```python
neo4j_health = await self.check_neo4j()
if neo4j_health is not None:
    results.append(neo4j_health)
```

---

## Expected Responses

**All stores healthy (Neo4j enabled):**
```json
{
  "stores": [
    {"name": "postgresql", "healthy": true, "latency_ms": 2.1},
    {"name": "mongodb",    "healthy": true, "latency_ms": 1.8},
    {"name": "qdrant",     "healthy": true, "latency_ms": 3.2},
    {"name": "neo4j",      "healthy": true, "latency_ms": 4.5}
  ],
  "overall_healthy": true
}
```
HTTP 200.

**Neo4j down:**
```json
{
  "stores": [
    {"name": "postgresql", "healthy": true,  "latency_ms": 2.1},
    {"name": "mongodb",    "healthy": true,  "latency_ms": 1.8},
    {"name": "qdrant",     "healthy": true,  "latency_ms": 3.2},
    {"name": "neo4j",      "healthy": false, "latency_ms": 5001.0, "error": "..."}
  ],
  "overall_healthy": false
}
```
HTTP 503.

**Neo4j disabled (`neo4j_enabled = False`):**
```json
{
  "stores": [
    {"name": "postgresql", "healthy": true, "latency_ms": 2.1},
    {"name": "mongodb",    "healthy": true, "latency_ms": 1.8},
    {"name": "qdrant",     "healthy": true, "latency_ms": 3.2}
  ],
  "overall_healthy": true
}
```
HTTP 200. Neo4j does not appear; `overall_healthy` is unaffected.

---

## Checklist

- [ ] `HealthChecker.check_neo4j` method added
- [ ] Returns `None` when `neo4j_driver` is `None` (disabled or init failed)
- [ ] Returns `StoreHealth` with correct name, latency, and error on failure
- [ ] `check_all` appends Neo4j health only when `check_neo4j` returns non-`None`
- [ ] Neo4j down → HTTP 503 from `/health`
- [ ] Neo4j disabled → Neo4j absent from report, HTTP 200
