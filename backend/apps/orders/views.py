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
    def costs(self, request, pk=None):
        """RP-2/RP-3: enter the real channel fees, shipping cost and refund once they are known."""
        from decimal import Decimal, InvalidOperation
        order = self.get_object()
        changed = []
        for field in ("fees_total", "shipping_cost", "refund_amount"):
            if field not in request.data:
                continue
            raw = request.data[field]
            try:
                value = None if raw in (None, "") and field == "fees_total" else Decimal(str(raw))
            except InvalidOperation:
                raise ValidationError({field: "Enter a number."})
            if value is not None and (not value.is_finite() or value < 0 or value >= Decimal(10) ** 10):
                raise ValidationError({field: "Enter an amount of zero or more."})
            setattr(order, field, value)
            changed.append(field)
        if not changed:
            raise ValidationError("Send fees_total, shipping_cost or refund_amount.")
        order.save(update_fields=changed)
        return Response({k: str(getattr(order, k)) if getattr(order, k) is not None else None for k in ("fees_total", "shipping_cost", "refund_amount")})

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
