from django.db import models


class SyncJob(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending"
        RUNNING = "running"
        RETRYING = "retrying"
        DONE = "done"
        FAILED = "failed"
        SKIPPED = "skipped"

    channel_account = models.ForeignKey("channels.ChannelAccount", on_delete=models.CASCADE, related_name="sync_jobs")
    type = models.CharField(max_length=30)  # update_stock, update_price, publish, import_orders, ...
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    idempotency_key = models.CharField(max_length=200, unique=True)  # a repeat never creates a second job
    payload = models.JSONField(default=dict, blank=True)
    attempts = models.PositiveIntegerField(default=0)
    last_error = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
