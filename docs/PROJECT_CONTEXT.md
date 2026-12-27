# Project Context Pack — Hybrid Vector Search Engine

**Last Verified:** 2026-12-27 (git `main` @ `f6fbb62` + `pgvector` schema & backfill readiness)  
**Repository:** `/home/belal/SearchEngine-NLP-Orch`

## 1. Executive Overview
`Hybrid Vector Search Engine` is a standalone bilingual (**English & Arabic**) semantic product search backend built with **Django 5.2.1**, **Django REST Framework 3.16.0**, **PostgreSQL 15**, **Redis 7**, **Celery 5.5.2**, and **SentenceTransformers (`intfloat/multilingual-e5-small`)**. It exposes both dense-vector semantic search (`/api/help-me-to-serach`) and SQL `icontains` lexical search (`/api/normal-search`) against the same `Product` catalog.

## 2. Tech Stack & Runtime Topology
| Service | Image / Runtime | Port | Role |
|---|---|---|---|
| `web` | `python:3.11-slim` (Django 5.2.1 + DRF 3.16.0 + `jazzmin`) | `8000` | REST API, admin UI, E5 weights warmup & `pgvector` search |
| `db` | `pgvector/pgvector:pg15` | `5432` | Primary store (`product_db`); `Product.embedding` + HNSW cosine index |
| `redis` | `redis:7-alpine` | `6379` | Celery broker & result backend |
| `celery` | `python:3.11-slim` (`celery -A core worker`) | — | Active async embedding worker (`ENABLE_ENGINE_WARMUP=0`) |

## 3. Repository & Module Map
```text
hybrid-vector-search-engine/
├── docker-compose.yaml                      # 4-service stack with healthchecks & hf_cache volume
├── .env.example                             # Documented runtime configuration (no committed secrets)
├── DatabaseBuilder/
│   └── database_builder_en.py               # Synthetic EN/AR CSV generator
├── django/
│   ├── Dockerfile                           # python:3.11-slim image, entrypoint + CMD
│   ├── entrypoint.sh                        # TCP wait for Postgres, optional migrate, exec "$@"
│   ├── requirements.txt                     # Django, DRF, Celery, redis, psycopg2-binary, pgvector, faiss-cpu, sentence-transformers
│   ├── manage.py
│   ├── products_20k_mixed.csv               # 30,000 rows (1.7 MB)
│   ├── product_vectors.txt                  # 10,553 x 384-dim embeddings (37 MB; 10,000 EN + 553 AR)
│   ├── core/
│   │   ├── settings.py                      # Env-driven config, DB, Celery, NLP paths, logging
│   │   ├── celery.py                        # Celery('core') app factory + autodiscover
│   │   ├── urls.py                          # /admin/ and /api/ mount
│   │   ├── asgi.py / wsgi.py
│   └── product/
│       ├── models.py                        # Product model (+ embedding VectorField(384), HNSW cosine index)
│       ├── serializers.py                   # ProductSerializer (exclude embedding)
│       ├── urls.py                          # 5 API endpoints
│       ├── views.py                         # CRUD, HelpMeToSearch (pgvector), NormalSearch, LoadDB
│       ├── signals.py                       # post_save/post_delete -> transaction.on_commit + add_product.delay
│       ├── tasks.py                         # @app.task: setup_engine, add_product (autoretry), remove_product
│       ├── apps.py                          # ProductConfig.ready() warmup guard (skips sync_vectors)
│       ├── admin.py                         # ProductAdmin (jazzmin, exclude embedding)
│       ├── management/commands/sync_vectors.py  # --rebuild [--missing-only] / --from-file
│       ├── migrations/0001_initial.py + 0002_product_embedding.py  # VectorExtension + HnswIndex
│       ├── tests.py                         # Backend unit tests (engine, signals, tasks, serializer, views)
│       └── servicess/engine.py              # Engine (E5 weights only, pgvector CosineDistance)
├── docs/
│   ├── PROJECT_CONTEXT.md                   # This file
│   ├── context/                             # Modular technical deep-dives
│   └── flows/                               # 4 Excalidraw v2 architecture & lifecycle diagrams
├── showcase/
│   └── ArchitectureSimulator.tsx            # Self-contained React + SVG portfolio simulator
└── portfolio-meta.json                      # Structured summary for belal-hassan.com
```

## 4. Core Deep-Dive Index
- [`01_architecture_and_engine.md`](context/01_architecture_and_engine.md) — `Engine` `pgvector` internals, weights-only loading, keyset backfill, startup warmup guard, and active async Celery `.delay()`.
- [`02_api_and_data_contracts.md`](context/02_api_and_data_contracts.md) — `Product` schema (+ `embedding`), verified CSV/vector data snapshot, endpoint table, validation rules, and sample payloads.
- [`03_audit_and_scaling_roadmap.md`](context/03_audit_and_scaling_roadmap.md) — Phase 1 audit fixes applied, security/password rotation status, and prioritized breaking refactors (E5 prefixes, auth/pagination).
- [`docs/flows/README.md`](flows/README.md) — Editable Excalidraw v2 diagram suite (4 focused views).

## 5. Verification & Extension Commands
- Validate Compose config: `docker compose config`
- Start stack: `docker compose up -d --build`
- Python syntax check: `python3 -m py_compile django/core/settings.py django/product/views.py django/product/servicess/engine.py django/product/signals.py django/product/apps.py django/product/management/commands/sync_vectors.py django/product/tests.py`
- Run backend tests: `docker compose exec web python manage.py test product`
- Seed catalog (bulk_create leaves `embedding = NULL`): `curl -sf http://localhost:8000/api/load-db`
- Backfill embeddings (resumable): `docker compose exec -e ENABLE_ENGINE_WARMUP=0 web python manage.py sync_vectors --rebuild --missing-only --batch-size 256`
- Verify backfill: `docker compose exec web python manage.py shell -c "from product.models import Product; print('total=', Product.objects.count(), 'with_emb=', Product.objects.exclude(embedding__isnull=True).count(), 'missing=', Product.objects.filter(embedding__isnull=True).count())"`
