from django.db import models

from apps.workspaces.models import Workspace


class AIUsage(models.Model):
    """AI-7: what a workspace has used this month, counted against its plan."""
    workspace = models.ForeignKey(Workspace, on_delete=models.CASCADE, related_name="ai_usage")
    month = models.CharField(max_length=7)  # 2026-12
    requests = models.PositiveIntegerField(default=0)
    input_tokens = models.PositiveBigIntegerField(default=0)
    output_tokens = models.PositiveBigIntegerField(default=0)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["workspace", "month"], name="uniq_ai_usage_month")]
