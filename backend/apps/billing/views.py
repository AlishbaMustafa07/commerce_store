from datetime import timedelta

from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.audit import services as audit
from apps.workspaces.models import Role
from apps.workspaces.permissions import WorkspaceRolePermission

from . import services
from .models import Invoice, Plan, SupportGrant

OWNER = {Role.OWNER}
BILLING_READERS = {Role.OWNER, Role.ADMIN}


class BillingView(APIView):
    """The plan screen. Any member can see the plan and usage; money matters are for Owner and Admin."""
    permission_classes = [WorkspaceRolePermission]
    write_roles = OWNER
    allow_when_ended = True  # an ended workspace must still be able to choose a plan

    @staticmethod
    def plan_data(p):
        return {"code": p.code, "name": p.name, "price_monthly": str(p.price_monthly), "price_yearly": str(p.price_yearly), "currency": p.currency,
                "max_channels": p.max_channels, "max_skus": p.max_skus, "max_users": p.max_users, "ai_requests": p.ai_requests}

    def get(self, request):
        ws = request.workspace
        sub = services.subscription_of(ws)
        return Response({
            "subscription": None if sub is None else {
                "plan": self.plan_data(sub.plan), "interval": sub.interval, "status": sub.status, "trial_ends_at": sub.trial_ends_at,
                "period_end": sub.period_end, "cancel_at_period_end": sub.cancel_at_period_end, "delete_after": sub.delete_after},
            "limits": services.limits(ws), "usage": services.usage(ws), "read_only": services.is_read_only(ws),
            "plans": [self.plan_data(p) for p in Plan.objects.filter(public=True)],
        })

    def post(self, request):
        """Choose or change the plan: {plan, interval}."""
        plan = Plan.objects.filter(code=request.data.get("plan")).first()
        if plan is None:
            raise ValidationError({"plan": "Choose a plan."})
        sub = services.subscribe(request.workspace, plan, request.data.get("interval", "monthly"))
        audit.log(request.user, request.workspace, "billing.subscribe", after={"plan": plan.code, "interval": sub.interval})
        return self.get(request)


class CancelView(APIView):
    permission_classes = [WorkspaceRolePermission]
    write_roles = OWNER

    def post(self, request):
        """Cancel at the end of the paid period (or end of the trial). {"undo": true} keeps the plan."""
        undo = request.data.get("undo") is True
        services.cancel(request.workspace, undo=undo)
        audit.log(request.user, request.workspace, "billing.cancel_undo" if undo else "billing.cancel")
        return Response({"cancel_at_period_end": not undo})


class InvoiceView(APIView):
    permission_classes = [WorkspaceRolePermission]
    allow_when_ended = True

    def get(self, request):
        if request.membership.role not in BILLING_READERS:
            raise PermissionDenied("Only an Owner or Admin can see invoices.")
        qs = Invoice.objects.filter(workspace=request.workspace)[:100]
        return Response([{"id": i.pk, "number": i.number, "description": i.description, "amount": str(i.amount), "currency": i.currency,
                          "status": i.status, "issued_at": i.issued_at, "paid_at": i.paid_at} for i in qs])


class SupportAccessView(APIView):
    """AD-5: the Owner lets platform support look into this workspace for a few hours. Support can only view, and every
    request they make is written to the audit log."""
    permission_classes = [WorkspaceRolePermission]
    write_roles = OWNER

    @staticmethod
    def state(ws):
        g = services.active_grant(ws)
        return {"active": g is not None, "expires_at": g.expires_at if g else None}

    def get(self, request):
        return Response(self.state(request.workspace))

    def post(self, request):
        hours = request.data.get("hours", 24)
        if isinstance(hours, bool) or not isinstance(hours, int) or not 1 <= hours <= 72:
            raise ValidationError({"hours": "Choose 1 to 72 hours."})
        SupportGrant.objects.create(workspace=request.workspace, granted_by=request.user, expires_at=timezone.now() + timedelta(hours=hours))
        audit.log(request.user, request.workspace, "support.grant", after={"hours": hours})
        return Response(self.state(request.workspace), status=201)

    def delete(self, request):
        SupportGrant.objects.filter(workspace=request.workspace, revoked_at__isnull=True).update(revoked_at=timezone.now())
        audit.log(request.user, request.workspace, "support.revoke")
        return Response(self.state(request.workspace))
