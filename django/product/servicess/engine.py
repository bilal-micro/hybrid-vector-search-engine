import logging
import threading
from pathlib import Path

from django.conf import settings
from pgvector.django import CosineDistance

logger = logging.getLogger(__name__)


def _vectors_path() -> Path:
    return Path(getattr(settings, "VECTORS_FILE_PATH", "product_vectors.txt"))


def _model_name() -> str:
    return getattr(settings, "EMBEDDING_MODEL_NAME", "intfloat/multilingual-e5-small")


def _embedding_dimensions() -> int:
    return int(getattr(settings, "EMBEDDING_DIMENSIONS", 384))


class Engine:
    """Stateless vector search wrapper backed by PostgreSQL + pgvector.

    Only the SentenceTransformer model weights live in process RAM; all product
    embeddings are stored and queried directly in PostgreSQL so web and Celery
    worker processes stay consistent without cross-process RAM drift.
    """

    model = None
    _lock = threading.RLock()

    @staticmethod
    def is_ready() -> bool:
        with Engine._lock:
            return Engine.model is not None

    @staticmethod
    def load_model():
        with Engine._lock:
            if Engine.model is not None:
                return Engine.model
            model_name = _model_name()
            try:
                from sentence_transformers import SentenceTransformer

                logger.info("Loading embedding model: %s", model_name)
                Engine.model = SentenceTransformer(model_name)
                logger.info("Embedding model ready: %s", model_name)
            except Exception:
                logger.exception("Failed to load embedding model %s", model_name)
                return None
            return Engine.model

    @staticmethod
    def train() -> None:
        """Warm up embedding model weights (vectors now live in pgvector)."""
        Engine.load_model()

    @staticmethod
    def build_product_text(product) -> str:
        parts = [
            str(getattr(product, "title", "") or "").strip(),
            str(getattr(product, "category", "") or "").strip(),
            str(getattr(product, "brand", "") or "").strip(),
        ]
        return " ".join(part for part in parts if part)

    @staticmethod
    def encode_texts(texts: list[str], *, allow_lazy_load: bool = True) -> list[list[float]]:
        if not texts:
            return []

        if allow_lazy_load:
            model = Engine.load_model()
        else:
            with Engine._lock:
                model = Engine.model
        if model is None:
            return []

        raw_vectors = model.encode(texts, convert_to_numpy=True)
        expected_dims = _embedding_dimensions()
        vectors: list[list[float]] = []
        for raw in raw_vectors:
            vec = [float(x) for x in raw.tolist()]
            if len(vec) != expected_dims:
                raise ValueError(
                    f"Embedding dimension mismatch: expected {expected_dims}, got {len(vec)}."
                )
            vectors.append(vec)
        return vectors

    @staticmethod
    def embed_text(text: str, *, allow_lazy_load: bool = True) -> list[float] | None:
        cleaned = (text or "").strip()
        if not cleaned:
            return None
        vectors = Engine.encode_texts([cleaned], allow_lazy_load=allow_lazy_load)
        return vectors[0] if vectors else None

    @staticmethod
    def add_new_product(product) -> bool:
        from product.models import Product

        text = Engine.build_product_text(product)
        if not text:
            logger.warning("Skipping embedding for product %s: empty text.", product.pk)
            return False

        vector = Engine.embed_text(text, allow_lazy_load=True)
        if vector is None:
            raise RuntimeError(f"Embedding model unavailable for product id={product.pk}.")

        # Use QuerySet.update() to bypass post_save signals (prevents Celery loops)
        # and avoid bumping Product.created_at (auto_now=True).
        updated = Product.objects.filter(pk=product.pk).update(embedding=vector)
        return bool(updated)

    @staticmethod
    def remove_product(product_id: int) -> bool:
        from product.models import Product

        updated = Product.objects.filter(pk=int(product_id)).update(embedding=None)
        return bool(updated)

    @staticmethod
    def train_all(batch_size: int = 256, *, missing_only: bool = False) -> int:
        from product.models import Product

        if Engine.load_model() is None:
            logger.warning("train_all aborted: embedding model could not be loaded.")
            return 0

        batch_size = max(1, int(batch_size))
        base_qs = Product.objects.all()
        if missing_only:
            base_qs = base_qs.filter(embedding__isnull=True)

        total_updated = 0
        last_pk = None

        while True:
            batch_qs = base_qs.order_by("pk")
            if last_pk is not None:
                batch_qs = batch_qs.filter(pk__gt=last_pk)
            batch = list(batch_qs[:batch_size])
            if not batch:
                break
            last_pk = batch[-1].pk
            total_updated += Engine._flush_embedding_batch(batch)

        logger.info("Persisted %d product embeddings into pgvector.", total_updated)
        return total_updated

    @staticmethod
    def _flush_embedding_batch(products: list) -> int:
        from product.models import Product

        to_encode = []
        texts = []
        for product in products:
            text = Engine.build_product_text(product)
            if not text:
                logger.warning("Skipping embedding for product %s: empty text.", product.pk)
                continue
            to_encode.append(product)
            texts.append(text)

        if not to_encode:
            return 0

        vectors = Engine.encode_texts(texts, allow_lazy_load=True)
        if len(vectors) != len(to_encode):
            raise RuntimeError("Encoded vector count did not match product batch size.")

        for product, vector in zip(to_encode, vectors):
            product.embedding = vector

        Product.objects.bulk_update(to_encode, ["embedding"], batch_size=len(to_encode))
        return len(to_encode)

    @staticmethod
    def import_vectors_file(
        file_path: str | Path | None = None,
        batch_size: int = 500,
    ) -> dict[str, int]:
        from product.models import Product

        vectors_file = Path(file_path) if file_path else _vectors_path()
        if not vectors_file.exists():
            raise FileNotFoundError(f"Vectors file not found at {vectors_file}")

        expected_dims = _embedding_dimensions()
        stats = {"parsed": 0, "updated": 0, "skipped": 0, "missing_in_db": 0}
        pending: dict[int, list[float]] = {}

        def _flush() -> None:
            if not pending:
                return
            products = list(Product.objects.filter(pk__in=pending.keys()).only("pk"))
            found_ids = {p.pk for p in products}
            stats["missing_in_db"] += len(pending) - len(found_ids)
            for product in products:
                product.embedding = pending[product.pk]
            if products:
                Product.objects.bulk_update(products, ["embedding"], batch_size=len(products))
                stats["updated"] += len(products)
            pending.clear()

        with vectors_file.open("r", encoding="utf-8") as f:
            for line_no, raw_line in enumerate(f, start=1):
                line = raw_line.strip()
                if not line:
                    continue
                parts = line.split(",", 2)
                if len(parts) != 3:
                    logger.warning("Skipping malformed vector line %d", line_no)
                    stats["skipped"] += 1
                    continue
                pid_str, _name, vec_str = parts
                try:
                    pid = int(pid_str)
                    vector = [float(x) for x in vec_str.split()]
                except ValueError:
                    logger.warning("Skipping unparseable vector line %d", line_no)
                    stats["skipped"] += 1
                    continue
                if len(vector) != expected_dims:
                    logger.warning(
                        "Skipping vector line %d with dim=%d (expected %d)",
                        line_no,
                        len(vector),
                        expected_dims,
                    )
                    stats["skipped"] += 1
                    continue
                stats["parsed"] += 1
                pending[pid] = vector
                if len(pending) >= batch_size:
                    _flush()

        _flush()
        logger.info("Vector import complete from %s: %s", vectors_file, stats)
        return stats

    @staticmethod
    def search_queryset(
        query: str,
        k: int = 5,
        *,
        min_price: float | None = None,
        max_price: float | None = None,
    ):
        from product.models import Product

        if not query or not query.strip() or k <= 0:
            return []

        if not Engine.is_ready():
            return []

        try:
            query_vec = Engine.embed_text(query.strip(), allow_lazy_load=False)
            if query_vec is None:
                return []

            qs = Product.objects.exclude(embedding__isnull=True)
            if min_price is not None:
                qs = qs.filter(price__gte=min_price)
            if max_price is not None:
                qs = qs.filter(price__lte=max_price)

            return (
                qs.annotate(distance=CosineDistance("embedding", query_vec))
                .order_by("distance")[:k]
            )
        except Exception:
            logger.exception("Semantic search failed for query=%r", query)
            return []

    @staticmethod
    def search_product(data: str, k: int = 5) -> list[int]:
        results = Engine.search_queryset(data, k=k)
        return [product.pk for product in results]
