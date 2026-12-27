# Hybrid Vector Search Engine — Bilingual Semantic Product Search Engine (EN / AR)

A standalone **Django REST Framework + SentenceTransformers** search service that pairs **384-dimensional multilingual dense retrieval** (`intfloat/multilingual-e5-small`) with **PostgreSQL relational filtering**, alongside a side-by-side SQL `icontains` lexical search endpoint for benchmarking recall differences across **English and Arabic** e-commerce catalogs.

> **Interactive Simulator & Architecture Diagrams**
> - Live animated preview (zero-download SVG): [`showcase/architecture-simulation.svg`](showcase/architecture-simulation.svg)
> - Drop-in portfolio simulator (React + TSX): [`showcase/ArchitectureSimulator.tsx`](showcase/ArchitectureSimulator.tsx)
> - Editable Excalidraw v2 architecture suite: [`docs/flows/`](docs/flows/README.md)
> - LLM/engineer context pack: [`docs/PROJECT_CONTEXT.md`](docs/PROJECT_CONTEXT.md)
> - Portfolio metadata: [`portfolio-meta.json`](portfolio-meta.json)

![Hybrid Vector Search Engine Live Architecture Simulation](showcase/architecture-simulation.svg)

---

## 1. The Business Problem & Architecture Decisions

Standard relational keyword search (`ILIKE` / `icontains`) breaks down on bilingual e-commerce catalogs:

- **Cross-lingual gap:** A shopper querying `"smart phone"` or `"laptop"` misses Arabic catalog entries (`"هاتف ذكي"`, `"حاسوب محمول"`), and vice versa.
- **Vocabulary mismatch:** Minor phrasing or spacing differences (`"smart phone"` vs. `"Smartphone"`) return zero SQL matches.
- **Structured constraint conflict:** Pure vector stores struggle to express exact numeric constraints (`min_price`, `max_price`) without duplicating mutable catalog pricing into the embedding index.

### Key Architectural Decisions & Trade-offs

| Decision | What This Repo Implements | Trade-off Accepted |
|---|---|---|
| **Multilingual bi-encoder (`intfloat/multilingual-e5-small`)** | Maps both English and Arabic strings into one shared 384-dim vector space (`django/product/servicess/engine.py`). | Higher cold-start latency and CPU inference cost compared to SQL `icontains`; eliminates the need for separate EN/AR indexes or translation middleware. |
| **Hybrid vector retrieve + SQL post-filter (`2k` over-fetch)** | `Engine.search_product(query, k)` returns the top `min(k * 2, N)` IDs by cosine similarity; `HelpMeToSearch` hydrates and filters `min_price`/`max_price` in PostgreSQL, then re-sorts by similarity rank. | Over-fetching `2k` mitigates attrition from price filters with zero index rebuilds when prices change, though extreme price bounds can still yield fewer than `k` results. |
| **In-memory NumPy matrix + flat file store (`product_vectors.txt`)** | 10,553 precomputed 384-dim embeddings (37 MB) are loaded into RAM once at startup (`Engine.vectors_np`) for exact brute-force cosine similarity. | Fast and dependency-light at ~10k vectors, but O(N) scan latency and RAM duplication per web worker. `faiss-cpu` is already installed in `requirements.txt` as the upgrade path. |
| **In-process signal sync vs. Celery `.delay()`** | Redis 7 + Celery `5.5.2` are wired (`core/celery.py`, `product/tasks.py`), and `product/signals.py` fires on `transaction.on_commit`. However, `.delay()` is **intentionally commented out**. | Because `Engine.vectors_np` lives inside the `web` process RAM, an external Celery worker writing only to `product_vectors.txt` would leave `web`'s in-memory matrix stale. Running in-process keeps single-worker RAM consistent until the vector store is externalized to FAISS/pgvector. |
| **Side-by-side lexical endpoint** | `/api/normal-search` runs Django ORM `Q(title__icontains=...) \| Q(category__icontains=...) \| Q(brand__icontains=...)` with identical price filters. | Makes precision/recall comparisons between dense retrieval and SQL keyword search directly reproducible against the same PostgreSQL dataset. |

---

## 2. System Architecture & Data Flow

### Container & Module Topology

