from django.db import models
from django.utils import timezone

from apps.catalog.models import Variant
from apps.channels.models import ChannelAccount
from apps.workspaces.models import Workspace


class OrderStatus(models.TextChoices):
    NEW = "new"
    ACCEPTED = "accepted"
    SHIPPED = "shipped"
    CANCELLED = "cancelled"
    RETURNED = "returned"
    REFUNDED = "refunded"
    OVERSOLD = "oversold"


class Order(models.Model):
    workspace = models.ForeignKey(Workspace, on_delete=models.CASCADE)
    channel_account = models.ForeignKey(ChannelAccount, on_delete=models.CASCADE, related_name="orders")
    channel_order_id = models.CharField(max_length=100)
    number = models.CharField(max_length=50, blank=True)  # the number the buyer sees
    status = models.CharField(max_length=20, choices=OrderStatus.choices, default=OrderStatus.NEW)
    ordered_at = models.DateTimeField(null=True, blank=True)
    ship_by = models.DateTimeField(null=True, blank=True)
    total = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    currency = models.CharField(max_length=3, default="USD")
    # Actual costs for profit reports (RP-2). Empty fees means the channel has not given the final figure yet (RP-3).
    fees_total = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    shipping_cost = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    refund_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [  # OR-2: an order is never imported twice
            models.UniqueConstraint(fields=["channel_account", "channel_order_id"], name="uniq_order_per_account")
        ]
        ordering = ["-ordered_at", "-id"]


class OrderLine(models.Model):
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name="lines")
    variant = models.ForeignKey(Variant, on_delete=models.SET_NULL, null=True, blank=True)
    sku = models.CharField(max_length=100, blank=True)
    external_id = models.CharField(max_length=100, blank=True)
    quantity = models.PositiveIntegerField(default=1)
    price = models.DecimalField(max_digits=12, decimal_places=2)
    fees = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    tax = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    stock_applied = models.BooleanField(default=False)  # stock was reduced for this line
    restored = models.BooleanField(default=False)  # and given back after a cancellation


class Shipment(models.Model):
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name="shipments")
    carrier = models.CharField(max_length=50)
    tracking = models.CharField(max_length=100)
    sent_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(default=timezone.now)
