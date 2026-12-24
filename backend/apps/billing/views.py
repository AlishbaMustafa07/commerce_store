from datetime import timedelta

from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.audit import services as audit
from apps.workspaces.models import Role
from apps.workspaces.permissions import WorkspaceRolePermission

from . import services
from . import stripe_service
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
            "card_payments": stripe_service.enabled(), "card_on_file": bool(sub and sub.stripe_customer_id),
        })

    def post(self, request):
        """Choose or change the plan: {plan, interval}. With card payments on, a plan is chosen through /billing/checkout/ instead."""
        if stripe_service.enabled():
            raise ValidationError("Choose your plan with the Subscribe button so your card can be charged.")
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


class CheckoutView(APIView):
    """Starts a card payment: returns the address of Stripe's payment page. The plan changes only when Stripe confirms payment."""
    permission_classes = [WorkspaceRolePermission]
    write_roles = OWNER
    allow_when_ended = True

    def post(self, request):
        plan = Plan.objects.filter(code=request.data.get("plan"), public=True).first()
        if plan is None:
            raise ValidationError({"plan": "Choose a plan."})
        url = stripe_service.create_checkout(request.workspace, request.user, plan, request.data.get("interval", "monthly"))
        audit.log(request.user, request.workspace, "billing.checkout_started", after={"plan": plan.code, "interval": request.data.get("interval", "monthly")})
        return Response({"url": url})


class PortalView(APIView):
    """Stripe's page where the customer updates their card or reads their invoices."""
    permission_classes = [WorkspaceRolePermission]
    write_roles = OWNER
    allow_when_ended = True

    def post(self, request):
        return Response({"url": stripe_service.create_portal(request.workspace)})


class StripeWebhook(APIView):
    """Stripe tells us about payments here. Public, but every message must carry a valid signature."""
    authentication_classes = []
    permission_classes = []
    throttle_classes = []

    def post(self, request):
        if not stripe_service.enabled():
            return Response(status=404)
        try:
            event = stripe_service.parse_event(request.body, request.headers.get("Stripe-Signature", ""))
        except ValueError:
            return Response({"detail": "Invalid signature."}, status=400)
        stripe_service.handle_event(event)
        return Response({"received": True})


class PublicPlans(APIView):
    """The pricing page: plan names, prices and limits, for visitors who have not signed up. Nothing private in it."""
    authentication_classes = []
    permission_classes = []

    def get(self, request):
        from django.conf import settings
        return Response({"trial_days": settings.TRIAL_DAYS, "plans": [BillingView.plan_data(p) for p in Plan.objects.filter(public=True)]})
