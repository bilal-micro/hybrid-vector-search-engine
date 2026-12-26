import logging

from core.celery import app
from product.models import Product
from product.servicess.engine import Engine

logger = logging.getLogger(__name__)


@app.task
def setup_engine():
    Engine.train()
    return 0


@app.task(
    bind=True,
    autoretry_for=(Exception,),
    retry_backoff=True,
    max_retries=3,
)
def add_product(self, product_id: int) -> bool:
    product = Product.objects.filter(pk=product_id).first()
    if product is None:
        logger.info("Skipping embedding task: product id=%s no longer exists.", product_id)
        return False
    return Engine.add_new_product(product)


@app.task
def remove_product(product_id: int) -> bool:
    return Engine.remove_product(product_id)
