from rest_framework import serializers

from .models import Product, Variant


class VariantSerializer(serializers.ModelSerializer):
    class Meta:
        model = Variant
        fields = ["id", "product", "sku", "gtin", "options", "cost", "weight", "dimensions"]

    def validate_product(self, product):
        if product.workspace_id != self.context["request"].workspace.id:
            raise serializers.ValidationError("Product not in this workspace.")
        return product


class ProductSerializer(serializers.ModelSerializer):
    variants = VariantSerializer(many=True, read_only=True)

    class Meta:
        model = Product
        fields = ["id", "title", "description", "bullets", "brand", "images", "attributes", "tags", "variants", "created_at"]
