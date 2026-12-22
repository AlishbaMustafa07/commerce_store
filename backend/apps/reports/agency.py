"""AG-2: one board ranking every client workspace by how much attention it needs."""
from datetime import timedelta

from django.conf import settings
from django.utils import timezone
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.billing.models import Subscription
from apps.catalog.models import Product
from apps.channels.models import ChannelAccount, ConnectionStatus
from apps.listings.models import Approval
from apps.orders.models import Order, OrderStatus
from apps.workspaces.models import Membership
from sync.models import SyncJob

RANK = {"critical": 0, "attention": 1, "setup": 2, "healthy": 3}


def health(ws, now=None):
    now = now or timezone.now()
    critical, attention = [], []
    accounts = list(ChannelAccount.objects.filter(workspace=ws))
    broken = [a for a in accounts if a.status == ConnectionStatus.NEEDS_ATTENTION]
    if broken:
        critical.append(f"{len(broken)} channel(s) need to be reconnected")
    oversold = Order.objects.filter(workspace=ws, status=OrderStatus.OVERSOLD).count()
    if oversold:
        critical.append(f"{oversold} oversold order(s)")
    sub = Subscription.objects.filter(workspace=ws).first()
    if sub and sub.status in (Subscription.Status.ENDED, Subscription.Status.PAST_DUE):
        critical.append("The plan has ended" if sub.status == Subscription.Status.ENDED else "A payment is overdue")
    stale = Approval.objects.filter(workspace=ws, status=Approval.Status.PENDING, requested_at__lte=now - timedelta(hours=settings.APPROVAL_ALERT_HOURS)).count()
    if stale:
        attention.append(f"{stale} approval(s) waiting more than {settings.APPROVAL_ALERT_HOURS} hours")
    failed = SyncJob.objects.filter(channel_account__workspace=ws, status=SyncJob.Status.FAILED, updated_at__gte=now - timedelta(hours=24)).count()
    if failed:
        attention.append(f"{failed} failed sync job(s) in the last day")
    late = Order.objects.filter(workspace=ws, status__in=[OrderStatus.NEW, OrderStatus.ACCEPTED], ship_by__lt=now).count()
    if late:
        attention.append(f"{late} order(s) past their ship-by date")
    if sub and sub.status == Subscription.Status.TRIALING and sub.trial_ends_at and sub.trial_ends_at <= now + timedelta(days=3):
        attention.append("The free trial ends within 3 days")
    connected = [a for a in accounts if a.status == ConnectionStatus.CONNECTED]
    setup = []
    if not connected:
        setup.append("No channel connected yet")
    if not Product.objects.filter(workspace=ws).exists():
        setup.append("No products yet")
    level = "critical" if critical else "attention" if attention else "setup" if setup else "healthy"
    reasons = {"critical": critical, "attention": attention, "setup": setup, "healthy": []}[level]
    return {"level": level, "reasons": reasons + (attention if level == "critical" else [])}


class AgencyClients(APIView):
    """Every workspace the user belongs to, worst first. A client's data is only ever shown to its own members (AG-1)."""

    def get(self, request):
        rows = []
        for m in Membership.objects.filter(user=request.user).select_related("workspace"):
            h = health(m.workspace)
            rows.append({"id": m.workspace_id, "name": m.workspace.name, "role": m.role, "level": h["level"], "reasons": h["reasons"],
                         "channels": ChannelAccount.objects.filter(workspace=m.workspace).count(),
                         "pending_approvals": Approval.objects.filter(workspace=m.workspace, status=Approval.Status.PENDING).count()})
        rows.sort(key=lambda r: (RANK[r["level"]], r["name"].lower()))
        return Response({"clients": rows, "summary": {k: sum(1 for r in rows if r["level"] == k) for k in RANK}})
