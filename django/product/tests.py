import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from django.test import SimpleTestCase, override_settings
from rest_framework.test import APIRequestFactory

from product.serializers import ProductSerializer
from product.servicess.engine import Engine
from product.signals import handle_product_delete, handle_product_save
from product.tasks import add_product, remove_product
from product.views import HelpMeToSearch


class _FakeArray:
    def __init__(self, rows):
        self._rows = rows

    def __iter__(self):
        return iter(self._rows)


class _FakeRow:
    def __init__(self, values):
        self._values = values

    def tolist(self):
        return list(self._values)


class _FakeQuerySet:
    def __init__(self, rows):
        self._rows = list(rows)

    def order_by(self, *fields):
        return self

    def filter(self, **kwargs):
        rows = list(self._rows)
        for key, value in kwargs.items():
            if key == "embedding__isnull" and value:
                rows = [r for r in rows if getattr(r, "embedding", None) is None]
            elif key == "pk__gt":
                rows = [r for r in rows if r.pk > value]
            else:
                raise AssertionError(f"Unexpected filter argument: {key}")
        return _FakeQuerySet(rows)

    def __getitem__(self, item):
        return _FakeQuerySet(self._rows[item])

    def __iter__(self):
        return iter(self._rows)

    def __len__(self):
        return len(self._rows)

    def __bool__(self):
        return bool(self._rows)


