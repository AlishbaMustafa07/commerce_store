"""AD-4: the platform staff panel. Only users with is_staff can use it; customers never can."""
from django.db.models import Count
from django.utils import timezone
from rest_framework.pagination import PageNumberPagination
from rest_framework.permissions import BasePermission
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.audit import services as audit
from apps.channels.models import ChannelAccount, ConnectionStatus
from apps.workspaces.models import Membership, Role, Workspace
from sync.models import SyncJob

from . import services
from .models import Invoice, SupportGrant


class IsPlatformStaff(BasePermission):
    def has_permission(self, request, view):
        return bool(request.user and request.user.is_authenticated and request.user.is_staff and request.user.is_active)


class StaffView(APIView):
    permission_classes = [IsPlatformStaff]

    def page(self, request, qs, rows):
        paginator = PageNumberPagination()
        paginator.page_size = 50
        page = paginator.paginate_queryset(qs, request, view=self)
        return paginator.get_paginated_response(rows(page))


class CustomersView(StaffView):
    def get(self, request):
        qs = Workspace.objects.select_related("subscription__plan").annotate(
            n_channels=Count("channel_accounts", distinct=True), n_members=Count("memberships", distinct=True)).order_by("-id")
        q = request.query_params.get("q")
        if q:
            qs = qs.filter(name__icontains=q) | qs.filter(memberships__user__email__icontains=q)
            qs = qs.distinct()
        bad = {r["workspace"]: r["n"] for r in ChannelAccount.objects.exclude(status=ConnectionStatus.CONNECTED).values("workspace").annotate(n=Count("id"))}
        owners = {m.workspace_id: m.user.email for m in Membership.objects.filter(role=Role.OWNER).select_related("user")}
        grants = set(SupportGrant.objects.filter(revoked_at__isnull=True, expires_at__gt=timezone.now()).values_list("workspace", flat=True))

        def rows(page):
            out = []
            for w in page:
                sub = getattr(w, "subscription", None)
                out.append({"id": w.pk, "name": w.name, "owner": owners.get(w.pk), "plan": sub.plan.name if sub else w.plan,
                            "status": sub.status if sub else None, "trial_ends_at": sub.trial_ends_at if sub else None,
                            "period_end": sub.period_end if sub else None, "channels": w.n_channels, "members": w.n_members,
                            "connection_problems": bad.get(w.pk, 0), "support_access": w.pk in grants, "created_at": w.created_at})
            return out
        return self.page(request, qs, rows)


class FailedJobsView(StaffView):
    def get(self, request):
        qs = SyncJob.objects.filter(status=SyncJob.Status.FAILED).select_related("channel_account__workspace").order_by("-updated_at")
        return self.page(request, qs, lambda page: [{
            "id": j.pk, "type": j.type, "channel": j.channel_account.channel, "workspace": j.channel_account.workspace.name,
            "workspace_id": j.channel_account.workspace_id, "attempts": j.attempts, "error": j.last_error[:300], "updated_at": j.updated_at} for j in page])


class ConnectionsView(StaffView):
    def get(self, request):
        qs = ChannelAccount.objects.exclude(status=ConnectionStatus.CONNECTED).select_related("workspace").order_by("workspace_id")
        return self.page(request, qs, lambda page: [{
            "id": a.pk, "channel": a.channel, "name": a.name, "status": a.status, "error": a.last_error[:300],
            "last_sync": a.last_sync, "workspace": a.workspace.name, "workspace_id": a.workspace_id} for a in page])


class SupportGrantsView(StaffView):
    """Workspaces that have let support in right now. To look inside one, send its ID in the X-Workspace header."""
    def get(self, request):
        grants = SupportGrant.objects.filter(revoked_at__isnull=True, expires_at__gt=timezone.now()).select_related("workspace").order_by("expires_at")
        return Response([{"workspace_id": g.workspace_id, "workspace": g.workspace.name, "expires_at": g.expires_at} for g in grants])


class MarkPaidView(StaffView):
    """Until card payments are connected, staff record a payment received by other means."""
    def post(self, request, pk):
        invoice = Invoice.objects.filter(pk=pk, status=Invoice.Status.OPEN).first()
        if invoice is None:
            return Response({"detail": "No open invoice with this ID."}, status=404)
        services.mark_paid(invoice)
        audit.log(request.user, invoice.workspace, "billing.mark_paid", invoice)
        return Response({"id": invoice.pk, "status": invoice.status})
