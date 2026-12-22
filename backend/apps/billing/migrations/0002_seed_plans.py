from datetime import timedelta

from django.db import migrations
from django.utils import timezone

# Starting plans. The prices are placeholders: change them in the admin before real customers pay.
PLANS = [
    # code, name, monthly, yearly, channels, skus, users, ai per month, public, sort
    ("trial", "Free trial", 0, 0, 5, 500, 5, 30, False, 0),
    ("starter", "Starter", 19, 190, 2, 500, 2, 100, True, 1),
    ("growth", "Growth", 49, 490, 5, 5000, 5, 1500, True, 2),
    ("pro", "Pro", 99, 990, 15, 50000, 15, 5000, True, 3),
    ("agency", "Agency", 249, 2490, 50, 100000, 50, 20000, True, 4),
]


def seed(apps, schema_editor):
    Plan = apps.get_model("billing", "Plan")
    Subscription = apps.get_model("billing", "Subscription")
    Workspace = apps.get_model("workspaces", "Workspace")
    for code, name, m, y, ch, sku, users, ai, public, sort in PLANS:
        Plan.objects.update_or_create(code=code, defaults=dict(
            name=name, price_monthly=m, price_yearly=y, max_channels=ch, max_skus=sku, max_users=users,
            ai_requests=ai, public=public, sort=sort))
    trial = Plan.objects.get(code="trial")
    for ws in Workspace.objects.filter(subscription__isnull=True):
        Subscription.objects.create(workspace=ws, plan=trial, status="trialing", trial_ends_at=timezone.now() + timedelta(days=14))


class Migration(migrations.Migration):
    dependencies = [("billing", "0001_initial"), ("workspaces", "0001_initial")]
    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