class EnginePgvectorTests(SimpleTestCase):
    def tearDown(self):
        Engine.model = None

    def test_no_vectors_stored_in_process_ram(self):
        self.assertFalse(hasattr(Engine, "vectors_np"))
        self.assertFalse(hasattr(Engine, "products_vector"))

    def test_build_product_text_combines_fields(self):
        product = SimpleNamespace(title="Phone X", category="Electronics", brand="Acme")
        self.assertEqual(Engine.build_product_text(product), "Phone X Electronics Acme")

    @override_settings(EMBEDDING_DIMENSIONS=3)
    def test_add_new_product_uses_queryset_update_not_save(self):
        fake_model = MagicMock()
        fake_model.encode.return_value = _FakeArray([_FakeRow([0.1, 0.2, 0.3])])
        Engine.model = fake_model

        product = MagicMock(pk=42, title="Laptop", category="Tech", brand="Dell")
        mock_qs = MagicMock()
        mock_qs.update.return_value = 1

        with patch("product.models.Product.objects.filter", return_value=mock_qs) as mock_filter:
            result = Engine.add_new_product(product)

        self.assertTrue(result)
        mock_filter.assert_called_once_with(pk=42)
        mock_qs.update.assert_called_once_with(embedding=[0.1, 0.2, 0.3])
        product.save.assert_not_called()

    @override_settings(EMBEDDING_DIMENSIONS=3)
    def test_add_new_product_raises_when_model_unavailable(self):
        product = SimpleNamespace(pk=7, title="Shoe", category="Fashion", brand="Nike")
        with patch.object(Engine, "load_model", return_value=None):
            with self.assertRaises(RuntimeError):
                Engine.add_new_product(product)

    @override_settings(EMBEDDING_DIMENSIONS=3)
    def test_encode_texts_rejects_dimension_mismatch(self):
        fake_model = MagicMock()
        fake_model.encode.return_value = _FakeArray([_FakeRow([0.1, 0.2])])
        Engine.model = fake_model

        with self.assertRaises(ValueError):
            Engine.encode_texts(["hello"], allow_lazy_load=False)

    def test_search_queryset_returns_empty_when_unready_or_invalid(self):
        self.assertEqual(Engine.search_queryset("", k=5), [])
        self.assertEqual(Engine.search_queryset("phone", k=0), [])
        self.assertEqual(Engine.search_queryset("phone", k=5), [])

    @override_settings(EMBEDDING_DIMENSIONS=3)
    def test_search_queryset_applies_price_filters_and_cosine_order(self):
        fake_model = MagicMock()
        fake_model.encode.return_value = _FakeArray([_FakeRow([0.2, 0.4, 0.6])])
        Engine.model = fake_model

        qs = MagicMock()
        qs.filter.return_value = qs
        qs.annotate.return_value = qs
        qs.order_by.return_value = [SimpleNamespace(pk=10), SimpleNamespace(pk=20)]

        with patch("product.models.Product.objects.exclude", return_value=qs) as mock_exclude:
            with patch("product.servicess.engine.CosineDistance", return_value="dist_expr") as mock_dist:
                results = Engine.search_queryset("phone", k=2, min_price=100.0, max_price=500.0)

        self.assertEqual([p.pk for p in results], [10, 20])
        mock_exclude.assert_called_once_with(embedding__isnull=True)
        self.assertEqual(qs.filter.call_count, 2)
        mock_dist.assert_called_once_with("embedding", [0.2, 0.4, 0.6])
        qs.annotate.assert_called_once_with(distance="dist_expr")
        qs.order_by.assert_called_once_with("distance")

    @override_settings(EMBEDDING_DIMENSIONS=3)
    def test_train_all_uses_keyset_pagination_across_batches(self):
        products = [
            SimpleNamespace(pk=i, title=f"Item {i}", category="Cat", brand="Brand", embedding=None)
            for i in range(1, 6)
        ]
        recorded_batches = []

        def fake_flush(batch):
            recorded_batches.append([p.pk for p in batch])
            return len(batch)

        with patch("product.models.Product.objects.all", return_value=_FakeQuerySet(products)):
            with patch.object(Engine, "load_model", return_value=object()):
                with patch.object(Engine, "_flush_embedding_batch", side_effect=fake_flush) as mock_flush:
                    total = Engine.train_all(batch_size=2)

        self.assertEqual(total, 5)
        self.assertEqual(recorded_batches, [[1, 2], [3, 4], [5]])
        self.assertEqual(mock_flush.call_count, 3)

    @override_settings(EMBEDDING_DIMENSIONS=3)
    def test_train_all_missing_only_skips_existing_embeddings(self):
        products = [
            SimpleNamespace(pk=i, title=f"Item {i}", category="Cat", brand="Brand", embedding=None)
            for i in range(1, 6)
        ]
        products[1].embedding = [0.1, 0.2, 0.3]
        products[3].embedding = [0.1, 0.2, 0.3]
        recorded_batches = []

        def fake_flush(batch):
            recorded_batches.append([p.pk for p in batch])
            return len(batch)

        with patch("product.models.Product.objects.all", return_value=_FakeQuerySet(products)):
            with patch.object(Engine, "load_model", return_value=object()):
                with patch.object(Engine, "_flush_embedding_batch", side_effect=fake_flush):
                    total = Engine.train_all(batch_size=2, missing_only=True)

        self.assertEqual(total, 3)
        self.assertEqual(recorded_batches, [[1, 3], [5]])

    @override_settings(EMBEDDING_DIMENSIONS=3)
    def test_flush_embedding_batch_skips_blank_texts(self):
        products = [
            SimpleNamespace(pk=1, title="  ", category="", brand=""),
            SimpleNamespace(pk=2, title="Laptop", category="Tech", brand="Dell"),
        ]
        fake_model = MagicMock()
        fake_model.encode.return_value = _FakeArray([_FakeRow([0.1, 0.2, 0.3])])
        Engine.model = fake_model

        with patch("product.models.Product.objects.bulk_update") as mock_bulk:
            count = Engine._flush_embedding_batch(products)

        self.assertEqual(count, 1)
        self.assertIsNone(getattr(products[0], "embedding", None))
        self.assertEqual(products[1].embedding, [0.1, 0.2, 0.3])
        mock_bulk.assert_called_once_with([products[1]], ["embedding"], batch_size=1)

    @override_settings(EMBEDDING_DIMENSIONS=3)
    def test_import_vectors_file_updates_matching_rows_and_skips_bad_lines(self):
        content = "\n".join([
            "10,Item A,0.1 0.2 0.3",
            "badline",
            "11,Item B,0.1 0.2",
            "12,Item C,0.4 0.5 0.6",
        ])
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", delete=False) as tmp:
            tmp.write(content)
            tmp_path = Path(tmp.name)

        try:
            existing = SimpleNamespace(pk=10, embedding=None)
            mock_filter_qs = MagicMock()
            mock_filter_qs.only.return_value = [existing]

            with patch("product.models.Product.objects.filter", return_value=mock_filter_qs):
                with patch("product.models.Product.objects.bulk_update") as mock_bulk:
                    stats = Engine.import_vectors_file(tmp_path, batch_size=10)

            self.assertEqual(stats, {"parsed": 2, "updated": 1, "skipped": 2, "missing_in_db": 1})
            self.assertEqual(existing.embedding, [0.1, 0.2, 0.3])
            mock_bulk.assert_called_once_with([existing], ["embedding"], batch_size=1)
        finally:
            tmp_path.unlink(missing_ok=True)


