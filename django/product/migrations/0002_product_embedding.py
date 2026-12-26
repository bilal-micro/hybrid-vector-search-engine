from django.db import migrations
from pgvector.django import HnswIndex, VectorExtension, VectorField


class Migration(migrations.Migration):

    dependencies = [
        ('product', '0001_initial'),
    ]

    operations = [
        VectorExtension(),
        migrations.AddField(
            model_name='product',
            name='embedding',
            field=VectorField(blank=True, dimensions=384, null=True),
        ),
        migrations.AddIndex(
            model_name='product',
            index=HnswIndex(
                name='product_embedding_hnsw_idx',
                fields=['embedding'],
                m=16,
                ef_construction=64,
                opclasses=['vector_cosine_ops'],
            ),
        ),
    ]
