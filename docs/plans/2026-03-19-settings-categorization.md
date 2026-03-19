# OpiKo Settings Kategorization

> **Tarih:** 2026-03-19
> **Durum:** Analiz tamamlandı — henüz kod değişikliği yok
> **Toplam:** 89 setting (`src/opiko/shared/config.py`)

## Özet

OpiKo'nun tüm konfigürasyonu `OpiKoSettings` (Pydantic v2, `OPIKO_` prefix) sınıfında yaşıyor. Startup'ta bir kez yükleniyor ve `app.state.settings` üzerinden tüm uygulamaya dağıtılıyor. Bu döküman her setting'in runtime-configurable yapılabilirliğini 5 kategoride analiz eder.

| Kategori | Adet | Açıklama |
|----------|------|----------|
| 1. Env-Only | 36 | Startup'ta objelere pişirilir, değiştirilemez |
| 2. Zaten DB'de | 6 | CredentialResolver ile yönetiliyor |
| 3. DB-Configurable — Güvenli | 20 | Yan etkisi yok, anında etkili |
| 4. DB-Configurable — Dikkatli | 19 | Yeni işlemleri etkiler, mevcut veri değişmez |
| 5. DB-Configurable — Korumalı | 8 | Veri tutarlılığı riski, onay mekanizması gerekli |
| **Toplam** | **89** | |

---

## 1. Env-Only (36 setting)

**Neden değiştirilemez:** Bu ayarlar startup'ta SQLAlchemy engine'leri, Motor client'ları, Qdrant bağlantıları ve log handler'ları oluştururken kullanılır. Değiştirilmeleri bu objelerin yeniden oluşturulmasını (= uygulama restart) gerektirir. Bazıları (encryption key) güvenlik nedeniyle de env-only kalmalıdır.

### PostgreSQL Bağlantı/Pool (9)

| Setting | Default | Teknik Gerekçe |
|---------|---------|----------------|
| `pg_host` | `localhost` | `create_async_engine()` çağrısında DSN'e pişirilir |
| `pg_port` | `5432` | DSN'in parçası, engine oluşturulduktan sonra değiştirilemez |
| `pg_user` | `opiko` | DSN'in parçası |
| `pg_password` | `opiko` | DSN'in parçası |
| `pg_database` | `opiko` | DSN'in parçası |
| `pg_pool_size` | `10` | SQLAlchemy engine pool'u startup'ta sabit boyutla oluşturulur |
| `pg_max_overflow` | `10` | Engine pool parametresi, runtime'da değiştirilemez |
| `pg_pool_timeout` | `30` | Engine pool parametresi |
| `pg_connect_timeout` | `10` | Engine connect_args'a pişirilir |

**Runtime davranışı:** `pg_session.py` → `create_async_engine()` bir kez çağrılır. Pool parametreleri engine'e bağlıdır. Değiştirmek için engine'in dispose + recreate edilmesi gerekir ki bu tüm aktif session'ları bozar.

### MongoDB Bağlantı/Pool (8)

| Setting | Default | Teknik Gerekçe |
|---------|---------|----------------|
| `mongo_host` | `localhost` | `AsyncIOMotorClient()` constructor'ına DSN olarak geçer |
| `mongo_port` | `27017` | DSN'in parçası |
| `mongo_user` | `opiko` | DSN'in parçası |
| `mongo_password` | `opiko` | DSN'in parçası |
| `mongo_database` | `opiko` | `get_mongo_database()` ile seçilir |
| `mongo_auth_source` | `admin` | DSN query param'ı |
| `mongo_max_pool_size` | `50` | Motor client pool parametresi |
| `mongo_min_pool_size` | `10` | Motor client pool parametresi |

**Runtime davranışı:** `mongo_client.py` → `create_mongo_client()` bir kez çağrılır. Motor client internal connection pool'u yönetir. Değiştirmek client'ın yeniden oluşturulmasını gerektirir.

### Qdrant Bağlantı (3)

| Setting | Default | Teknik Gerekçe |
|---------|---------|----------------|
| `qdrant_host` | `localhost` | `QdrantClient()` constructor'ına geçer |
| `qdrant_port` | `6333` | REST API port |
| `qdrant_grpc_port` | `6334` | gRPC port |

**Runtime davranışı:** `ConnectionManager.connect()` Qdrant client'ı bir kez oluşturur.

### Güvenlik (1)

