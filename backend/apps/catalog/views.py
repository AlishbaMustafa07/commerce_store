from rest_framework import filters, viewsets

from apps.workspaces.mixins import WorkspaceScopedMixin

from .models import Product, Variant
from .serializers import ProductSerializer, VariantSerializer


class ProductViewSet(WorkspaceScopedMixin, viewsets.ModelViewSet):
    queryset = Product.objects.prefetch_related("variants")
    serializer_class = ProductSerializer
    filter_backends = [filters.SearchFilter]
    search_fields = ["title", "brand", "variants__sku", "variants__gtin"]


class VariantViewSet(WorkspaceScopedMixin, viewsets.ModelViewSet):
    queryset = Variant.objects.all()
    serializer_class = VariantSerializer
