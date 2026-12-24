"""Plans, trials, invoices, limits and data retention (AD-1 to AD-3).

Payments: this build creates and tracks invoices but does not take card payments. A payment provider (for example
Stripe) can be connected later by marking invoices paid from its webhook (see mark_paid)."""
from datetime import timedelta
from decimal import ROUND_HALF_UP, Decimal

from django.conf import settings
from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import APIException, ValidationError

from .models import DeletionRecord, Invoice, Plan, Subscription, SupportGrant

CENT = Decimal("0.01")
INTERVAL_DAYS = {"monthly": 30, "yearly": 365}
LIMIT_LABELS = {"channels": "connected channels", "skus": "SKUs", "users": "users"}


class PlanLimitReached(APIException):
    status_code = 402
    default_detail = "Your plan's limit is reached."
    default_code = "plan_limit"


class WorkspaceEnded(APIException):
    status_code = 402
    default_detail = "This workspace's plan has ended, so it is read-only. Choose a plan to continue."
    default_code = "plan_ended"


def start_trial(workspace):
    sub = Subscription.objects.filter(workspace=workspace).first()
    if sub:
        return sub
    plan = Plan.objects.filter(code="trial").first()
    if plan is None:
        return None
    sub = Subscription.objects.create(workspace=workspace, plan=plan, status=Subscription.Status.TRIALING,
                                      trial_ends_at=timezone.now() + timedelta(days=settings.TRIAL_DAYS))
    return sub


def subscription_of(workspace):
    return Subscription.objects.filter(workspace=workspace).select_related("plan").first()


def plan_of(workspace):
    sub = subscription_of(workspace)
    return sub.plan if sub else Plan.objects.filter(code=workspace.plan).first() or Plan.objects.filter(code="trial").first()


def limits(workspace):
    p = plan_of(workspace)
    if p is None:  # plans are not set up yet: never block the customer
        return {"channels": 10**6, "skus": 10**9, "users": 10**6, "ai_requests": settings.AI_FALLBACK_LIMIT}
    return {"channels": p.max_channels, "skus": p.max_skus, "users": p.max_users, "ai_requests": p.ai_requests}


def _count(workspace, key):
    from apps.ai.models import AIUsage
    from apps.ai.services import month_key
    from apps.catalog.models import Variant
    from apps.channels.models import ChannelAccount, ConnectionStatus
    from apps.workspaces.models import Membership
    if key == "channels":
        return ChannelAccount.objects.filter(workspace=workspace).exclude(status=ConnectionStatus.DISCONNECTED).count()
    if key == "skus":
        return Variant.objects.filter(workspace=workspace).count()
    if key == "users":
        return Membership.objects.filter(workspace=workspace).count()
    row = AIUsage.objects.filter(workspace=workspace, month=month_key()).first()
    return row.requests if row else 0


def usage(workspace):
    return {k: _count(workspace, k) for k in ("channels", "skus", "users", "ai_requests")}


def check_limit(workspace, key, adding=1):
    """AD-2: refuse to go over the plan. key is channels, skus or users."""
    lim = limits(workspace)[key]
    if _count(workspace, key) + adding > lim:
        raise PlanLimitReached(f"Your plan allows {lim} {LIMIT_LABELS[key]}. Upgrade your plan to add more.")


def is_read_only(workspace):
    return Subscription.objects.filter(workspace=workspace, status=Subscription.Status.ENDED).exists()


def _next_number():
    n = Invoice.objects.count() + 1
    while Invoice.objects.filter(number=f"INV-{n:06d}").exists():
        n += 1
    return f"INV-{n:06d}"


def issue_invoice(sub, amount, description, start=None, end=None):
    amount = Decimal(amount).quantize(CENT, rounding=ROUND_HALF_UP)
    if amount <= 0:
        return None
    return Invoice.objects.create(workspace=sub.workspace, number=_next_number(), description=description, amount=amount,
                                  currency=sub.plan.currency, period_start=start, period_end=end)


