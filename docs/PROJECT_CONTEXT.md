# Project Context Pack — Hybrid Vector Search Engine

**Last Verified:** 2026-12-27 (git `main` @ `ea8c27f` + rename to Hybrid Vector Search Engine)  
**Repository:** `/home/belal/SearchEngine-NLP-Orch`

## 1. Executive Overview
`Hybrid Vector Search Engine` is a standalone bilingual (**English & Arabic**) semantic product search backend built with **Django 5.2.1**, **Django REST Framework 3.16.0**, **PostgreSQL 15**, **Redis 7**, **Celery 5.5.2**, and **SentenceTransformers (`intfloat/multilingual-e5-small`)**. It exposes both dense-vector semantic search (`/api/help-me-to-serach`) and SQL `icontains` lexical search (`/api/normal-search`) against the same `Product` catalog.

## 2. Tech Stack & Runtime Topology
| Service | Image / Runtime | Port | Role |
|---|---|---|---|
| `web` | `python:3.11-slim` (Django 5.2.1 + DRF 3.16.0 + `jazzmin`) | `8000` | REST API, admin UI, in-process NLP `Engine` warmup & search |
| `db` | `postgres:15-alpine` | `5432` | Primary relational store (`product_db`, `product_product` table) |
| `redis` | `redis:7-alpine` | `6379` | Celery broker & result backend |
| `celery` | `python:3.11-slim` (`celery -A core worker`) | — | Wired async worker (standby while vectors live in `web` RAM) |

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
│   ├── requirements.txt                     # Django, DRF, Celery, redis, psycopg2-binary, faiss-cpu, sentence-transformers
│   ├── manage.py
│   ├── products_20k_mixed.csv               # 30,000 rows (1.7 MB)
│   ├── product_vectors.txt                  # 10,553 x 384-dim embeddings (37 MB; 10,000 EN + 553 AR)
│   ├── core/
│   │   ├── settings.py                      # Env-driven config, DB, Celery, NLP paths, logging
│   │   ├── celery.py                        # Celery('core') app factory + autodiscover
│   │   ├── urls.py                          # /admin/ and /api/ mount
│   │   ├── asgi.py / wsgi.py
│   └── product/
│       ├── models.py                        # Product model (title, category, brand, price, created_at)
│       ├── serializers.py                   # ProductSerializer (fields='__all__')
│       ├── urls.py                          # 5 API endpoints
│       ├── views.py                         # CRUD, HelpMeToSearch, NormalSearch, LoadDB
│       ├── signals.py                       # post_save/post_delete -> transaction.on_commit sync
│       ├── tasks.py                         # @app.task: setup_engine, add_product, remove_product
│       ├── apps.py                          # ProductConfig.ready() daemon warmup guard
│       ├── admin.py                         # ProductAdmin (jazzmin)
│       ├── migrations/0001_initial.py
│       └── servicess/engine.py              # Engine (RLock, E5-small, NumPy cosine similarity)
├── docs/
│   ├── PROJECT_CONTEXT.md                   # This file
│   ├── context/                             # Modular technical deep-dives
│   └── flows/                               # 4 Excalidraw v2 architecture & lifecycle diagrams
├── showcase/
│   └── ArchitectureSimulator.tsx            # Self-contained React + SVG portfolio simulator
└── portfolio-meta.json                      # Structured summary for belal-hassan.com
```

## 4. Core Deep-Dive Index
- [`01_architecture_and_engine.md`](context/01_architecture_and_engine.md) — `Engine` internals, locking, atomic file writes, startup warmup, and why Celery `.delay()` is standby.
- [`02_api_and_data_contracts.md`](context/02_api_and_data_contracts.md) — `Product` schema, verified CSV/vector data snapshot, endpoint table, validation rules, and sample payloads.
- [`03_audit_and_scaling_roadmap.md`](context/03_audit_and_scaling_roadmap.md) — Phase 1 audit fixes applied, security notes, and prioritized breaking refactors (FAISS/pgvector, E5 prefixes, auth/pagination).
- [`docs/flows/README.md`](flows/README.md) — Editable Excalidraw v2 diagram suite (4 focused views).

## 5. Verification & Extension Commands
- Validate Compose config: `docker compose config`
- Start stack: `docker compose up --build`
- Python syntax check: `python3 -m py_compile django/core/settings.py django/product/views.py django/product/servicess/engine.py django/product/signals.py django/product/apps.py`
- Rebuild vectors against DB CSV: `docker compose exec web python manage.py shell -c "from product.servicess.engine import Engine; Engine.train(); Engine.train_all('products_20k_mixed.csv')"`