| Setting | Default | Teknik Gerekçe |
|---------|---------|----------------|
| `credential_encryption_key` | `None` | Fernet key; tüm encrypted credentials bununla şifrelenmiş. Değişirse mevcut credentials çözülemez hale gelir |

**Runtime davranışı:** `PgCredentialRepo` bu key'i Fernet instance'ı oluşturmak için kullanır. Değiştirmek tüm mevcut credential'ları kullanılamaz yapar.

### Logging (2)

| Setting | Default | Teknik Gerekçe |
|---------|---------|----------------|
| `log_level` | `INFO` | Loguru handler'ı startup'ta konfigüre edilir |
| `log_format` | `json` | Handler format (json/text) startup'ta belirlenir |

**Runtime davranışı:** `shared/logging.py` startup'ta `loguru.configure()` çağırır. Teknik olarak runtime'da yeniden configure edilebilir ama log tutarlılığı için env-only kalması tercih edilir.

### Telemetry (3)

| Setting | Default | Teknik Gerekçe |
|---------|---------|----------------|
| `otel_enabled` | `false` | TracerProvider startup'ta oluşturulur veya oluşturulmaz |
| `otel_endpoint` | `http://localhost:4317` | OTLP exporter endpoint'i |
| `otel_service_name` | `opiko` | Resource attribute'u |

**Runtime davranışı:** `shared/telemetry.py` TracerProvider'ı bir kez oluşturur. OpenTelemetry SDK'da provider runtime'da değiştirilebilir ama pratik değildir.

### Upload (1)

| Setting | Default | Teknik Gerekçe |
|---------|---------|----------------|
| `upload_dir` | `None` | Dosya sistemi dizini; startup'ta oluşturulabilir |

**Runtime davranışı:** Upload handler bu dizini kullanır. Teknik olarak değiştirilebilir ama dosya sistemi path'i env-based olmalıdır (güvenlik).

### File Watcher (3)

| Setting | Default | Teknik Gerekçe |
|---------|---------|----------------|
| `watch_debounce_seconds` | `1.0` | Watcher loop parametresi, başlatılırken set edilir |
| `watch_poll_delay_ms` | `300` | Poll interval |
| `watch_shutdown_timeout` | `30` | Graceful shutdown timeout |

**Runtime davranışı:** Watcher asyncio task'ı bu değerlerle başlar. Değiştirmek task restart gerektirir.

### Batch/Concurrency (6)

| Setting | Default | Teknik Gerekçe |
|---------|---------|----------------|
| `pipeline_concurrency` | `4` | Semaphore boyutu, pipeline oluşturulurken set edilir |
| `pipeline_batch_size` | `50` | Pipeline batch boyutu |
| `write_batch_threshold` | `100` | StoreCoordinator micro-batching tetikleyicisi |
| `write_batch_size` | `50` | Micro-batch boyutu |
| `embedding_batch_size` | `100` | Embedder'a tek seferde gönderilen chunk sayısı |
| `enrichment_batch_size` | `20` | Enrichment job batch boyutu |

**Runtime davranışı:** Bu değerler pipeline/job instance'ları oluşturulurken pişirilir. Her yeni pipeline run zaten fresh instance oluşturur, ama batch boyutu değişiklikleri test edilmeden uygulanmamalıdır (memory/rate-limit etkileri).

---

## 2. Zaten DB'de (6 setting)

**Mevcut mekanizma:** `CredentialResolver` (DB-first → env fallback → error) ile yönetilir. `credentials` tablosunda `(provider, name)` unique constraint ile saklanır. Fernet ile encrypted. 300s TTL cache.

| Setting | Provider | Teknik Gerekçe |
|---------|----------|----------------|
| `openai_api_key` | `openai` | Resolver: DB'de varsa kullanır, yoksa env'den okur |
| `cohere_api_key` | `cohere` | Aynı pattern |
| `anthropic_api_key` | `anthropic` | Aynı pattern |
| `azure_openai_api_key` | `azure` | Aynı pattern |
| `azure_openai_api_base` | `azure` | `base_url` olarak credentials tablosuna taşınıyor (9df2b4c) |
| `ollama_api_base` | `ollama` | Aynı `base_url` pattern'ı |

**Resolution chain:**

```
1. CredentialResolver.resolve(provider, name)
   → PgCredentialRepo.get_active(provider, name)
   → Fernet decrypt
   → TTL cache (300s)
2. Fallback: settings.{provider}_api_key (env var)
3. Error: CredentialError
```