class AppConfigTests(SimpleTestCase):
    def test_sync_vectors_command_skips_engine_warmup(self):
        from product.apps import _SKIP_COMMANDS

        self.assertIn("sync_vectors", _SKIP_COMMANDS)

    @override_settings(ENABLE_ENGINE_WARMUP=True)
    def test_ready_does_not_start_warmup_for_sync_vectors(self):
        from product.apps import ProductConfig

        config = ProductConfig("product", __import__("product"))
        with patch("product.apps.threading.Thread") as mock_thread:
            with patch("product.apps.sys.argv", ["manage.py", "sync_vectors", "--rebuild"]):
                config.ready()

        mock_thread.assert_not_called()


class SignalAndTaskTests(SimpleTestCase):
    @override_settings(ENABLE_ASYNC_VECTOR_SYNC=True)
    def test_post_save_dispatches_celery_delay_on_commit(self):
        instance = SimpleNamespace(pk=99, title="Camera")
        with patch("product.signals.transaction.on_commit", side_effect=lambda fn: fn()):
            with patch("product.signals.add_product.delay") as mock_delay:
                handle_product_save(sender=None, instance=instance, created=True)

        mock_delay.assert_called_once_with(99)

    @override_settings(ENABLE_ASYNC_VECTOR_SYNC=True)
    def test_post_save_skips_unrelated_update_fields(self):
        instance = SimpleNamespace(pk=99, title="Camera")
        with patch("product.signals.transaction.on_commit") as mock_commit:
            handle_product_save(
                sender=None,
                instance=instance,
                created=False,
                update_fields={"price"},
            )
            handle_product_save(
                sender=None,
                instance=instance,
                created=False,
                update_fields={"embedding"},
            )

        mock_commit.assert_not_called()

    @override_settings(ENABLE_ASYNC_VECTOR_SYNC=False)
    def test_post_save_runs_sync_when_async_disabled(self):
        instance = SimpleNamespace(pk=55, title="Watch")
        with patch("product.signals.transaction.on_commit", side_effect=lambda fn: fn()):
            with patch("product.signals.add_product") as mock_task:
                handle_product_save(sender=None, instance=instance, created=True)

        mock_task.assert_called_once_with(55)
        mock_task.delay.assert_not_called()

    def test_post_delete_does_not_enqueue_celery_task(self):
        instance = SimpleNamespace(pk=12)
        with patch("product.signals.transaction.on_commit", side_effect=lambda fn: fn()):
            handle_product_delete(sender=None, instance=instance)

    def test_add_product_task_handles_missing_product(self):
        mock_qs = MagicMock()
        mock_qs.first.return_value = None
        with patch("product.tasks.Product.objects.filter", return_value=mock_qs):
            self.assertFalse(add_product(12345))

    def test_remove_product_task_delegates_to_engine(self):
        with patch("product.tasks.Engine.remove_product", return_value=True) as mock_remove:
            self.assertTrue(remove_product(7))
        mock_remove.assert_called_once_with(7)


class SerializerAndViewTests(SimpleTestCase):
    def test_serializer_excludes_embedding(self):
        self.assertNotIn("embedding", ProductSerializer().fields)

    def test_semantic_search_validates_query_params(self):
        factory = APIRequestFactory()
        view = HelpMeToSearch.as_view()

        resp_bad_k = view(factory.get("/api/help-me-to-serach", {"keyword": "phone", "k": "0"}))
        self.assertEqual(resp_bad_k.status_code, 400)

        resp_bad_price = view(factory.get("/api/help-me-to-serach", {"keyword": "phone", "min_price": "abc"}))
        self.assertEqual(resp_bad_price.status_code, 400)

        resp_empty = view(factory.get("/api/help-me-to-serach", {"keyword": "   "}))
        self.assertEqual(resp_empty.status_code, 200)
        self.assertEqual(resp_empty.data, {"data": []})
