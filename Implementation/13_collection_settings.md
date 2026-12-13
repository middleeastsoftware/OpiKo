# 12 — Collection Settings: Per-Collection GraphEnricher Mode

Enable per-collection GraphEnricher mode overrides. Different collections can use
different enrichment strategies — for example, a `legal` collection uses `PARALLEL_HYBRID`
while a `general` collection uses `QUERY_ENRICHMENT`.

---

## Mode Resolution Priority

```
Request-level graph_mode field (highest priority)
  ↓ if absent
Collection-level graph_enricher_default_mode override
  ↓ if absent
System-level settings override (PUT /settings/overrides)
  ↓ if absent
Global default (graph_enricher_default_mode in OpiKoSettings)
```

---

## 1. `src/opiko/api/routers/collection_settings.py` — Add Graph Fields to `_EFFECTIVE_KEYS`

Add to the `_EFFECTIVE_KEYS` tuple:

```python
"graph_enricher_enabled",
"graph_enricher_default_mode",
"graph_enricher_gliner_threshold",
```

This makes these settings visible in `GET /collections/{name}/settings` and
overridable via `PUT /collections/{name}/settings`.

---

## 2. `src/opiko/api/deps.py` — Make `get_graph_enricher` Collection-Aware

Update the `get_graph_enricher` factory to accept `request: Request` and resolve
collection-level overrides before building the enricher.

### Logic

1. Extract `collection` from the request body (attempt `await request.json()`, catch exceptions — body may be absent)
2. Start with global defaults: `effective_enabled = settings_resolver.graph_enricher_enabled`, `effective_mode = settings_resolver.graph_enricher_default_mode`
3. If `collection` is non-empty: fetch collection settings via `PgCollectionSettingsRepo(conn.pg_session_factory).get_all(collection)`. If `graph_enricher_enabled` is in the result, override `effective_enabled`. If `graph_enricher_default_mode` is in the result, override `effective_mode`. Wrap in try/except — on failure, log a warning and continue with global defaults.
4. If `effective_enabled` is `False`: return `None`
5. If `conn.neo4j_driver` is `None`: log warning, return `None`
6. Build and return `GraphEnricher` with `default_mode=GraphMode(effective_mode)`

---

## 3. Usage Examples

**Set `PARALLEL_HYBRID` for the `legal` collection:**
```
PUT /collections/legal/settings
{"key": "graph_enricher_default_mode", "value": "PARALLEL_HYBRID"}
```

**Set `QUERY_ENRICHMENT` for the `general` collection:**
```
PUT /collections/general/settings
{"key": "graph_enricher_default_mode", "value": "QUERY_ENRICHMENT"}
```

**Disable graph enrichment for the `archive` collection:**
```
PUT /collections/archive/settings
{"key": "graph_enricher_enabled", "value": false}
```

**Change the system-wide default at runtime:**
```
PUT /settings/overrides
{"key": "graph_enricher_default_mode", "value": "CHUNK_ENRICHMENT"}
```

---

## Checklist

- [ ] `graph_enricher_enabled`, `graph_enricher_default_mode`, `graph_enricher_gliner_threshold` added to `_EFFECTIVE_KEYS`
- [ ] `get_graph_enricher` accepts `request: Request` parameter
- [ ] Collection-level override is fetched and applied before building the enricher
- [ ] Collection settings fetch failure falls back to global defaults gracefully
- [ ] `graph_enricher_enabled = false` at collection level returns `None` from `get_graph_enricher`
- [ ] `GET /collections/{name}/settings` includes the three new graph fields in its response
- [ ] `PUT /collections/{name}/settings` can write the three new graph fields
