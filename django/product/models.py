from django.conf import settings
from django.db import models
from pgvector.django import HnswIndex, VectorField


class Product(models.Model):
    title = models.CharField(max_length=100, verbose_name='العنوان')
    category = models.CharField(max_length=100, verbose_name='الصنف')
    brand = models.CharField(max_length=100, verbose_name='الصنف')

    price = models.FloatField(default=0.0, blank=True, null=True, verbose_name='السعر')  # unit _ price
    embedding = VectorField(
        dimensions=getattr(settings, 'EMBEDDING_DIMENSIONS', 384),
        blank=True,
        null=True,
    )

    created_at = models.DateTimeField(auto_now=True, verbose_name='تاريخ الانشاء')

    class Meta:
        indexes = [
            HnswIndex(
                name='product_embedding_hnsw_idx',
                fields=['embedding'],
                m=16,
                ef_construction=64,
                opclasses=['vector_cosine_ops'],
            ),
        ]