**Avantajlar:**
- API key'ler UI üzerinden yönetilebilir (POST /credentials)
- Encrypt at rest
- Rotation bez restart
- Audit trail (last_accessed_at)

---

## 3. DB-Configurable — Güvenli (20 setting)

**Neden güvenli:** Bu ayarlar per-request okunur, yan etkisi yoktur. Değişiklik anında etkilidir ve geri alınabilir. Mevcut veriye dokunmaz.

### Retrieve Tuning (3)

| Setting | Default | Teknik Gerekçe |
|---------|---------|----------------|
| `retrieve_top_k` | `5` | `SearchEngine.search()` her çağrıda `settings.retrieve_top_k` okur |
| `retrieve_score_threshold` | `0.3` | Aynı şekilde per-request okunur |
| `retrieve_collection` | `None` | Default collection filtresi |

**Runtime davranışı:** `engine.py` → `SearchEngine` settings'i constructor'da alır ama bu değerleri her `search()` çağrısında okur. Request-level override da mümkün (API query params).

### Collection (1)

| Setting | Default | Teknik Gerekçe |
|---------|---------|----------------|
| `default_collection` | `default` | Yeni ingest işlemlerinde kullanılır, mevcut dökümanları etkilemez |

### Evaluate Thresholds (7)

| Setting | Default | Teknik Gerekçe |
|---------|---------|----------------|
| `evaluate_faithfulness_threshold` | `0.7` | `FeedbackAnalyzer` per-evaluation okur |
| `evaluate_answer_relevancy_threshold` | `0.7` | Aynı pattern |
| `evaluate_context_precision_threshold` | `0.7` | Aynı pattern |
| `evaluate_context_recall_threshold` | `0.7` | Aynı pattern |
| `evaluate_hallucination_threshold` | `0.3` | Inverted metric (düşük = daha iyi) |
| `evaluate_citation_accuracy_threshold` | `0.7` | Custom metric threshold |
| `evaluate_overall_threshold` | `0.7` | Weighted composite threshold |

**Runtime davranışı:** `evaluate/feedback.py` → `FeedbackAnalyzer` bu threshold'ları her evaluation'da karşılaştırır. Değişiklik sadece yeni evaluation'ları etkiler.

### Evaluate Config (2)

| Setting | Default | Teknik Gerekçe |
|---------|---------|----------------|
| `evaluate_metric_weights` | `None` | Weighted score hesaplamasında kullanılır, per-eval okunur |
| `evaluate_auto_retry` | `false` | Threshold breach'de otomatik retry flag'i |

### Refine Tuning (4)

| Setting | Default | Teknik Gerekçe |
|---------|---------|----------------|
| `refine_dedup_semantic_threshold` | `0.95` | SemanticDedup cosine threshold'u, her refine'da okunur |
| `refine_min_chunk_length` | `20` | MinLengthFilter parametresi |
| `refine_top_n` | `3` | Rerank sonrası top N sonuç |
| `refine_rerank_threshold` | `None` | Minimum rerank skoru |

**Runtime davranışı:** Refine pipeline her çağrıda factory'den yeni filter/reranker instance'ları oluşturur. Bu değerler o anda settings'ten okunur.

### API (3)

| Setting | Default | Teknik Gerekçe |
|---------|---------|----------------|
| `max_upload_size_mb` | `50` | Upload endpoint'inde per-request kontrol |
| `api_request_timeout` | `30.0` | Request timeout, middleware'de per-request uygulanır |
| `health_check_timeout` | `10.0` | Health check endpoint timeout'u |

---

## 4. DB-Configurable — Dikkatli (19 setting)

**Neden dikkatli:** Bu ayarlar yeni işlemlerin davranışını değiştirir (farklı model, farklı provider). Mevcut veri ve devam eden işlemler etkilenmez, ama önceki sonuçlarla tutarsızlık oluşabilir. Değişiklik loglanmalı ve rollback mümkün olmalıdır.

### Evaluate (4)

| Setting | Default | Teknik Gerekçe |
|---------|---------|----------------|
| `evaluate_judge_model` | `gpt-4o` | `JudgeLLM` her evaluation'da yeni LLM client oluşturur |
| `evaluate_auto` | `false` | Auto-evaluation polling toggle |
| `evaluate_auto_poll_interval` | `60` | Poll interval (saniye) |
| `evaluate_auto_sample_rate` | `1.0` | Sample rate |

