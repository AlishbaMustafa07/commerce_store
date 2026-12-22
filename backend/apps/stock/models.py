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
    source = models.CharField(max_length=50, blank=True)  # channel / user
    created_at = models.DateTimeField(auto_now_add=True)