def mark_paid(invoice):
    invoice.status, invoice.paid_at = Invoice.Status.PAID, timezone.now()
    invoice.save(update_fields=["status", "paid_at"])
    sub = subscription_of(invoice.workspace)
    if sub and sub.status == Subscription.Status.PAST_DUE and not Invoice.objects.filter(workspace=invoice.workspace, status=Invoice.Status.OPEN).exists():
        sub.status = Subscription.Status.ACTIVE
        sub.save(update_fields=["status"])


def over_limits(workspace, plan):
    """What the workspace uses beyond a plan's limits (empty = it fits)."""
    u = usage(workspace)
    caps = {"channels": plan.max_channels, "skus": plan.max_skus, "users": plan.max_users}
    return [f"{u[k]} {LIMIT_LABELS[k]} (plan allows {caps[k]})" for k in caps if u[k] > caps[k]]


@transaction.atomic
def subscribe(workspace, plan, interval):
    """Start or change a paid plan. Takes effect now. A trial or ended workspace starts a new period and is invoiced in
    full; a change inside a paid period is charged pro rata for any price increase."""
    if interval not in INTERVAL_DAYS:
        raise ValidationError({"interval": "Use monthly or yearly."})
    if not plan.public:
        raise ValidationError({"plan": "This plan cannot be chosen."})
    sub = Subscription.objects.select_for_update().filter(workspace=workspace).first()
    over = over_limits(workspace, plan)
    if over:
        raise ValidationError({"plan": "This plan is too small for what you use now: " + "; ".join(over) + ". Remove some first."})
    now = timezone.now()
    new_period = sub is None or sub.status in (Subscription.Status.TRIALING, Subscription.Status.ENDED) or sub.interval != interval
    if sub is None:
        sub = Subscription(workspace=workspace, plan=plan)
    old_plan, old_interval, old_end, old_start = sub.plan, sub.interval, sub.period_end, sub.period_start
    prorate = None
    if not new_period and old_end and old_start and old_end > now:
        left = Decimal((old_end - now).total_seconds()) / Decimal((old_end - old_start).total_seconds())
        prorate = (plan.price(interval) - old_plan.price(old_interval)) * left
    sub.plan, sub.interval = plan, interval
    sub.status = Subscription.Status.ACTIVE
    sub.cancel_at_period_end, sub.ended_at, sub.delete_after, sub.trial_ends_at = False, None, None, None
    if new_period:
        sub.period_start, sub.period_end = now, now + timedelta(days=INTERVAL_DAYS[interval])
    sub.save()
    workspace.plan = plan.code
    workspace.save(update_fields=["plan"])
    if new_period:
        issue_invoice(sub, plan.price(interval), f"{plan.name} plan, {interval}", sub.period_start, sub.period_end)
    elif prorate and prorate > 0:
        issue_invoice(sub, prorate, f"Change to {plan.name}, charged for the rest of this period", now, sub.period_end)
    return sub


def cancel(workspace, undo=False):
    sub = subscription_of(workspace)
    if sub is None or sub.status == Subscription.Status.ENDED:
        raise ValidationError("There is no plan to cancel.")
    if sub.stripe_subscription_id:  # the card payment lives at Stripe, so stop it there too
        from . import stripe_service
        stripe_service.set_cancel(sub, not undo)
    sub.cancel_at_period_end = not undo
    sub.save(update_fields=["cancel_at_period_end"])
    return sub


def end_subscription(sub, reason):
    from apps.notifications.services import notify
    now = timezone.now()
    sub.status, sub.ended_at, sub.cancel_at_period_end = Subscription.Status.ENDED, now, False
    sub.delete_after = now + timedelta(days=settings.DATA_RETENTION_DAYS)
    sub.save(update_fields=["status", "ended_at", "delete_after", "cancel_at_period_end"])
    notify(sub.workspace, "plan_ended", f"Your plan has ended. Your data is kept until {sub.delete_after:%d %b %Y}; choose a plan before then to keep it.",
           dedupe_key=f"plan-ended:{sub.pk}")


