from django.db import transaction
from rest_framework import serializers

from apps.catalog.models import Product, Variant
from apps.channels.models import ChannelAccount

from .models import Listing, ListingVariant

CONTENT_KEYS = {"title", "description", "category_id", "condition", "aspects", "images", "option_aspects"}


class ListingVariantSerializer(serializers.ModelSerializer):
    sku = serializers.CharField(source="variant.sku", read_only=True)
    options = serializers.JSONField(source="variant.options", read_only=True)

    class Meta:
        model = ListingVariant
        fields = ["id", "variant", "sku", "options", "price", "quantity_sent", "external_id"]
        read_only_fields = ["id", "sku", "options", "quantity_sent", "external_id"]


class ListingSerializer(serializers.ModelSerializer):
    variants = ListingVariantSerializer(many=True)
    channel = serializers.CharField(source="channel_account.channel", read_only=True)

    class Meta:
        model = Listing
        fields = ["id", "product", "channel_account", "channel", "status", "content", "price", "errors", "variants", "created_at"]
        read_only_fields = ["id", "status", "errors", "created_at"]

    def validate_content(self, value):
        if not isinstance(value, dict):
            raise serializers.ValidationError("Content must be an object.")
        extra = set(value) - CONTENT_KEYS
        if extra:  # group_key and the eBay listing ID are ours to set, not the browser's
            raise serializers.ValidationError(f"Unknown fields: {', '.join(sorted(extra))}.")
        aspects = value.get("aspects", {})
        if not isinstance(aspects, dict) or not all(isinstance(k, str) for k in aspects):
            raise serializers.ValidationError("Item specifics must be a name → values object.")
        return value

    def validate(self, attrs):
        ws = self.context["request"].workspace
        product = attrs.get("product") or (self.instance.product if self.instance else None)
        account = attrs.get("channel_account") or (self.instance.channel_account if self.instance else None)
        if product is None or product.workspace_id != ws.id:
            raise serializers.ValidationError({"product": "Product not in this workspace."})
        if account is None or account.workspace_id != ws.id:
            raise serializers.ValidationError({"channel_account": "Channel not in this workspace."})
        if self.instance and (product != self.instance.product or account != self.instance.channel_account):
            raise serializers.ValidationError("A listing cannot move to another product or channel.")
        if account.channel != "ebay":
            raise serializers.ValidationError({"channel_account": "Creating listings is available for eBay so far."})
        for item in attrs.get("variants", []):
            if item["variant"].product_id != product.id or item["variant"].workspace_id != ws.id:
                raise serializers.ValidationError({"variants": "A variant does not belong to this product."})
        return attrs

    @transaction.atomic
    def create(self, validated):
        items = validated.pop("variants", [])
        if Listing.objects.filter(product=validated["product"], channel_account=validated["channel_account"]).exists():
            raise serializers.ValidationError("This product already has a listing on this channel.")
        listing = Listing.objects.create(**validated)
        self._set_variants(listing, items)
        return listing

    @transaction.atomic
    def update(self, listing, validated):
        items = validated.pop("variants", None)
        for k, v in validated.items():
            setattr(listing, k, v)
        listing.save()
        if items is not None:
            self._set_variants(listing, items)
        return listing

    @staticmethod
    def _set_variants(listing, items):
        keep = []
        for it in items:
            v = it["variant"]
            lv, _ = ListingVariant.objects.update_or_create(
                listing=listing, variant=v, defaults={"price": it.get("price"), "channel_sku": v.sku})
            keep.append(lv.pk)
        # A variant already on eBay is not silently dropped: ending the listing is a separate, deliberate step.
        listing.variants.exclude(pk__in=keep).filter(external_id="").delete()
