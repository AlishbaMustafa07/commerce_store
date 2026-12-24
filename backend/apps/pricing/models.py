from decimal import Decimal

from django.conf import settings
from django.db import models

from apps.catalog.models import Variant
from apps.channels.models import ChannelAccount
from apps.workspaces.models import Workspace


class Adjustment(models.TextChoices):
    NONE = "none", "Same as master price"
    FIXED = "fixed", "Add or subtract an amount"
    PERCENT = "percent", "Add or subtract a percentage"


class Rounding(models.TextChoices):
    NONE = "none", "No rounding"
    NINETY_NINE = "99", "End in .99"
    NINETY_FIVE = "95", "End in .95"
    WHOLE = "whole", "Nearest whole number"


class PriceRule(models.Model):
    """One rule per channel (variant empty) or per variant on a channel. PC-1, PC-2, PC-4."""
    workspace = models.ForeignKey(Workspace, on_delete=models.CASCADE, related_name="price_rules")
    channel_account = models.ForeignKey(ChannelAccount, on_delete=models.CASCADE, related_name="price_rules")
    variant = models.ForeignKey(Variant, null=True, blank=True, on_delete=models.CASCADE, related_name="price_rules")
    adjustment = models.CharField(max_length=10, choices=Adjustment.choices, default=Adjustment.NONE)
    adjustment_value = models.DecimalField(max_digits=10, decimal_places=2, default=0)  # may be negative
    rounding = models.CharField(max_length=10, choices=Rounding.choices, default=Rounding.NONE)
    # Minimum price: an explicit floor, and/or worked out from cost, channel fees and target margin.
    minimum = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    maximum = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    fee_percent = models.DecimalField(max_digits=5, decimal_places=2, default=0)
    fixed_fee = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    target_margin = models.DecimalField(max_digits=5, decimal_places=2, default=0)
    # Amazon repricer (PC-4 to PC-6)
    repricer_enabled = models.BooleanField(default=False)
    repricer_step = models.DecimalField(max_digits=8, decimal_places=2, default=Decimal("0.01"))
    ignore_sellers = models.JSONField(default=list, blank=True)
    ignore_amazon = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["channel_account", "variant"], name="uniq_rule_per_variant"),
            models.UniqueConstraint(fields=["channel_account"], condition=models.Q(variant__isnull=True), name="uniq_channel_default_rule"),
        ]


class PriceSource(models.TextChoices):
    MANUAL = "manual"
    RULE = "rule"
    REPRICER = "repricer"
    CSV = "csv"
    OVERRIDE = "override"  # an Owner or Admin chose a price below the minimum


class PriceChange(models.Model):
    """PC-7: every price change, with the reason."""
    workspace = models.ForeignKey(Workspace, on_delete=models.CASCADE, related_name="price_changes")
    channel_account = models.ForeignKey(ChannelAccount, on_delete=models.CASCADE, related_name="price_changes")
    variant = models.ForeignKey(Variant, on_delete=models.CASCADE, related_name="price_changes")
    listing_variant = models.ForeignKey("listings.ListingVariant", null=True, on_delete=models.SET_NULL, related_name="price_changes")
    old_price = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    new_price = models.DecimalField(max_digits=12, decimal_places=2)
    source = models.CharField(max_length=10, choices=PriceSource.choices)
    reason = models.CharField(max_length=300, blank=True)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [models.Index(fields=["workspace", "-created_at"])]
        ordering = ["-id"]


class RepricerSetting(models.Model):
    """PC-7: one switch that stops all repricing for the workspace."""
    workspace = models.OneToOneField(Workspace, on_delete=models.CASCADE, related_name="repricer")
    paused = models.BooleanField(default=False)
    paused_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    paused_at = models.DateTimeField(null=True, blank=True)


class BuyBoxState(models.Model):
    """Who holds the Buy Box on one of our Amazon offers, as of the last check. One row per offer, kept up to date."""
    class State(models.TextChoices):
        WON = "won", "We have the Buy Box"
        LOST = "lost", "Someone else has it"
        NONE = "none", "Nobody has it"

    workspace = models.ForeignKey(Workspace, on_delete=models.CASCADE, related_name="buybox_states")
    listing_variant = models.OneToOneField("listings.ListingVariant", on_delete=models.CASCADE, related_name="buybox")
    state = models.CharField(max_length=5, choices=State.choices)
    my_price = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)  # landed (price + shipping)
    box_price = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    lowest_price = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    offers = models.PositiveIntegerField(default=0)
    checked_at = models.DateTimeField()
    lost_since = models.DateTimeField(null=True, blank=True)
