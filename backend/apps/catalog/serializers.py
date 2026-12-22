from rest_framework import serializers

from .models import ImportJob, Product, Variant
from .services import set_tags


class VariantSerializer(serializers.ModelSerializer):
    class Meta:
        model = Variant
        fields = ["id", "product", "sku", "gtin", "options", "cost", "price", "weight", "dimensions"]

    def validate_product(self, product):
        if product.workspace_id != self.context["request"].workspace.id:
            raise serializers.ValidationError("Product not in this workspace.")
        return product

    def validate_gtin(self, value):
        if value and (not value.isdigit() or len(value) not in (8, 12, 13, 14)):
            raise serializers.ValidationError("GTIN must be 8, 12, 13 or 14 digits.")
        return value

    def validate(self, attrs):
        ws = self.context["request"].workspace
        sku = attrs.get("sku", getattr(self.instance, "sku", None))
        dup = Variant.objects.filter(workspace=ws, sku=sku)
        if self.instance:
            dup = dup.exclude(pk=self.instance.pk)
        if dup.exists():
            raise serializers.ValidationError({"sku": "This SKU already exists in the workspace."})
        return attrs


class TagNamesField(serializers.Field):
    def to_representation(self, value):
        return sorted(t.name for t in value.all())

    def to_internal_value(self, data):
        if not isinstance(data, list) or not all(isinstance(x, str) for x in data):
            raise serializers.ValidationError("Tags must be a list of text values.")
        return data


class ProductSerializer(serializers.ModelSerializer):
    variants = VariantSerializer(many=True, read_only=True)
    tags = TagNamesField(required=False)

    class Meta:
        model = Product
        fields = ["id", "title", "description", "bullets", "brand", "images", "attributes", "tags", "variants", "created_at"]

    def create(self, validated_data):
        tags = validated_data.pop("tags", None)
        product = super().create(validated_data)
        if tags is not None:
            set_tags(product, tags)
        return product

    def update(self, instance, validated_data):
        tags = validated_data.pop("tags", None)
        product = super().update(instance, validated_data)
        if tags is not None:
            set_tags(product, tags)
        return product


class BulkSerializer(serializers.Serializer):
    ids = serializers.ListField(child=serializers.IntegerField(), allow_empty=False, max_length=5000)
    action = serializers.ChoiceField(choices=["add_tags", "remove_tags", "set_brand", "delete"])
    value = serializers.JSONField(required=False)


class ImportJobSerializer(serializers.ModelSerializer):
    class Meta:
        model = ImportJob
        fields = ["id", "kind", "status", "total", "processed", "succeeded", "failed", "error", "created_at", "finished_at"]


class ImportJobDetailSerializer(ImportJobSerializer):
    class Meta(ImportJobSerializer.Meta):
        fields = ImportJobSerializer.Meta.fields + ["results"]
