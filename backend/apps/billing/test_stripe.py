import hashlib
import hmac
import json
import time
from datetime import timedelta

import pytest
import stripe
from django.utils import timezone

from apps.billing import services, stripe_service
from apps.billing.models import Invoice, Plan, Subscription
from apps.workspaces.models import Role

pytestmark = pytest.mark.django_db
SECRET = "whsec_test"


@pytest.fixture
def on(settings):
    settings.STRIPE_SECRET_KEY, settings.STRIPE_WEBHOOK_SECRET = "sk_test_x", SECRET


def signed(api, event, secret=SECRET, t=None):
    body = json.dumps(event)
    t = t or int(time.time())
    sig = hmac.new(secret.encode(), f"{t}.{body}".encode(), hashlib.sha256).hexdigest()
    return api.post("/api/v1/billing/stripe/webhook/", data=body, content_type="application/json", HTTP_STRIPE_SIGNATURE=f"t={t},v1={sig}")


def event(type_, obj):
    return {"id": "evt_1", "object": "event", "type": type_, "data": {"object": obj}}


def test_direct_plan_change_is_refused_when_card_payments_are_on(auth_client, on):
    api, ws = auth_client("o@x.com")
    r = api.post("/api/v1/billing/", {"plan": "starter", "interval": "monthly"}, format="json", HTTP_X_WORKSPACE=str(ws.pk))
    assert r.status_code == 400 and "Subscribe" in str(r.json())
    assert not Subscription.objects.filter(workspace=ws, plan__code="starter").exists()


def test_checkout_creates_a_stripe_session_with_the_right_amount(auth_client, on, monkeypatch):
    api, ws = auth_client("o@x.com")
    sent = {}
    monkeypatch.setattr(stripe.checkout.Session, "create", lambda **kw: sent.update(kw) or {"url": "https://checkout.stripe.test/s1"})
    r = api.post("/api/v1/billing/checkout/", {"plan": "growth", "interval": "yearly"}, format="json")
    assert r.status_code == 200 and r.json()["url"].startswith("https://checkout.stripe.test")
    item = sent["line_items"][0]["price_data"]
    assert item["unit_amount"] == int(Plan.objects.get(code="growth").price_yearly * 100) and item["recurring"] == {"interval": "year"}
    assert sent["metadata"]["workspace"] == str(ws.pk) and sent["customer_email"] == "o@x.com"
    assert sent["subscription_data"]["trial_end"]  # still in the free trial: charged when it ends
    assert api.post("/api/v1/billing/checkout/", {"plan": "nope"}, format="json").status_code == 400


def test_only_the_owner_can_start_a_payment(auth_client, on):
    _, ws = auth_client("o@x.com")
    mgr, _ = auth_client("m@x.com", Role.MANAGER, ws)
    assert mgr.post("/api/v1/billing/checkout/", {"plan": "starter"}, format="json").status_code == 403


def test_without_a_key_checkout_is_unavailable(auth_client, settings):
    settings.STRIPE_SECRET_KEY = ""
    api, _ = auth_client("o@x.com")
    assert api.post("/api/v1/billing/checkout/", {"plan": "starter"}, format="json").status_code == 503


def test_webhook_rejects_unsigned_and_wrongly_signed_messages(client, on):
    assert client.post("/api/v1/billing/stripe/webhook/", data="{}", content_type="application/json").status_code == 400
    assert signed(client, event("invoice.paid", {}), secret="wrong").status_code == 400
    assert signed(client, event("invoice.paid", {}), t=int(time.time()) - 3600).status_code == 400  # too old: replay


