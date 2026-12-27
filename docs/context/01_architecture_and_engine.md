# 01 — Architecture, NLP Engine & Async Wiring

## Core Components

### `django/product/servicess/engine.py::Engine`
The semantic retrieval engine is a **stateless vector wrapper backed by PostgreSQL + `pgvector`**. Only the `SentenceTransformer` model weights live in process RAM (guarded by `Engine._lock = threading.RLock()`); **zero product vectors are stored in web or worker RAM**.

- **State attribute:**
  - `Engine.model`: `SentenceTransformer | None` loaded from `settings.EMBEDDING_MODEL_NAME` (default `intfloat/multilingual-e5-small`, `EMBEDDING_DIMENSIONS=384`).
- **Methods:**
  - `is_ready() -> bool`: Thread-safe check (`model is not None`).
  - `load_model()`: Double-checked locking lazy loader for `SentenceTransformer`.
  - `train() -> None`: Compatibility alias that warms up `Engine.model` weights only (no longer loads `product_vectors.txt`).
  - `build_product_text(product) -> str`: Formats `"{title} {category} {brand}"` consistently for both async sync and batch rebuilds.
  - `encode_texts(texts, allow_lazy_load=True)` / `embed_text(text, allow_lazy_load=True)`: Encodes text and validates output length against `settings.EMBEDDING_DIMENSIONS`.
  - `add_new_product(product) -> bool`: Encodes `build_product_text(product)` and persists via `Product.objects.filter(pk=product.pk).update(embedding=vector)` (bypasses `post_save` signals to prevent Celery loops and preserves `created_at`). Raises `RuntimeError` if model loading fails so Celery autoretry fires.
  - `remove_product(product_id) -> bool`: Clears `embedding=None` via `QuerySet.update()`.
  - `train_all(batch_size=256, missing_only=False) -> int`: Clamps `batch_size >= 1` and walks `Product` rows with **keyset pagination** (`pk__gt=last_pk`, `order_by("pk")[:batch_size]`) so `bulk_update` never contends with a streaming server-side cursor; skips blank-text rows with a warning and is resumable via `missing_only=True`.
  - `import_vectors_file(file_path=None, batch_size=500) -> dict`: Streams legacy `product_vectors.txt` lines into matching `Product.embedding` rows via `bulk_update`.
  - `search_queryset(query, k=5, min_price=None, max_price=None)`: Single transactional PostgreSQL query combining `.exclude(embedding__isnull=True)`, `price__gte`/`price__lte`, `CosineDistance("embedding", query_vec)`, `.order_by("distance")[:k]`. Returns `[]` immediately while `Engine.model is None`.
  - `search_product(data, k=5) -> list[int]`: Thin wrapper returning product IDs from `search_queryset`.

### `django/product/apps.py::ProductConfig.ready`
- Registers `product.signals`.
- Starts `threading.Thread(target=setup_engine, daemon=True, name="engine-warmup")` **only** when `ENABLE_ENGINE_WARMUP` is truthy, process is not Celery (`ENABLE_ENGINE_WARMUP=0` in `docker-compose.yaml` as well), not a management command, and not Django's autoreloader parent.
- `_SKIP_COMMANDS` explicitly includes `"sync_vectors"` so running `python manage.py sync_vectors ...` never spawns a redundant warmup thread for the ~470 MB embedding model.

### `django/product/signals.py` & `django/product/tasks.py`
- `handle_product_save` (`post_save` on `Product`) skips updates whose `update_fields` do not intersect `{"title", "category", "brand"}`, then inside `transaction.on_commit(...)` dispatches **`add_product.delay(product_id)`** when `settings.ENABLE_ASYNC_VECTOR_SYNC` is truthy (default `True`), or calls `add_product(product_id)` synchronously otherwise.
- `add_product` (`@app.task(bind=True, autoretry_for=(Exception,), retry_backoff=True, max_retries=3)`) uses `Product.objects.filter(pk=product_id).first()` so delete-before-worker races return `False` cleanly.
- `handle_product_delete` only logs deletion on commit because `Product.embedding` lives on the deleted PostgreSQL row (atomic delete with zero Celery overhead).

## End-to-End Call Chains
- **Semantic Search:** `HelpMeToSearch.get` -> `_parse_positive_int` / `_parse_float_param` -> `Engine.search_queryset` -> `SentenceTransformer.encode` -> single PostgreSQL `HnswIndex` `CosineDistance` + price filter `LIMIT k` -> `ProductSerializer` (`embedding` excluded).
- **Lexical Search:** `NormalSearch.get` -> `_parse_positive_int` / `_parse_float_param` -> `Product.objects.filter(Q(title|category|brand icontains) & price filters)[:k]` -> `ProductSerializer`.
- **Product Create/Update:** `ProductListCreateAPIView.post` / `ProductDetailAPIView.put` -> `ProductSerializer.save` -> PostgreSQL commit -> `signals.handle_product_save` (`transaction.on_commit`) -> Redis -> Celery `add_product.delay(id)` -> `Engine.add_new_product` (`QuerySet.update(embedding=...)`).
- **Product Delete:** `ProductDetailAPIView.delete` -> `product.delete()` -> PostgreSQL atomically deletes row + `embedding` -> `signals.handle_product_delete` logs commit.
- **Backfill / Migration:** After `GET /api/load-db` seeds 30,000 rows via `bulk_create` (which bypasses `post_save`, leaving `embedding = NULL`), deployment runs `python manage.py sync_vectors --rebuild --missing-only --batch-size 256` (resumable). Do **not** use `--from-file /app/product_vectors.txt` on a fresh DB because its legacy PKs (`1915..12467`) are misaligned with auto-increment PKs starting at `1`.