```mermaid
flowchart LR
    Client["Client / Storefront\n(EN & AR queries, CRUD)"]

    subgraph Web["web container (python:3.11-slim :8000)"]
        DRF["DRF Views\n(product/views.py)"]
        Sig["Django Signals\n(transaction.on_commit)"]
        Tasks["Task Functions\n(product/tasks.py)"]
        Eng["Engine\n(RLock + E5-small + NumPy)"]
        Warmup["Daemon Warmup Thread\n(ProductConfig.ready)"]
    end

    subgraph Storage["Persistence & Artifacts"]
        PG[("PostgreSQL 15 (:5432)\nProduct table")]
        Vec[("product_vectors.txt\n10,553 x 384-dim")]
        CSV[("products_20k_mixed.csv\n30,000 rows")]
        HF[("hf_cache volume\nmultilingual-e5-small")]
    end

    subgraph Async["Wired Async Stack (Standby)"]
        Redis[("Redis 7 (:6379)\nCelery Broker")]
        Celery["celery container\n(worker -A core)"]
    end

    Client -->|"HTTP /api/*"| DRF
    DRF -->|"search_product(query, k)"| Eng
    DRF -->|"filter / CRUD / bulk_create"| PG
    DRF -.->|"GET /api/load-db"| CSV
    Warmup -.->|"startup Engine.train()"| Eng
    Eng -->|"read / atomic write"| Vec
    Eng -->|"load weights"| HF
    PG -->|"post_save / post_delete"| Sig
    Sig -->|"sync call (current)"| Tasks
    Tasks -->|"add_new_product / remove_product"| Eng
    Sig -.->|"commented .delay() path"| Redis
    Redis -.-> Celery
    Celery -.->|"shares volume"| Vec
```

### Happy Path — Bilingual Semantic Search (`GET /api/help-me-to-serach`)

```mermaid
sequenceDiagram
    autonumber
    participant C as Client
    participant V as HelpMeToSearch (views.py)
    participant E as Engine (engine.py)
    participant M as NumPy Matrix (RAM)
    participant DB as PostgreSQL (Product)

    C->>V: GET /api/help-me-to-serach?keyword=هاتف ذكي&k=5&max_price=900
    V->>V: Validate k >= 1, min_price, max_price (400 on invalid)
    V->>E: search_product("هاتف ذكي", k=5)
    E->>E: Acquire RLock -> snapshot (model, matrix, products)
    E->>E: model.encode(["هاتف ذكي"]) -> 384-dim float32 vector
    E->>M: cosine_similarity(query_vec, matrix)[0]
    M-->>E: Top min(2*k, N) = 10 ranked product IDs
    E-->>V: id_list [id_1, ..., id_10]
    V->>DB: SELECT * FROM product_product WHERE id IN (id_list) AND price <= 900
    DB-->>V: Matching Product rows (arbitrary SQL order)
    V->>V: Re-sort by rank_map[p.id] & slice [:k]
    V-->>C: 200 OK {"data": [...ranked ProductSerializer items]}
```

### Cold-Start Warmup, Invalid Query & Product Mutation Sync

```mermaid
sequenceDiagram
    autonumber
    participant Boot as Django Boot (apps.py)
    participant T as Engine Warmup Thread
    participant C as Client
    participant V as DRF Views
    participant DB as PostgreSQL
    participant S as Signals (on_commit)
    participant E as Engine + product_vectors.txt

    Boot->>T: Spawn daemon thread -> setup_engine()
    Note over T,E: Loads intfloat/multilingual-e5-small + 10,553 vectors
    C->>V: GET /api/help-me-to-serach?keyword=laptop&k=5 (during warmup)
    V->>E: search_product("laptop", 5)
    E-->>V: [] (Engine.model is still None)
    V-->>C: 200 OK {"data": []} (degraded empty response, no 500)

    T->>E: Acquire RLock -> swap in (model, products, matrix)
    Note over E: Engine.is_ready() == True

    C->>V: POST /api/products/ {title, category, brand, price}
    V->>DB: INSERT Product row
    DB-->>S: Transaction committed -> post_save signal
    S->>E: add_product(id) -> encode title -> append disk + vstack RAM
    Note over S,E: Failure in vector write is logged without rolling back DB commit
    V-->>C: 201 Created {"data": {...}}
```

