from django.db import transaction
from rest_framework import filters, mixins, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from apps.catalog.models import Variant
from apps.workspaces.mixins import WorkspaceScopedMixin

from .models import StockLevel, StockMovement
from .serializers import AdjustSerializer, MovementSerializer, StockLevelSerializer
from .services import InsufficientStock, adjust_stock


class StockViewSet(WorkspaceScopedMixin, mixins.ListModelMixin, viewsets.GenericViewSet):
    queryset = StockLevel.objects.select_related("variant__product").order_by("variant__sku")
    serializer_class = StockLevelSerializer
    filter_backends = [filters.SearchFilter]
    search_fields = ["variant__sku", "variant__product__title"]

    @action(detail=False, methods=["post"])
    def adjust(self, request):
        """Change the count by hand. The new count is sent to every linked channel."""
        ser = AdjustSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        d = ser.validated_data
        variant = Variant.objects.filter(workspace=request.workspace, pk=d["variant"]).first()
        if not variant:
            raise ValidationError({"variant": "Unknown variant."})
        try:
            adjust_stock(variant, d["change"], d["reason"], source="manual", user=request.user, allow_negative=False)
        except InsufficientStock:
            raise ValidationError({"change": "That would make the count negative."})
        level = StockLevel.objects.select_related("variant__product").get(variant=variant)
        return Response(StockLevelSerializer(level).data)

    @action(detail=False, methods=["get"])
    def movements(self, request):
        qs = StockMovement.objects.filter(workspace=request.workspace).select_related("variant", "user")
        if request.query_params.get("sku"):
            qs = qs.filter(variant__sku=request.query_params["sku"])
        page = self.paginate_queryset(qs)
        return self.get_paginated_response(MovementSerializer(page, many=True).data)
