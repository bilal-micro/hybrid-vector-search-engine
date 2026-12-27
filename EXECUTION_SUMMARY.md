# Execution Summary — Hybrid Vector Search Engine

## Latest Session — Public Git History Scrub, Exposure Note Correction & Deployment Hypothesis (2026-12-27 Follow-up)

### What was done
1. **Git history scrub (owner-approved Option B)**
   - Backed up all refs to a temporary outside-workspace mirror, then rewrote a fresh clone with `git filter-repo`: `--replace-text` for the old `DJANGO_DB_PASSWORD` literal and old `django-insecure-...` `SECRET_KEY`, plus `--invert-paths` for `django/.env` and `**/__pycache__/**` (including `settings.cpython-312.pyc`).
   - Verified 0 matches of both old secrets across all rewritten blobs, 0 `.env`/`__pycache__`/`.pyc` paths in rewritten history, and clean `git fsck --full`; force-pushed `main` with `--force-with-lease=main:39919c517daa0e3fafbddce64f400c46606721e2` (remote `main` rewritten to `cb1716c...`). Temporary `/tmp/replacements.txt` and the backup mirror were shredded/deleted after verification.
   - Synced the local working repo to rewritten `origin/main`; local untracked `.env` checksum verified unchanged.
2. **Exposure scope corrected to 4 historic paths**
   - Previous note understated exposure as only `django/.env`; history actually contained the leaked literals in `docker-compose.yaml`, `django/.env`, `django/core/settings.py`, and `django/core/__pycache__/settings.cpython-312.pyc`. `docs/context/03_audit_and_scaling_roadmap.md` updated accordingly.
3. **External password rotation confirmation — still pending**
   - The Act/Edit handoff prompt left decision #1 as the literal `[CHOOSE ONE: ...]` placeholder, so no confirmation statement was selected. No confirmation was fabricated; the owner must confirm the old password was never reused externally or rotate it everywhere it was reused.
4. **Docker stack / migrations / tests / catalog seed / `pgvector` backfill — NOT executed**
   - Per explicit user follow-up ("dont run test or any of it make it like hyposis if it work or not"), Docker build, migrations, `manage.py test product`, `/api/load-db`, and `sync_vectors` were not run.
   - Hypothesis only: `docker compose up -d --build` → `showmigrations product` shows `0001_initial` and `0002_product_embedding` applied; `manage.py test product` passes; `/api/load-db` returns `loaded=30000`; `sync_vectors --rebuild --missing-only --batch-size 64` updates 30,000 rows (RAM-permitting) and DB check prints `total=30000 with_emb=30000 missing=0`; `/api/help-me-to-serach?keyword=apple+books&k=5` returns non-empty JSON `data` with no `embedding` field. First run also downloads ~470 MB model into `hf_cache`; blank-text skip warnings may leave `missing > 0`.
5. **Public repo hygiene**
   - Untracked `Plans/` from Git (`git rm -r --cached Plans/`, added `Plans/` to `.gitignore`); local planning files remain on disk. Note: previously committed `Plans/` content still exists in older rewritten history.

### Changes made
- **Modified:** `docs/context/03_audit_and_scaling_roadmap.md`, `EXECUTION_SUMMARY.md`, `.gitignore`
- **Untracked (kept locally):** `Plans/`

### Verification executed
- Rewritten-history scan: 97 blobs checked, 0 occurrences of old password or old `SECRET_KEY`; no `django/.env`, `__pycache__`, or `.pyc` paths remain; `git fsck --full` exit 0.
- Force-push succeeded (`+ 39919c5...cb1716c main -> main (forced update)`); local `.env` checksum matched pre/post sync.
- No Docker, Django test, migration, seed, or backfill commands were executed (per user instruction).

### Needs Review
- Owner decision #1 (external password reuse/rotation) remains unanswered; confirm/rotate before deployment.
- Run the hypothetical Docker/backfill steps above in your own terminal when ready (use `--batch-size 64` on this 15 GB RAM host).
- Decide whether older `Plans/` content in rewritten history should also be scrubbed (not done).

## Earlier Session — DB Password Rotation Audit & Deployment-Ready Backfill (2026-12-27)

### What was done
Prepared the repository for future deployment without booting the Docker stack or seeding the catalog:

1. **Credential audit & local secret hygiene**
   - Confirmed the old `DJANGO_DB_PASSWORD` (and old `django-insecure-...` `SECRET_KEY`) is absent from tracked files in `HEAD`, but remained in published history across 4 paths: `docker-compose.yaml`, `django/.env`, `django/core/settings.py`, and `django/core/__pycache__/settings.cpython-312.pyc`; these were scrubbed on 2026-12-27 (see latest section).
   - Created a local, gitignored `.env` with freshly generated random `DJANGO_SECRET_KEY` and `DJANGO_DB_PASSWORD` (values never printed or committed).
   - Documented that the owner must confirm whether the old password was reused on any external service and rotate it there before deployment. History purge via `git filter-repo` was subsequently approved and executed on 2026-12-27 (see latest section).

2. **Backfill path hardening**
   - `django/product/apps.py`: added `"sync_vectors"` to `_SKIP_COMMANDS` so `manage.py sync_vectors` never spawns the background warmup thread/model load.
   - `django/product/servicess/engine.py`: `Engine.train_all` now uses keyset pagination (`pk__gt=last_pk`, `order_by("pk")[:batch_size]`, `batch_size = max(1, int(batch_size))`); `_flush_embedding_batch` skips blank-text products with a warning.
   - `django/product/tests.py`: added tests for keyset pagination across batches, `missing_only=True`, blank-text skipping, and `sync_vectors` warmup skip.

3. **pgvector docs & architecture diagrams refresh**
   - Updated `docs/context/01_architecture_and_engine.md`, `02_api_and_data_contracts.md`, `03_audit_and_scaling_roadmap.md`, `docs/PROJECT_CONTEXT.md`, `docs/flows/README.md`, and all 4 `docs/flows/*.excalidraw` diagrams from RAM-based vector wording to `pgvector` + active async Celery.
   - Created `Plans/Logic/2026-12-27_12_24_TODO_PLAN.md` (session `978e785d-e503-461f-bbab-7cdae7d218d8`).

### Changes made
- **Modified:** `django/product/apps.py`, `django/product/servicess/engine.py`, `django/product/tests.py`, `docs/context/01_architecture_and_engine.md`, `docs/context/02_api_and_data_contracts.md`, `docs/context/03_audit_and_scaling_roadmap.md`, `docs/PROJECT_CONTEXT.md`, `docs/flows/README.md`, `docs/flows/01_system_architecture.excalidraw`, `docs/flows/02_semantic_vs_lexical_search_flow.excalidraw`, `docs/flows/03_product_mutation_and_vector_sync.excalidraw`, `docs/flows/04_docker_and_startup_lifecycle.excalidraw`, `EXECUTION_SUMMARY.md`
- **Created:** `Plans/Logic/2026-12-27_12_24_TODO_PLAN.md` (plus local gitignored `.env`)

### Verification executed
- `python3 -m py_compile` passed on all edited Python files.
- `docker compose config --quiet` passed.
- All 4 `.excalidraw` files validated as well-formed JSON.
- `_SKIP_COMMANDS` contains `sync_vectors` (verified by import).
- All edited Python modules remain well under 600 lines (engine 286, tests 315, apps 48).
- Django backend tests were not executed locally (`pgvector`, `djangorestframework`, `sentence_transformers` are not installed in the host Python); run them in Docker at deploy time.

### Deployment handoff (hypothetical only — not executed; user instructed no Docker/tests/backfill)
1. Confirm externally reused old DB password is rotated; keep `.env` untracked on the server.
2. `docker compose up -d --build`
3. `docker compose exec web python manage.py test product`
4. `curl -sf http://localhost:8000/api/load-db` (seeds 30,000 rows with `embedding = NULL`)
5. `docker compose exec -e ENABLE_ENGINE_WARMUP=0 web python manage.py sync_vectors --rebuild --missing-only --batch-size 64`
6. Verify `total=30000 with_emb=30000 missing=0` and smoke-test `curl -sf "http://localhost:8000/api/help-me-to-serach?keyword=apple+books&k=5"`.

### Needs Review
- Owner confirmation of external DB-password reuse / rotation (still pending after 2026-12-27 handoff — confirmation choice was left unselected); public Git history scrub executed 2026-12-27.

## Previous Session — Move Vector Store Out of Process RAM (`pgvector` + Async Celery Sync)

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
