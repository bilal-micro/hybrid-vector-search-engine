# 03 — Codebase Audit Log & Scaling Roadmap

## Phase 1 Hygiene Fixes Applied (Non-Breaking)

| Category | Finding | Fix Applied |
|---|---|---|
| **Secrets** | `django/.env` committed to Git with plaintext DB password; duplicated in `settings.py` and `docker-compose.yaml`; hardcoded `django-insecure-...` `SECRET_KEY`. | Untracked & removed `django/.env`; added `.env.example`; updated `.gitignore`; moved all settings to `os.getenv(...)` with `ValueError` guard when `DEBUG=0` and `DJANGO_SECRET_KEY` is missing. |
| **Docker Build** | `requirements.txt` lacked `psycopg2-binary` and `redis`, and included dummy `django-rest-framework==0.1.0`. | Added `psycopg2-binary>=2.9.9,<3.0` and `redis>=5.0,<6.0`; removed dummy wrapper; pinned `django-jazzmin>=3.0,<4.0`. |
| **Entrypoint & Compose** | `entrypoint.sh` relied on `nc` (missing in `python:3.11-slim`) and hardcoded `runserver`, breaking `celery` command. `docker-compose.yaml` mounted `.:/app` on `celery` instead of `./django:/app`, lacked healthchecks, and lost HuggingFace cache on rebuild. | Switched Postgres wait to Python TCP socket check; gated migrations via `RUN_MIGRATIONS`; ended with `exec "$@"`; added `pg_isready` & `redis-cli ping` healthchecks; fixed `celery` mount; added `hf_cache` volume; used `env_file` with `required: false`. |
| **Engine Safety** | Bare `except:` blocks; no locking; duplicate appends on repeated `train()`; `split(',')` broke on commas in titles; in-memory matrix drifted out of sync on `add_new_product` / `remove_product`. | Added `threading.RLock`, structured `logging`, `split(",", 2)`, atomic `.tmp` writes, full RAM+disk sync, empty-array & empty-query guards, and `settings`-anchored paths. |
| **View Safety** | `k=0` triggered `argsort()[-0:]` bug; invalid numeric params returned `500`; `HelpMeToSearch` lost cosine rank order after SQL `filter(id__in=...)`; `NormalSearch` crashed on missing `keyword`; `LoadDB` printed 30,000 lines and triggered 30,000 synchronous embeddings. | Added `_parse_positive_int` & `_parse_float_param` (`400` responses); re-sorted by `rank_map` and sliced `[:k]`; guarded empty `keyword`; switched `LoadDB` to `bulk_create(batch_size=1000)` using `settings.PRODUCTS_CSV_PATH`. |
| **Signal & Warmup Safety** | Signals fired before transaction commit and used `print()`. `apps.py` launched warmup thread even during `migrate`/`check`/`celery`/autoreloader parent process. | Wrapped signal handlers in `transaction.on_commit(...)` with `logger.exception`; guarded `ProductConfig.ready()` with CLI/reloader checks and `daemon=True`. |

> **Security Follow-up:** Because `django/.env` existed in earlier Git commits (`93fbd01..c73cafa`), rotate that password anywhere it was reused outside local development.

## Completed Refactor Milestones

1. **Vector Store Migration (`pgvector`) — Completed:** Added `Product.embedding = VectorField(dimensions=384, null=True, blank=True)` with `HnswIndex` (`vector_cosine_ops`), switched `docker-compose.yaml` `db` to `pgvector/pgvector:pg15`, removed all in-memory vector arrays from `Engine`, excluded `embedding` from `ProductSerializer` & `ProductAdmin`, moved `HelpMeToSearch` to a single SQL `CosineDistance` + price filter query, and added `python manage.py sync_vectors`.
2. **Async Celery Indexing — Completed:** Enabled `add_product.delay(product_id)` on `transaction.on_commit` (gated by `ENABLE_ASYNC_VECTOR_SYNC=1`), prevented recursive signals via `QuerySet.update(embedding=...)` + `update_fields` filtering, added `autoretry_for`/`max_retries=3`, and relied on atomic PostgreSQL deletes for `post_delete`.

## Remaining Breaking Refactor Backlog (Not Silently Changed)

1. **E5 Prompt Formatting:** Re-embed the catalog using `passage: {title} {category} {brand}` and encode search queries with `query: {text}` per the `intfloat/multilingual-e5-small` model card.
2. **API Route & Package Renames:** Add `/api/semantic-search/` alias alongside `/api/help-me-to-serach` (deprecate typo in v2); rename `product/servicess/` -> `product/services/`.
3. **Model Migration `0003`:** Change `Product.created_at` to `auto_now_add=True`, add `updated_at = DateTimeField(auto_now=True)`, and fix `brand` `verbose_name` (`'العلامة التجارية'`).
4. **Production Hardening:** Replace `GET /api/load-db` with a `seed_products` management command, add DRF pagination to `GET /api/products/`, add JWT/API-key auth + throttling, add `/api/health/` readiness probe, and configure Gunicorn in Docker production override.
5. **Git Hygiene:** Move legacy `product_vectors.txt` out of Git / to object storage and rotate previously committed DB credentials if reused outside local Docker.
