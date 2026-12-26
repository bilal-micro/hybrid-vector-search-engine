import logging

from django.conf import settings
from django.db import transaction
from django.db.models.signals import post_delete, post_save
from django.dispatch import receiver

from .models import Product
from .tasks import add_product

logger = logging.getLogger(__name__)

_EMBEDDED_FIELDS = frozenset({"title", "category", "brand"})


@receiver(post_save, sender=Product)
def handle_product_save(sender, instance, created, update_fields=None, **kwargs):
    if not created and update_fields is not None:
        if not (set(update_fields) & _EMBEDDED_FIELDS):
            return

    product_id = instance.pk
    action = "created" if created else "updated"

    def _enqueue_vector_sync():
        try:
            logger.info("Product %s id=%s title=%s", action, product_id, instance.title)
            if getattr(settings, "ENABLE_ASYNC_VECTOR_SYNC", True):
                add_product.delay(product_id)
            else:
                add_product(product_id)
        except Exception:
            logger.exception("Vector sync dispatch failed for product id=%s", product_id)

    transaction.on_commit(_enqueue_vector_sync)


@receiver(post_delete, sender=Product)
def handle_product_delete(sender, instance, **kwargs):
    product_id = instance.pk

    def _log_delete():
        # Product.embedding lives on the deleted PostgreSQL row, so deletion is atomic.
        logger.info("Product and embedding deleted id=%s", product_id)

    transaction.on_commit(_log_delete)
