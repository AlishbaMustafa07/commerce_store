from django.conf import settings
from django.db import models

from apps.workspaces.models import Workspace


class Plan(models.Model):
    """AD-1/AD-2. Prices and limits are data, so they can be changed without a release."""
    code = models.SlugField(unique=True)
    name = models.CharField(max_length=60)
    price_monthly = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    price_yearly = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    currency = models.CharField(max_length=3, default="USD")
    max_channels = models.PositiveIntegerField()
    max_skus = models.PositiveIntegerField()
    max_users = models.PositiveIntegerField()
    ai_requests = models.PositiveIntegerField()  # per month
    public = models.BooleanField(default=True)  # shown to customers; the free trial plan is not
    sort = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["sort", "id"]

    def __str__(self):
        return self.name

    def price(self, interval):
        return self.price_yearly if interval == "yearly" else self.price_monthly


class Subscription(models.Model):
    class Status(models.TextChoices):
        TRIALING = "trialing"
        ACTIVE = "active"
        PAST_DUE = "past_due"
        ENDED = "ended"  # read-only; data is kept until delete_after (AD-3)

    workspace = models.OneToOneField(Workspace, on_delete=models.CASCADE, related_name="subscription")
    plan = models.ForeignKey(Plan, on_delete=models.PROTECT)
    interval = models.CharField(max_length=10, default="monthly")
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.TRIALING)
    trial_ends_at = models.DateTimeField(null=True, blank=True)
    period_start = models.DateTimeField(null=True, blank=True)
    period_end = models.DateTimeField(null=True, blank=True)
    cancel_at_period_end = models.BooleanField(default=False)
    ended_at = models.DateTimeField(null=True, blank=True)
    delete_after = models.DateTimeField(null=True, blank=True)
    stripe_customer_id = models.CharField(max_length=64, blank=True)
    stripe_subscription_id = models.CharField(max_length=64, blank=True)  # set once the customer pays by card through Stripe
    created_at = models.DateTimeField(auto_now_add=True)


class Invoice(models.Model):
    class Status(models.TextChoices):
        OPEN = "open"
        PAID = "paid"
        VOID = "void"

    workspace = models.ForeignKey(Workspace, on_delete=models.CASCADE, related_name="invoices")
    number = models.CharField(max_length=30, unique=True)
    description = models.CharField(max_length=200)
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    currency = models.CharField(max_length=3, default="USD")
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.OPEN)
    period_start = models.DateTimeField(null=True, blank=True)
    period_end = models.DateTimeField(null=True, blank=True)
    issued_at = models.DateTimeField(auto_now_add=True)
    paid_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-id"]


class SupportGrant(models.Model):
    """AD-5: the customer lets platform support into the workspace for a limited time."""
    workspace = models.ForeignKey(Workspace, on_delete=models.CASCADE, related_name="support_grants")
    granted_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()
    revoked_at = models.DateTimeField(null=True, blank=True)


class DeletionRecord(models.Model):
    """AD-3: what was deleted and when. Kept after the workspace is gone."""
    workspace_id = models.PositiveBigIntegerField()
    name = models.CharField(max_length=200)
    plan_code = models.CharField(max_length=50, blank=True)
    reason = models.CharField(max_length=100)
    deleted_at = models.DateTimeField(auto_now_add=True)