---

## 3. Concurrency, Reliability & Scale

- **Non-blocking startup:** `ProductConfig.ready()` (`django/product/apps.py`) spawns a `daemon=True` thread for `setup_engine()` so the HTTP server binds immediately while HuggingFace model loading proceeds in the background. Non-serving management commands (`migrate`, `makemigrations`, `check`, `test`, `shell`, `collectstatic`) and Django's autoreloader parent process skip warmup automatically.
- **Thread-safe in-memory snapshots:** `Engine._lock` (`threading.RLock`) guards swaps and mutations of `Engine.model`, `Engine.products_vector`, and `Engine.vectors_np`. During search, `search_product()` snapshots references under the lock before computing `cosine_similarity`, preventing index mismatches during concurrent inserts or deletes.
- **Atomic file rewrites:** `Engine.train_all()` and `Engine.remove_product()` write to a `.tmp` sibling file and atomically replace `product_vectors.txt`, preventing partial reads on crash.
- **Transactional vector sync:** `product/signals.py` wraps `add_product` and `remove_product` inside `transaction.on_commit(...)` so embeddings are never generated for rolled-back database writes.
- **Idempotent bulk seeding:** `GET /api/load-db` checks `Product.objects.exists()` and inserts rows via `Product.objects.bulk_create(batch, batch_size=1000)`, avoiding 30,000 synchronous embedding calls.
- **Input validation without crashes:** Query helpers in `product/views.py` return `400 Bad Request` on invalid `k`, `min_price`, or `max_price` values and guard against empty `keyword` or `k=0` (avoiding Python's `argsort()[-0:]` slice bug).

### Honest Scale Limits & Current Data Snapshot

| Artifact | Verified State in Repository | Implication |
|---|---|---|
| `django/products_20k_mixed.csv` | **30,000** rows (10,000 EN `1..10000`, 10,000 mixed AR/EN-brand `10001..20000`, 10,000 pure-AR duplicate-ID `10001..20000`) | Built across two runs of `DatabaseBuilder/database_builder_en.py`. |
| `django/product_vectors.txt` | **10,553** vectors x **384 dims** (10,000 EN + 553 AR, IDs `1915..12467`, ~37 MB) | Captured from a prior Postgres load (ID offset `+1914`). On a fresh DB seed, call `Engine.train_all(...)` so vector IDs match new Postgres PKs. |
| Single-worker RAM state | Vectors live in `web` process memory | Scaling beyond 1 Gunicorn worker requires moving embeddings out of RAM into FAISS (shared index) or `pgvector`, then uncommenting `.delay()` in `signals.py`. |
| Cold-start response | Returns `{"data": []}` while `Engine.model is None` | Add a `/api/health/` readiness probe before placing behind a load balancer. |

---

## 4. API Contract & Quick Start

### Endpoints (`django/core/urls.py` + `django/product/urls.py`)

| Method | Path | Handler | Purpose |
|---|---|---|---|
| `GET` | `/api/help-me-to-serach` | `HelpMeToSearch` | Semantic search (`keyword`, `k=5`, `min_price`, `max_price`). *Note: original route spelling preserved for backwards compatibility.* |
| `GET` | `/api/normal-search` | `NormalSearch` | SQL `icontains` search across `title`, `category`, `brand` (`keyword`, `k=5`, `min_price`, `max_price`). |
| `GET` | `/api/products/` | `ProductListCreateAPIView.get` | List all products (unpaginated — see refactor backlog). |
| `POST` | `/api/products/` | `ProductListCreateAPIView.post` | Create a product and sync its embedding on commit. |
| `GET` | `/api/products/<id>/` | `ProductDetailAPIView.get` | Fetch a single product by primary key. |
| `PUT` | `/api/products/<id>/` | `ProductDetailAPIView.put` | Partial update of a product and re-embed on commit. |
| `DELETE` | `/api/products/<id>/` | `ProductDetailAPIView.delete` | Delete a product and remove its vector on commit. |
| `GET` | `/api/load-db` | `LoadDB.get` | Seed PostgreSQL once from `products_20k_mixed.csv` via `bulk_create`. |
| `GET` | `/admin/` | Django Admin (`jazzmin`) | Admin dashboard with search & category/brand filters. |

### Quick Start (One-Command Docker Compose)

```bash
# 1. Optional: copy environment defaults (Compose also runs with safe local fallbacks)
cp .env.example .env

# 2. Start PostgreSQL 15, Redis 7, Django API (:8000), and Celery worker
docker compose up --build

# 3. Seed PostgreSQL from django/products_20k_mixed.csv
curl http://localhost:8000/api/load-db

# 4. (Recommended on a fresh DB) Rebuild product_vectors.txt so vector IDs match DB PKs
docker compose exec web python manage.py shell -c \
  "from product.servicess.engine import Engine; Engine.train(); Engine.train_all('products_20k_mixed.csv')"
```

### Sample Requests & Payloads

```bash
# Semantic search (Arabic query across bilingual catalog)
curl "http://localhost:8000/api/help-me-to-serach?keyword=%D9%87%D8%A7%D8%AA%D9%81%20%D8%B0%D9%83%D9%8A&k=3&max_price=900"

# Lexical baseline search (English)
curl "http://localhost:8000/api/normal-search?keyword=Dell&k=3&min_price=100&max_price=700"

# Create a product (triggers post_save -> transaction.on_commit -> add_product)
curl -X POST http://localhost:8000/api/products/ \
  -H "Content-Type: application/json" \
  -d '{"title":"Samsung Smartphone 512","category":"Electronics","brand":"Samsung","price":699.99}'
```

Sample response shape (`ProductSerializer`, `fields = '__all__'`):

```json
{
  "data": [
    {
      "id": 11916,
      "title": "كاميرا من Dell 617",
      "category": "بقالة",
      "brand": "Dell",
      "price": 639.23,
      "created_at": "2025-05-19T19:35:12.410231Z"
    }
  ]
}
```

### Environment Variables

See [`.env.example`](.env.example) for the complete list: `DJANGO_SECRET_KEY`, `DJANGO_DEBUG`, `DJANGO_ALLOWED_HOSTS`, `DJANGO_DB_HOST`, `DJANGO_DB_PORT`, `DJANGO_DB_NAME`, `DJANGO_DB_USER`, `DJANGO_DB_PASSWORD`, `CELERY_BROKER`, `CELERY_RESULT_BACKEND`, `EMBEDDING_MODEL_NAME`, `VECTORS_FILE_PATH`, `PRODUCTS_CSV_PATH`, `ENABLE_ENGINE_WARMUP`, `LOG_LEVEL`.

---

## 5. Recommended Breaking Refactors (Intentionally Not Applied Silently)

| Area | Current State | Recommended Next Step |
|---|---|---|
| **URL typo** | `/api/help-me-to-serach` | Add `/api/semantic-search/` alias and deprecate typo in v2. |
| **Package typo** | `django/product/servicess/` | Rename to `services/` and update imports. |
| **Vector store backend** | Flat `product_vectors.txt` + brute-force NumPy scan | Migrate to **FAISS** (`faiss-cpu` already installed) or **pgvector**, then enable Celery `.delay()` tasks and multi-worker Gunicorn. |
| **E5 prompt prefixes** | Raw text passed to `intfloat/multilingual-e5-small` | Re-embed corpus using E5's required `passage: ` and `query: ` prefixes and encode `title + category + brand` consistently on inserts. |
| **Model schema** | `Product.created_at` uses `auto_now=True`; `brand` `verbose_name` duplicates `'الصنف'` | Add migration `0002` switching `created_at` to `auto_now_add=True`, adding `updated_at`, and fixing `brand` label. |
| **Seed & API hardening** | `GET /api/load-db` mutates state; `GET /api/products/` is unpaginated; no auth/throttling | Replace `LoadDB` view with a management command (`python manage.py seed_products`), enable DRF pagination, add JWT/API-key auth + rate limiting, and add `/api/health/`. |
| **Large artifact storage** | `product_vectors.txt` (37 MB) committed directly in Git | Track large vector dumps with Git LFS or build in CI/object storage; rotate previously committed dev DB password if reused outside local Docker. |
| **Automated tests** | No Django test suite yet | Add `pytest`/DRF tests for query validation, rank-order preservation, signal commit hooks, and Engine search edge cases. |
