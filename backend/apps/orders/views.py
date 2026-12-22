from django.db import transaction
from rest_framework import mixins, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from apps.channels.models import ConnectionStatus
from apps.workspaces.mixins import WorkspaceScopedMixin

from .models import Order, OrderStatus, Shipment
from .serializers import OrderSerializer, ShipmentSerializer, TrackingSerializer


class OrderViewSet(WorkspaceScopedMixin, mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    """OR-1: one list for every channel."""
    queryset = Order.objects.select_related("channel_account").prefetch_related("lines", "shipments")
    serializer_class = OrderSerializer

    def get_queryset(self):
        qs = super().get_queryset()
        p = self.request.query_params
        if p.get("status"):
            qs = qs.filter(status=p["status"])
        if p.get("channel"):
            qs = qs.filter(channel_account__channel=p["channel"])
        if p.get("q"):
            qs = qs.filter(number__icontains=p["q"]) | qs.filter(channel_order_id__icontains=p["q"])
        return qs

    @action(detail=True, methods=["post"])
    def tracking(self, request, pk=None):
        """OR-4: add carrier and tracking, and send it to the channel."""
        from sync.engine import enqueue

        order = self.get_object()
        ser = TrackingSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        if order.status in (OrderStatus.CANCELLED, OrderStatus.REFUNDED):
            raise ValidationError("This order is cancelled or refunded.")
        if order.channel_account.status != ConnectionStatus.CONNECTED:
            raise ValidationError("Reconnect this channel first.")
        shipment = Shipment.objects.create(order=order, **ser.validated_data)
        enqueue(order.channel_account, "send_tracking", f"tracking:{shipment.pk}", {
            "shipment_id": shipment.pk, "external_order_id": order.channel_order_id,
            "carrier": shipment.carrier, "tracking": shipment.tracking,
        })
        return Response(ShipmentSerializer(shipment).data, status=201)
