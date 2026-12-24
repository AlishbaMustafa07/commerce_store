"""Card payments through Stripe Checkout. We never see or store card numbers: the customer pays on Stripe's page and
Stripe tells us (by a signed webhook) what happened. The plan only changes when that signed message arrives."""
import json
import logging
from datetime import datetime, timezone as dt_tz
from decimal import Decimal

import stripe
from django.conf import settings
from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import APIException, ValidationError

from . import services
from .models import Invoice, Plan, Subscription

log = logging.getLogger(__name__)
MIN_TRIAL_LEFT_HOURS = 49  # Stripe's Checkout only accepts a trial end that is at least 48 hours away


class StripeUnavailable(APIException):
    status_code = 503
    default_detail = "Card payments are not available right now. Please try again later."


def enabled():
    return bool(settings.STRIPE_SECRET_KEY)


def _stripe():
    stripe.api_key = settings.STRIPE_SECRET_KEY
    return stripe


def _cents(amount):
    return int((Decimal(amount) * 100).quantize(Decimal(1)))


def is_managed(sub):
    """True once Stripe bills this subscription. Our own renewal job leaves such subscriptions alone."""
    return bool(sub and sub.stripe_subscription_id)


def create_checkout(workspace, user, plan, interval):
    if not enabled():
        raise StripeUnavailable()
    if interval not in services.INTERVAL_DAYS:
        raise ValidationError({"interval": "Use monthly or yearly."})
    if not plan.public:
        raise ValidationError({"plan": "This plan cannot be chosen."})
    over = services.over_limits(workspace, plan)
    if over:
        raise ValidationError({"plan": "This plan is too small for what you use now: " + "; ".join(over) + ". Remove some first."})
    price = plan.price(interval)
    if price <= 0:
        raise ValidationError({"plan": "This plan has no price set."})
    sub = services.subscription_of(workspace)
    meta = {"workspace": str(workspace.pk), "plan": plan.code, "interval": interval}
    data = {"metadata": meta}
    if sub and sub.status == Subscription.Status.TRIALING and sub.trial_ends_at:
        left = (sub.trial_ends_at - timezone.now()).total_seconds() / 3600
        if left >= MIN_TRIAL_LEFT_HOURS:
            data["trial_end"] = int(sub.trial_ends_at.timestamp())  # the card is charged when the free trial ends, not before
    params = {
        "mode": "subscription", "client_reference_id": str(workspace.pk), "metadata": meta, "subscription_data": data,
        "line_items": [{"quantity": 1, "price_data": {
            "currency": plan.currency.lower(), "unit_amount": _cents(price),
            "recurring": {"interval": "year" if interval == "yearly" else "month"},
            "product_data": {"name": f"{plan.name} plan ({interval})"}}}],
        "success_url": f"{settings.FRONTEND_URL}/settings?billing=success",
        "cancel_url": f"{settings.FRONTEND_URL}/settings?billing=cancelled",
    }
    if sub and sub.stripe_customer_id:
        params["customer"] = sub.stripe_customer_id
    else:
        params["customer_email"] = user.email
    try:
        session = _stripe().checkout.Session.create(**params)
    except stripe.StripeError:
        log.exception("Stripe checkout could not be created for workspace %s", workspace.pk)
        raise StripeUnavailable()
    return session["url"]


def create_portal(workspace):
    sub = services.subscription_of(workspace)
    if not enabled():
        raise StripeUnavailable()
    if sub is None or not sub.stripe_customer_id:
        raise ValidationError("There is no card on file yet. Choose a plan first.")
    try:
        session = _stripe().billing_portal.Session.create(customer=sub.stripe_customer_id, return_url=f"{settings.FRONTEND_URL}/settings")
    except stripe.StripeError:
        log.exception("Stripe portal could not be created for workspace %s", workspace.pk)
        raise StripeUnavailable()
    return session["url"]


def set_cancel(sub, cancel):
    """Tell Stripe to stop (or keep) billing at the end of the paid period."""
    try:
        _stripe().Subscription.modify(sub.stripe_subscription_id, cancel_at_period_end=bool(cancel))
    except stripe.StripeError:
        log.exception("Stripe cancel failed for subscription %s", sub.pk)
        raise StripeUnavailable()


# ---------------- webhook ----------------
def parse_event(payload, signature):
    """Verifies Stripe's signature (and that the message is recent), then returns it as plain data. Anything else raises ValueError."""
    try:
        stripe.Webhook.construct_event(payload, signature, settings.STRIPE_WEBHOOK_SECRET)
        return json.loads(payload)
    except (ValueError, stripe.SignatureVerificationError):
        raise ValueError("bad signature")


def _ts(value):
    return datetime.fromtimestamp(int(value), tz=dt_tz.utc) if value else None