**Dikkat noktası:** `evaluate_judge_model` değiştiğinde evaluation sonuçlarının karşılaştırılabilirliği azalır. `eval_logs.judge_model` sütunu bu değişikliği takip eder.

### Enrichment Provider/Model (4)

| Setting | Default | Teknik Gerekçe |
|---------|---------|----------------|
| `enrichment_summary_provider` | `openai` | `EnrichmentScheduler` factory'de kullanılır |
| `enrichment_summary_model` | `gpt-4o-mini` | Aynı factory |
| `enrichment_entities_provider` | `keybert` | Entity extraction provider |
| `enrichment_keywords_provider` | `keybert` | Keyword extraction provider |

**Dikkat noktası:** Provider değişikliği yeni enrichment'ların formatını/kalitesini etkiler. Mevcut enrichment'lar MongoDB'de değişmez. `--force` ile re-enrich yapılabilir.

### Refine Provider/Model (4)

| Setting | Default | Teknik Gerekçe |
|---------|---------|----------------|
| `refine_rerank_provider` | `cohere` | `RerankerFactory` her refine'da yeni instance oluşturur |
| `refine_rerank_model` | `None` | Provider-specific model |
| `refine_compress_provider` | `openai` | Context compression provider |
| `refine_compress_model` | `None` | Compression model |

**Dikkat noktası:** Reranker değişikliği sıralama kalitesini etkiler. `refine_logs.rerank_provider` sütunu bu değişikliği takip eder.

### Feature Toggles (3)

| Setting | Default | Teknik Gerekçe |
|---------|---------|----------------|
| `refine_filter_enabled` | `true` | Dedup + quality filter toggle |
| `refine_rerank_enabled` | `true` | Reranking toggle |
| `refine_compress_enabled` | `false` | Context compression toggle |

**Dikkat noktası:** Toggle'lar anında etkili. Kapatmak search kalitesini düşürebilir. `refine_logs.steps_applied` hangi step'lerin aktif olduğunu kaydeder.

### Credential Name Overrides (4)

| Setting | Default | Teknik Gerekçe |
|---------|---------|----------------|
| `embedding_credential_name` | `None` | Hangi named credential'ın embedding için kullanılacağı |
| `enrichment_credential_name` | `None` | Enrichment için credential seçimi |
| `llm_credential_name` | `None` | LLM işlemleri için credential seçimi |
| `rerank_credential_name` | `None` | Reranking için credential seçimi |

**Dikkat noktası:** Credential name değişikliği farklı bir API key/account'a yönlendirir. Factory fonksiyonları `resolver.resolve(provider, name)` çağrısında bu name'i kullanır. Yanlış bir name verilirse `CredentialError` fırlatılır (fail-fast).

---

## 5. DB-Configurable — Korumalı (8 setting)

**Neden korumalı:** Bu ayarlar veri tutarlılığını doğrudan etkiler. Değiştirmek mevcut verilerin yeni verilerle uyumsuz olmasına neden olabilir. Değişiklik öncesi onay mekanizması ve etki analizi gereklidir.

### Embedding (3)

| Setting | Default | Teknik Gerekçe |
|---------|---------|----------------|
| `embedding_provider` | `openai` | Qdrant collection adını belirler (`opiko_{model_name}`) |
| `embedding_model` | `text-embedding-3-small` | Aynı — collection adı model'e bağlı |
| `embedding_dimensions` | `1536` | Qdrant collection vektör boyutu |

