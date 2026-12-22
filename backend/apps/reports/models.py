from django.db import models

from apps.workspaces.models import Workspace


class FxRate(models.Model):
    """RP-5: how much one unit of a currency is worth in the workspace currency. Entered by the seller."""
    workspace = models.ForeignKey(Workspace, on_delete=models.CASCADE, related_name="fx_rates")
    currency = models.CharField(max_length=3)
    rate = models.DecimalField(max_digits=14, decimal_places=6)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["workspace", "currency"], name="uniq_fx_per_currency")]
