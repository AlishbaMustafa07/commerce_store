from django.db import models

from apps.workspaces.models import Workspace


class Notification(models.Model):
    workspace = models.ForeignKey(Workspace, on_delete=models.CASCADE, related_name="notifications")
    kind = models.CharField(max_length=50)  # oversold, sync_failed, reconnect_needed, ...
    message = models.TextField()
    dedupe_key = models.CharField(max_length=200, blank=True)
    count = models.PositiveIntegerField(default=1)  # repeated errors are grouped into one alert (NO-2)
    read = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated_at"]