def _sub_for(stripe_sub_id=None, customer_id=None):
    qs = Subscription.objects.select_related("workspace", "plan")
    if stripe_sub_id and (s := qs.filter(stripe_subscription_id=stripe_sub_id).first()):
        return s
    return qs.filter(stripe_customer_id=customer_id).first() if customer_id else None


@transaction.atomic
def on_checkout_completed(session):
    from apps.workspaces.models import Workspace
    meta = session.get("metadata") or {}
    ws = Workspace.objects.filter(pk=meta.get("workspace") or session.get("client_reference_id")).first()
    plan = Plan.objects.filter(code=meta.get("plan")).first()
    if ws is None or plan is None or meta.get("interval") not in services.INTERVAL_DAYS:
        log.error("Stripe checkout %s has no usable workspace/plan", session.get("id"))
        return
    sub = services.subscription_of(ws)
    old_id = sub.stripe_subscription_id if sub else ""
    new_id = session.get("subscription") or ""
    now = timezone.now()
    if sub is None:
        sub = Subscription(workspace=ws, plan=plan)
    trialing = sub.status == Subscription.Status.TRIALING and sub.trial_ends_at and sub.trial_ends_at > now
    sub.plan, sub.interval = plan, meta["interval"]
    sub.cancel_at_period_end, sub.ended_at, sub.delete_after = False, None, None
    sub.stripe_customer_id, sub.stripe_subscription_id = session.get("customer") or sub.stripe_customer_id, new_id
    if not trialing:  # a trial keeps running; the first charge arrives with invoice.paid when it ends
        sub.status = Subscription.Status.ACTIVE
        sub.trial_ends_at = None
    sub.save()
    ws.plan = plan.code
    ws.save(update_fields=["plan"])
    if old_id and old_id != new_id:  # changed plan: stop the previous subscription so the customer is not billed twice
        try:
            _stripe().Subscription.cancel(old_id)
        except stripe.StripeError:
            log.exception("Could not cancel the previous Stripe subscription %s", old_id)


@transaction.atomic
def on_invoice_paid(inv):
    sub = _sub_for(inv.get("subscription"), inv.get("customer"))
    if sub is None:
        return
    line = ((inv.get("lines") or {}).get("data") or [{}])[0]
    period = line.get("period") or {}
    start, end = _ts(period.get("start")), _ts(period.get("end"))
    number = inv.get("number") or inv.get("id")
    amount = Decimal(inv.get("amount_paid") or 0) / 100
    if amount > 0:
        Invoice.objects.get_or_create(number=number, defaults={
            "workspace": sub.workspace, "description": f"{sub.plan.name} plan, {sub.interval}", "amount": amount,
            "currency": (inv.get("currency") or "usd").upper(), "status": Invoice.Status.PAID, "period_start": start, "period_end": end,
            "paid_at": timezone.now()})
    if end and amount > 0:
        sub.period_start, sub.period_end = start, end
        sub.status, sub.trial_ends_at = Subscription.Status.ACTIVE, None
        sub.save(update_fields=["period_start", "period_end", "status", "trial_ends_at"])


def on_payment_failed(inv):
    from apps.notifications.services import notify
    sub = _sub_for(inv.get("subscription"), inv.get("customer"))
    if sub is None or sub.status == Subscription.Status.ENDED:
        return
    sub.status = Subscription.Status.PAST_DUE
    sub.save(update_fields=["status"])
    notify(sub.workspace, "payment_failed", "Your card payment did not go through. Update your card in Billing to keep your plan.",
           dedupe_key=f"payment-failed:{sub.pk}")


def on_subscription_updated(obj):
    sub = _sub_for(obj.get("id"), obj.get("customer"))
    if sub is None:
        return
    flag = bool(obj.get("cancel_at_period_end"))
    if sub.cancel_at_period_end != flag:
        sub.cancel_at_period_end = flag
        sub.save(update_fields=["cancel_at_period_end"])


def on_subscription_deleted(obj):
    sub = _sub_for(obj.get("id"), obj.get("customer"))
    if sub is None or sub.stripe_subscription_id != obj.get("id"):
        return  # an old subscription we replaced on purpose
    if sub.status != Subscription.Status.ENDED:
        services.end_subscription(sub, "cancelled")


HANDLERS = {
    "checkout.session.completed": on_checkout_completed,
    "invoice.paid": on_invoice_paid,
    "invoice.payment_failed": on_payment_failed,
    "customer.subscription.updated": on_subscription_updated,
    "customer.subscription.deleted": on_subscription_deleted,
}


def handle_event(event):
    handler = HANDLERS.get(event["type"])
    if handler is not None:
        handler(event["data"]["object"])
        return True
    return False
