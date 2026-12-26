import csv
import logging
from pathlib import Path

from django.conf import settings
from django.db.models import Q
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from product.servicess.engine import Engine

from .models import Product
from .serializers import ProductSerializer

logger = logging.getLogger(__name__)


def _parse_positive_int(raw: str | None, default: int, name: str) -> tuple[int | None, Response | None]:
    if raw is None or raw == "":
        return default, None
    try:
        value = int(raw)
    except ValueError:
        return None, Response(
            {"detail": f"Invalid integer value for '{name}'."},
            status=status.HTTP_400_BAD_REQUEST,
        )
    if value < 1:
        return None, Response(
            {"detail": f"Parameter '{name}' must be >= 1."},
            status=status.HTTP_400_BAD_REQUEST,
        )
    return value, None


def _parse_float_param(raw: str | None, name: str) -> tuple[float | None, Response | None]:
    if raw is None or raw == "":
        return None, None
    try:
        return float(raw), None
    except ValueError:
        return None, Response(
            {"detail": f"Invalid numeric value for '{name}'."},
            status=status.HTTP_400_BAD_REQUEST,
        )


class ProductListCreateAPIView(APIView):
    def get(self, request):
        products = Product.objects.all()
        serializer = ProductSerializer(products, many=True)
        return Response({'data': serializer.data})

    def post(self, request):
        serializer = ProductSerializer(data=request.data)
        if serializer.is_valid():
            serializer.save()
            return Response({'data': serializer.data}, status=status.HTTP_201_CREATED)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


class ProductDetailAPIView(APIView):
    def get_object(self, pk):
        try:
            return Product.objects.get(pk=pk)
        except Product.DoesNotExist:
            return None

    def get(self, request, pk):
        product = self.get_object(pk)
        if not product:
            return Response({'detail': 'Product not found'}, status=status.HTTP_404_NOT_FOUND)
        serializer = ProductSerializer(product)
        return Response({'data': serializer.data})

    def put(self, request, pk):
        product = self.get_object(pk)
        if not product:
            return Response({'detail': 'Product not found'}, status=status.HTTP_404_NOT_FOUND)
        serializer = ProductSerializer(product, data=request.data, partial=True)
        if serializer.is_valid():
            serializer.save()
            return Response({'data': serializer.data})
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

    def delete(self, request, pk):
        product = self.get_object(pk)
        if not product:
            return Response({'detail': 'Product not found'}, status=status.HTTP_404_NOT_FOUND)
        product.delete()
        return Response({'detail': 'Product deleted'}, status=status.HTTP_204_NO_CONTENT)


class HelpMeToSearch(APIView):
    def get(self, request):
        keywords = request.GET.get('keyword')
        if not keywords or not keywords.strip():
            return Response({'data': []})

        k_number, err = _parse_positive_int(request.GET.get('k'), 5, 'k')
        if err:
            return err

        min_price, err = _parse_float_param(request.GET.get('min_price'), 'min_price')
        if err:
            return err

        max_price, err = _parse_float_param(request.GET.get('max_price'), 'max_price')
        if err:
            return err

        # Single transactional pgvector query combines cosine ranking with price filters.
        ranked_products = Engine.search_queryset(
            keywords.strip(),
            k=k_number,
            min_price=min_price,
            max_price=max_price,
        )
        if not ranked_products:
            return Response({'data': []})

        serializer = ProductSerializer(ranked_products, many=True)
        return Response({'data': serializer.data})


class NormalSearch(APIView):
    def get(self, request):
        keywords = request.GET.get('keyword')
        if not keywords or not keywords.strip():
            return Response({'data': []})

        k_number, err = _parse_positive_int(request.GET.get('k'), 5, 'k')
        if err:
            return err

        min_price, err = _parse_float_param(request.GET.get('min_price'), 'min_price')
        if err:
            return err

        max_price, err = _parse_float_param(request.GET.get('max_price'), 'max_price')
        if err:
            return err

        term = keywords.strip()
        filters = Q(title__icontains=term) | Q(category__icontains=term) | Q(brand__icontains=term)
        if min_price is not None:
            filters &= Q(price__gte=min_price)
        if max_price is not None:
            filters &= Q(price__lte=max_price)

        products = Product.objects.filter(filters)[:k_number]
        serializer = ProductSerializer(products, many=True)
        return Response({'data': serializer.data})


class LoadDB(APIView):
    def get(self, request):
        if Product.objects.exists():
            return Response({'data': 'Database already populated'})

        csv_path = Path(getattr(settings, 'PRODUCTS_CSV_PATH', 'products_20k_mixed.csv'))
        if not csv_path.exists():
            return Response(
                {'detail': f'Seed CSV not found at {csv_path.name}'},
                status=status.HTTP_404_NOT_FOUND,
            )

        batch: list[Product] = []
        with csv_path.open('r', encoding='utf-8') as f:
            reader = csv.reader(f)
            next(reader, None)  # Skip header
            for row in reader:
                if len(row) < 5:
                    continue
                try:
                    price = float(row[4])
                except ValueError:
                    price = 0.0
                batch.append(
                    Product(
                        title=row[1][:100],
                        category=row[2][:100],
                        brand=row[3][:100],
                        price=price,
                    )
                )

        # bulk_create avoids firing N synchronous embedding signals during seed.
        Product.objects.bulk_create(batch, batch_size=1000)
        logger.info("Loaded %d products from %s", len(batch), csv_path)
        return Response({'data': 'Database loaded successfully', 'loaded': len(batch)})