def test_payment_flow_activates_the_plan_records_the_invoice_once_and_handles_failure_and_cancel(auth_client, client, on, monkeypatch):
    _, ws = auth_client("o@x.com")
    sub = services.subscription_of(ws)
    Subscription.objects.filter(pk=sub.pk).update(status="ended", trial_ends_at=None)
    assert signed(client, event("checkout.session.completed", {
        "id": "cs_1", "customer": "cus_1", "subscription": "sub_1",
        "metadata": {"workspace": str(ws.pk), "plan": "growth", "interval": "monthly"}})).status_code == 200
    sub.refresh_from_db()
    assert sub.status == "active" and sub.plan.code == "growth" and sub.stripe_subscription_id == "sub_1"
    ws.refresh_from_db()
    assert ws.plan == "growth"

    start, end = int(time.time()), int(time.time()) + 30 * 86400
    paid = event("invoice.paid", {"id": "in_1", "number": "ABC-0001", "customer": "cus_1", "subscription": "sub_1", "amount_paid": 4900,
                                  "currency": "usd", "lines": {"data": [{"period": {"start": start, "end": end}}]}})
    for _ in range(2):  # Stripe may deliver twice
        assert signed(client, paid).status_code == 200
    assert Invoice.objects.filter(workspace=ws).count() == 1
    inv = Invoice.objects.get(workspace=ws)
    assert str(inv.amount) == "49.00" and inv.status == "paid"
    sub.refresh_from_db()
    assert int(sub.period_end.timestamp()) == end and sub.status == "active"

    signed(client, event("invoice.payment_failed", {"customer": "cus_1", "subscription": "sub_1"}))
    sub.refresh_from_db()
    assert sub.status == "past_due"
    signed(client, event("invoice.paid", {"id": "in_2", "number": "ABC-0002", "customer": "cus_1", "subscription": "sub_1", "amount_paid": 4900,
                                          "currency": "usd", "lines": {"data": [{"period": {"start": end, "end": end + 86400 * 30}}]}}))
    sub.refresh_from_db()
    assert sub.status == "active"

    signed(client, event("customer.subscription.updated", {"id": "sub_1", "customer": "cus_1", "cancel_at_period_end": True}))
    sub.refresh_from_db()
    assert sub.cancel_at_period_end
    signed(client, event("customer.subscription.deleted", {"id": "sub_1", "customer": "cus_1"}))
    sub.refresh_from_db()
    assert sub.status == "ended" and sub.delete_after


def test_replacing_a_plan_cancels_the_old_stripe_subscription_and_ignores_its_deletion(auth_client, client, on, monkeypatch):
    _, ws = auth_client("o@x.com")
    sub = services.subscription_of(ws)
    Subscription.objects.filter(pk=sub.pk).update(status="active", stripe_customer_id="cus_1", stripe_subscription_id="sub_old", trial_ends_at=None)
    cancelled = []
    monkeypatch.setattr(stripe.Subscription, "cancel", lambda sid, **kw: cancelled.append(sid))
    signed(client, event("checkout.session.completed", {"id": "cs_2", "customer": "cus_1", "subscription": "sub_new",
                                                        "metadata": {"workspace": str(ws.pk), "plan": "pro", "interval": "monthly"}}))
    assert cancelled == ["sub_old"]
    signed(client, event("customer.subscription.deleted", {"id": "sub_old", "customer": "cus_1"}))
    sub.refresh_from_db()
    assert sub.status == "active" and sub.plan.code == "pro"  # the old subscription ending must not end the new plan


def test_renewal_job_leaves_stripe_subscriptions_alone(auth_client, on):
    _, ws = auth_client("o@x.com")
    sub = services.subscription_of(ws)
    Subscription.objects.filter(pk=sub.pk).update(status="active", stripe_subscription_id="sub_1", period_end=timezone.now() - timedelta(days=1),
                                                  period_start=timezone.now() - timedelta(days=31), trial_ends_at=None)
    stats = services.run_billing()
    assert stats["renewed"] == 0 and not Invoice.objects.filter(workspace=ws).exists()
    Subscription.objects.filter(pk=sub.pk).update(period_end=timezone.now() - timedelta(days=30))
    services.run_billing()
    sub.refresh_from_db()
    assert sub.status == "past_due"  # Stripe's message never arrived


def test_cancel_goes_to_stripe_for_card_customers(auth_client, on, monkeypatch):
    api, ws = auth_client("o@x.com")
    sub = services.subscription_of(ws)
    Subscription.objects.filter(pk=sub.pk).update(status="active", stripe_subscription_id="sub_1", period_end=timezone.now() + timedelta(days=5))
    calls = []
    monkeypatch.setattr(stripe.Subscription, "modify", lambda sid, **kw: calls.append((sid, kw)))
    assert api.post("/api/v1/billing/cancel/", {}, format="json").status_code == 200
    assert calls == [("sub_1", {"cancel_at_period_end": True})]


def test_public_plans_need_no_login_and_show_no_private_plans(client):
    r = client.get("/api/v1/public/plans/")
    assert r.status_code == 200
    codes = [p["code"] for p in r.json()["plans"]]
    assert "growth" in codes and "trial" not in codes and r.json()["trial_days"] == 14
