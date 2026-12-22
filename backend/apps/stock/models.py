from django.conf import settings
from django.db import models

from apps.catalog.models import Variant
from apps.workspaces.models import Workspace


class StockLevel(models.Model):
    workspace = models.ForeignKey(Workspace, on_delete=models.CASCADE)
    variant = models.OneToOneField(Variant, on_delete=models.CASCADE, related_name="stock")
    on_hand = models.IntegerField(default=0)
    reserved = models.IntegerField(default=0)

    @property
    def available(self):
        return max(self.on_hand - self.reserved, 0)


class StockMovement(models.Model):
    workspace = models.ForeignKey(Workspace, on_delete=models.CASCADE)
    variant = models.ForeignKey(Variant, on_delete=models.CASCADE, related_name="movements")
    change = models.IntegerField()
    reason = models.CharField(max_length=100)
    source = models.CharField(max_length=50, blank=True)  # channel name, or "manual"
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    order = models.ForeignKey("orders.Order", null=True, blank=True, on_delete=models.SET_NULL, related_name="movements")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-id"]