**Veri tutarlılığı riski:**
- `embedding_model` değişirse: Yeni collection oluşturulur (`opiko_new_model`). Eski collection'daki vektörler yeni query embedding'lerle uyumsuz olur.
- `embedding_dimensions` değişirse: Qdrant collection recreate gerekir.
- **Gerekli aksiyon:** Tüm mevcut dökümanların re-embed edilmesi (`POST /ingest/embed` — tüm chunk'ların `embedding_status`'ünü `pending`'e çekmeli).

### Query Embedding (2)

| Setting | Default | Teknik Gerekçe |
|---------|---------|----------------|
| `retrieve_embedding_provider` | `None` (= ingest ile aynı) | Query embedding provider override |
| `retrieve_embedding_model` | `None` (= ingest ile aynı) | Query embedding model override |

**Veri tutarlılığı riski:**
- `None` olduğunda ingest embedding ayarlarını kullanır — güvenli.
- Farklı bir model set edilirse: Query vektörü ile stored vektörler farklı uzayda olur → search sonuçları anlamsızlaşır.
- **Gerekli aksiyon:** Bu değerler değiştirilecekse ingest embedding ile uyumlu olmalı (aynı model ailesi, aynı dimensions).

### Chunking (3)

| Setting | Default | Teknik Gerekçe |
|---------|---------|----------------|
| `chunking_strategy` | `recursive` | `ChunkingFactory` strategy'ye göre chunker oluşturur |
| `chunk_size` | `512` | Token başına chunk boyutu |
| `chunk_overlap` | `50` | Chunk'lar arası overlap |

**Veri tutarlılığı riski:**
- Mevcut dökümanlar eski chunk boyutuyla kesilmiş. Yeni dökümanlar farklı boyutla kesilir.
- Aynı döküman güncellenirse: eski chunk'lar silinip yeni boyutla yeniden oluşturulur — tutarlı ama diğer dökümanlarla farklı.
- **Gerekli aksiyon:** Chunk boyutu değişikliği tüm dökümanların re-ingest edilmesini gerektirir (`POST /ingest/reset` + `POST /ingest/run` — özellikle `embedding_dimensions` ile birlikte değiştiğinde).

---

## Gelecek: DB Override Resolution Chain

Implement edilecekse önerilen pattern (mevcut `CredentialResolver` ile aynı mimari):

### Yeni Tablo: `settings_overrides`

```sql
CREATE TABLE settings_overrides (
    key         VARCHAR(100)  PRIMARY KEY,
    value       JSONB         NOT NULL,
    category    VARCHAR(20)   NOT NULL CHECK (category IN ('safe', 'careful', 'protected')),
    updated_at  TIMESTAMP WITH TIME ZONE DEFAULT now(),
    updated_by  VARCHAR(100)
);
```

### Resolution Chain

```
1. settings_overrides tablosu (DB)
   → SELECT value FROM settings_overrides WHERE key = ?
   → JSONB → Python type conversion
   → TTL cache (30-60s, CredentialResolver pattern'ı ile aynı)
2. Environment variable (OPIKO_ prefix)
3. Code default (OpiKoSettings field default)
```

### Koruma Katmanları

| Kategori | DB Yazma Davranışı |
|----------|--------------------|
| `safe` | Direkt yazılır, anında etkili |
| `careful` | Yazılır + log kaydı + "yeni işlemler etkilenecek" uyarısı |
| `protected` | Onay gerekli + etki analizi gösterilir + log kaydı |

### Protected Setting Değişiklik Akışı

```
1. API: PATCH /settings/{key} { value: "new-model", confirm: false }
   → Response: { warning: "Bu değişiklik tüm vektörlerin re-embed edilmesini gerektirir", affected_documents: 1234 }

2. API: PATCH /settings/{key} { value: "new-model", confirm: true }
   → DB'ye yazılır
   → Log kaydı oluşturulur
   → Opsiyonel: otomatik re-embed job tetiklenir
```

### `SettingsResolver` Sınıfı (Pseudo-code)

```python
class SettingsResolver:
    """DB-first settings resolution with TTL cache."""

    def __init__(self, session_factory, settings: OpiKoSettings, ttl: int = 60):
        self._session_factory = session_factory
        self._settings = settings  # env fallback
        self._cache: dict[str, tuple[Any, float]] = {}
        self._ttl = ttl

    async def get(self, key: str) -> Any:
        # 1. Check TTL cache
        if key in self._cache:
            value, expires = self._cache[key]
            if time.time() < expires:
                return value

        # 2. Check DB
        async with self._session_factory() as session:
            row = await session.get(SettingsOverride, key)
            if row:
                value = row.value  # JSONB → Python
                self._cache[key] = (value, time.time() + self._ttl)
                return value

        # 3. Fallback to env/default
        return getattr(self._settings, key)
```

---

## Referanslar

- `src/opiko/shared/config.py` — Tüm 89 setting tanımı
- `src/opiko/shared/credentials.py` — CredentialResolver pattern'ı (DB-first, TTL cache, env fallback)
- `src/opiko/api/deps.py` — FastAPI dependency injection (SettingsDep)
- `src/opiko/api/app.py` — Lifespan-managed settings singleton
- `src/opiko/ingest/embeddings/factory.py` — Factory + credential resolution örneği
- `src/opiko/refine/rerankers/factory.py` — Factory + settings + resolver üçlü pattern'ı
- `src/opiko/evaluate/feedback.py` — Per-evaluation threshold okuma örneği
