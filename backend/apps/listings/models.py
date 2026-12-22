from django.db import models

from apps.catalog.models import Product, Variant
from apps.channels.models import ChannelAccount
from apps.workspaces.models import Workspace


class ListingStatus(models.TextChoices):
    DRAFT = "draft", "Draft"
    AWAITING_APPROVAL = "awaiting_approval", "Awaiting approval"
    PUBLISHING = "publishing", "Publishing"
    IN_REVIEW = "in_review", "In review"
    LIVE = "live", "Live"
    ERROR = "error", "Error"
    ENDED = "ended", "Ended"


class Listing(models.Model):
    """One master product as it exists on one channel account."""
    workspace = models.ForeignKey(Workspace, on_delete=models.CASCADE, related_name="listings")
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="listings")
    channel_account = models.ForeignKey(ChannelAccount, on_delete=models.CASCADE, related_name="listings")
    external_id = models.CharField(max_length=255, blank=True)  # channel's product ID
    status = models.CharField(max_length=20, choices=ListingStatus.choices, default=ListingStatus.DRAFT)
    content = models.JSONField(default=dict, blank=True)  # channel-specific title, description, attributes
    price = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    errors = models.JSONField(default=list, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["channel_account", "external_id"],
                condition=~models.Q(external_id=""),
                name="uniq_listing_per_channel_product",
            )
        ]


class ListingVariant(models.Model):
    listing = models.ForeignKey(Listing, on_delete=models.CASCADE, related_name="variants")
    variant = models.ForeignKey(Variant, on_delete=models.CASCADE, related_name="listing_variants")
    channel_sku = models.CharField(max_length=100, blank=True)
    external_id = models.CharField(max_length=255, blank=True)  # variation / variant ID on the channel
    inventory_item_id = models.CharField(max_length=255, blank=True)  # Shopify inventory item
    price = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    quantity_sent = models.IntegerField(null=True, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["listing", "variant"], name="uniq_variant_per_listing")]
