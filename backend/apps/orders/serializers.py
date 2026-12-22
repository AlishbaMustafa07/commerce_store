from rest_framework import serializers

from .models import Order, OrderLine, Shipment


class LineSerializer(serializers.ModelSerializer):
    class Meta:
        model = OrderLine
        fields = ["id", "sku", "quantity", "price", "tax"]


class ShipmentSerializer(serializers.ModelSerializer):
    class Meta:
        model = Shipment
        fields = ["id", "carrier", "tracking", "sent_at"]


class OrderSerializer(serializers.ModelSerializer):
    channel = serializers.CharField(source="channel_account.channel", read_only=True)
    account_name = serializers.CharField(source="channel_account.name", read_only=True)
    lines = LineSerializer(many=True, read_only=True)
    shipments = ShipmentSerializer(many=True, read_only=True)

    class Meta:
        model = Order
        fields = ["id", "channel", "account_name", "channel_order_id", "number", "status", "ordered_at",
                  "ship_by", "total", "currency", "lines", "shipments"]


class TrackingSerializer(serializers.Serializer):
    carrier = serializers.CharField(max_length=50)
    tracking = serializers.CharField(max_length=100)
