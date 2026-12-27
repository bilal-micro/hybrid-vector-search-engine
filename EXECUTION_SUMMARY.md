# Execution Summary — Hybrid Vector Search Engine

## Latest Session — Move Vector Store Out of Process RAM (`pgvector` + Async Celery Sync)

### What was done
Moved vector storage completely out of process RAM (`Engine.vectors_np` / `Engine.products_vector` / flat `product_vectors.txt`) into **PostgreSQL + `pgvector`**, enabling safe horizontal web scaling and active asynchronous Celery embedding sync:

1. **Infrastructure & Config (`docker-compose.yaml`, `requirements.txt`, `settings.py`, `.env.example`)**
   - Switched `db` image from `postgres:15-alpine` to `pgvector/pgvector:pg15`.
   - Added `pgvector>=0.3.6,<1.0` to `django/requirements.txt`.
   - Added `EMBEDDING_DIMENSIONS` (default `384`) and `ENABLE_ASYNC_VECTOR_SYNC` (default `1`) settings and env vars; set `ENABLE_ENGINE_WARMUP: "0"` on the `celery` service.

2. **Schema, Migration & API Contract Preservation (`models.py`, `0002_product_embedding.py`, `serializers.py`, `admin.py`)**
   - Added `Product.embedding = VectorField(dimensions=384, null=True, blank=True)` with `HnswIndex` (`product_embedding_hnsw_idx`, `m=16`, `ef_construction=64`, `opclasses=['vector_cosine_ops']`).
   - Added migration `django/product/migrations/0002_product_embedding.py` with `VectorExtension()`, `AddField`, and `AddIndex`.
   - Changed `ProductSerializer` to `exclude = ('embedding',)` and excluded `embedding` in `ProductAdmin` so existing REST JSON payloads and Admin forms stay unchanged.

3. **RAM-Free Engine, Async Celery Tasks & Signals (`engine.py`, `tasks.py`, `signals.py`)**
   - Removed all in-memory vector arrays from `Engine`; only `SentenceTransformer` model weights remain cached in RAM (double-checked locking via `RLock`).
   - Added `build_product_text`, `encode_texts`, `embed_text`, `search_queryset` (single transactional PostgreSQL `CosineDistance` + price filter query), `train_all` (streamed `bulk_update` over DB rows), and `import_vectors_file`.
   - Prevented infinite Celery signal loops by writing embeddings via `Product.objects.filter(pk=...).update(embedding=vector)` (bypasses `post_save` and preserves `created_at`) and skipping `post_save` when `update_fields` excludes `{"title", "category", "brand"}`.
   - Enabled `add_product.delay(product_id)` inside `transaction.on_commit(...)` (gated by `ENABLE_ASYNC_VECTOR_SYNC=1`) with `autoretry_for=(Exception,)`, `retry_backoff=True`, `max_retries=3`, and missing-row tolerance (`filter().first()`).
   - Simplified `handle_product_delete` to log deletion on commit because `Product.embedding` is deleted atomically with the `Product` row in PostgreSQL.

4. **View, Backfill Command, Tests, Context & UI Handoff**
   - Updated `HelpMeToSearch.get` (`django/product/views.py`) to run a single `Engine.search_queryset(...)` SQL query (removed 2x over-fetch and Python `rank_map` re-sort).
   - Added management command `django/product/management/commands/sync_vectors.py` (`--from-file` or `--rebuild [--missing-only]`).
   - Added unit tests in `django/product/tests.py`.
   - Created `Plans/Logic/2026-12-26_23_02_TODO_PLAN.md` and `Plans/Logic/2026-12-26_23_02_UI_PROMPT_PLAN.md` (did **not** touch frontend `showcase/ArchitectureSimulator.tsx` per Logic Planner isolation).
   - Updated `docs/context/01_architecture_and_engine.md` and `docs/context/03_audit_and_scaling_roadmap.md`.

### Changes made
- **Modified:** `docker-compose.yaml`, `django/requirements.txt`, `django/core/settings.py`, `.env.example`, `django/product/models.py`, `django/product/serializers.py`, `django/product/admin.py`, `django/product/servicess/engine.py`, `django/product/tasks.py`, `django/product/signals.py`, `django/product/views.py`, `docs/context/01_architecture_and_engine.md`, `docs/context/03_audit_and_scaling_roadmap.md`, `EXECUTION_SUMMARY.md`
- **Created:** `django/product/migrations/0002_product_embedding.py`, `django/product/management/__init__.py`, `django/product/management/commands/__init__.py`, `django/product/management/commands/sync_vectors.py`, `django/product/tests.py`, `Plans/Logic/2026-12-26_23_02_TODO_PLAN.md`, `Plans/Logic/2026-12-26_23_02_UI_PROMPT_PLAN.md`

### Verification executed
- `python3 -m py_compile` passed on all 14 touched/created Python files.
- Line count check passed (all modules under 600 lines; largest is `django/product/servicess/engine.py` at 274 lines).
- `docker compose config --quiet` passed.
- Isolated Python smoke tests with stubbed `pgvector` passed for `Engine`, `signals`, `tasks`, `import_vectors_file`, `0002_product_embedding.py`, and `serializers.py` (`ISOLATED_SMOKE_TESTS_PASSED`).
- `searcher.remap_files` succeeded (13 files / 81 components indexed into `SearchEngine-NLP_20261226T210452Z.sqlite3`).

### Needs Review
1. **Docker runtime migration & backfill:** `pgvector`, `numpy`, `sentence_transformers`, and `djangorestframework` are not installed in the host Python environment. Run:
   ```bash
   docker compose up --build
   docker compose exec web python manage.py test product
   docker compose exec web python manage.py sync_vectors --rebuild
   ```
   (Use `--rebuild` after `GET /api/load-db` so every `Product.embedding` matches its exact PostgreSQL PK and `title category brand` text.)
2. **Legacy `product_vectors.txt`:** Can still be imported into matching PKs via `python manage.py sync_vectors --from-file /app/product_vectors.txt`.
3. **UI simulator update:** Paste the prompt from `Plans/Logic/2026-12-26_23_02_UI_PROMPT_PLAN.md` into a UI chat to update `showcase/ArchitectureSimulator.tsx`.
4. **Prior session items still pending:** Rotate the previously committed `django/.env` DB password if reused outside local Docker, and review the pre-existing staged/untracked files from the earlier documentary session before committing.
