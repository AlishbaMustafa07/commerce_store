from rest_framework import serializers

from apps.catalog.models import Variant

from .models import StockLevel, StockMovement


class StockLevelSerializer(serializers.ModelSerializer):
    variant_id = serializers.IntegerField(read_only=True)
    sku = serializers.CharField(source="variant.sku", read_only=True)
    title = serializers.CharField(source="variant.product.title", read_only=True)
    available = serializers.IntegerField(read_only=True)

    class Meta:
        model = StockLevel
        fields = ["variant_id", "sku", "title", "on_hand", "reserved", "available"]


class MovementSerializer(serializers.ModelSerializer):
    sku = serializers.CharField(source="variant.sku", read_only=True)
    user_email = serializers.EmailField(source="user.email", read_only=True, default=None)

    class Meta:
        model = StockMovement
        fields = ["id", "sku", "change", "reason", "source", "user_email", "order", "created_at"]


class AdjustSerializer(serializers.Serializer):
    variant = serializers.IntegerField()
    change = serializers.IntegerField()
    reason = serializers.CharField(max_length=100, default="manual adjustment")

    def validate_change(self, v):
        if v == 0 or abs(v) > 1_000_000:
            raise serializers.ValidationError("Enter a change that is not zero.")
        return v