def run_billing(now=None):
    """Daily: end finished trials, renew or end paid periods, chase unpaid invoices, warn before trials end."""
    from apps.notifications.services import notify
    now = now or timezone.now()
    stats = {"ended": 0, "renewed": 0, "past_due": 0}
    for sub in Subscription.objects.filter(status=Subscription.Status.TRIALING, trial_ends_at__lte=now).select_related("workspace", "plan"):
        if sub.stripe_subscription_id and sub.trial_ends_at > now - timedelta(days=2):
            continue  # Stripe charges the card when the trial ends; give its payment message time to arrive
        end_subscription(sub, "trial_over")
        stats["ended"] += 1
    for sub in Subscription.objects.filter(status=Subscription.Status.TRIALING, trial_ends_at__gt=now, trial_ends_at__lte=now + timedelta(days=3)).select_related("workspace"):
        notify(sub.workspace, "trial_ending", f"Your free trial ends on {sub.trial_ends_at:%d %b %Y}. Choose a plan to keep your data.", dedupe_key=f"trial-ending:{sub.pk}")
    for sub in Subscription.objects.filter(status__in=[Subscription.Status.ACTIVE, Subscription.Status.PAST_DUE], period_end__lte=now).select_related("workspace", "plan"):
        if sub.stripe_subscription_id:  # Stripe bills this one and tells us; only react if its message never arrived
            if sub.status == Subscription.Status.ACTIVE and sub.period_end <= now - timedelta(days=settings.INVOICE_GRACE_DAYS):
                sub.status = Subscription.Status.PAST_DUE
                sub.save(update_fields=["status"])
                notify(sub.workspace, "payment_overdue", "We have not received your latest card payment. Check your card in Billing.", dedupe_key=f"stripe-late:{sub.pk}")
                stats["past_due"] += 1
            continue
        if sub.cancel_at_period_end:
            end_subscription(sub, "cancelled")
            stats["ended"] += 1
            continue
        if sub.status == Subscription.Status.PAST_DUE:
            continue  # waiting for the open invoice
        sub.period_start, sub.period_end = sub.period_end, sub.period_end + timedelta(days=INTERVAL_DAYS[sub.interval])
        sub.save(update_fields=["period_start", "period_end"])
        issue_invoice(sub, sub.plan.price(sub.interval), f"{sub.plan.name} plan, {sub.interval}", sub.period_start, sub.period_end)
        stats["renewed"] += 1
    overdue = timedelta(days=settings.INVOICE_GRACE_DAYS)
    for inv in Invoice.objects.filter(status=Invoice.Status.OPEN, issued_at__lte=now - overdue):
        sub = subscription_of(inv.workspace)
        if sub and sub.status == Subscription.Status.ACTIVE:
            sub.status = Subscription.Status.PAST_DUE
            sub.save(update_fields=["status"])
            notify(sub.workspace, "payment_overdue", f"Invoice {inv.number} is unpaid. Pay it to keep your plan.", dedupe_key=f"overdue:{inv.pk}")
            stats["past_due"] += 1
        elif sub and sub.status == Subscription.Status.PAST_DUE and inv.issued_at <= now - overdue * 2:
            end_subscription(sub, "unpaid")
            stats["ended"] += 1
    return stats


def purge_expired(now=None):
    """AD-3: delete workspaces whose retention period is over, and record that it happened."""
    now = now or timezone.now()
    deleted = 0
    for sub in Subscription.objects.filter(status=Subscription.Status.ENDED, delete_after__lte=now).select_related("workspace", "plan"):
        ws = sub.workspace
        DeletionRecord.objects.create(workspace_id=ws.pk, name=ws.name, plan_code=sub.plan.code, reason="retention_expired")
        ws.delete()
        deleted += 1
    return deleted


# ---------- support access (AD-5) ----------
def active_grant(workspace):
    return SupportGrant.objects.filter(workspace=workspace, revoked_at__isnull=True, expires_at__gt=timezone.now()).order_by("-expires_at").first()
