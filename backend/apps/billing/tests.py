from datetime import timedelta
from decimal import Decimal as D

import pytest
from django.contrib.auth import get_user_model
from django.utils import timezone

from apps.billing import services
from apps.billing.models import DeletionRecord, Invoice, Plan, Subscription
from apps.catalog.models import Product, Variant
from apps.workspaces.models import Membership, Role, Workspace

User = get_user_model()


@pytest.fixture
def owner(auth_client):
    c, ws = auth_client()
    return c, ws


def sub_of(ws):
    return Subscription.objects.get(workspace=ws)


@pytest.mark.django_db
def test_new_workspaces_start_a_free_trial(owner):
    c, ws = owner
    s = sub_of(ws)
    assert (s.plan.code, s.status) == ("trial", "trialing") and 13 <= (s.trial_ends_at - timezone.now()).days <= 14
    r = c.get("/api/v1/billing/").data
    assert r["subscription"]["status"] == "trialing" and r["limits"]["channels"] == 5 and r["usage"]["users"] == 1
    assert [p["code"] for p in r["plans"]] == ["starter", "growth", "pro", "agency"]  # the trial plan is not for sale


@pytest.mark.django_db
def test_subscribing_from_trial_starts_a_paid_period_and_invoice(owner):
    c, ws = owner
    r = c.post("/api/v1/billing/", {"plan": "growth", "interval": "yearly"}, format="json")
    assert r.status_code == 200 and r.data["subscription"]["status"] == "active" and r.data["subscription"]["interval"] == "yearly"
    ws.refresh_from_db()
    assert ws.plan == "growth"
    inv = c.get("/api/v1/billing/invoices/").data
    assert len(inv) == 1 and inv[0]["amount"] == "490.00" and inv[0]["status"] == "open" and inv[0]["number"].startswith("INV-")
    assert c.post("/api/v1/billing/", {"plan": "trial"}, format="json").status_code == 400  # not for sale
    assert c.post("/api/v1/billing/", {"plan": "pro", "interval": "weekly"}, format="json").status_code == 400


@pytest.mark.django_db
def test_upgrade_is_charged_pro_rata_and_downgrade_must_fit(owner, make_account):
    c, ws = owner
    c.post("/api/v1/billing/", {"plan": "starter", "interval": "monthly"}, format="json")
    Invoice.objects.all().delete()
    s = sub_of(ws)
    s.period_start, s.period_end = timezone.now() - timedelta(days=15), timezone.now() + timedelta(days=15)
    s.save()
    c.post("/api/v1/billing/", {"plan": "growth", "interval": "monthly"}, format="json")
    inv = Invoice.objects.get()
    assert D("14") < inv.amount < D("16")  # (49 - 19) for half the period
    for _ in range(3):
        make_account(ws, "shopify", key=None)
    r = c.post("/api/v1/billing/", {"plan": "starter", "interval": "monthly"}, format="json")
    assert r.status_code == 400 and "3 connected channels" in str(r.data)


@pytest.mark.django_db
def test_plan_limits_stop_new_channels_skus_and_members(owner, make_account, auth_client):
    c, ws = owner
    Plan.objects.filter(code="trial").update(max_channels=1, max_skus=2, max_users=1)
    make_account(ws, "shopify")
    with pytest.raises(services.PlanLimitReached):
        make_account(ws, "ebay")
    p = Product.objects.create(workspace=ws, title="x")
    Variant.objects.create(workspace=ws, product=p, sku="A")
    Variant.objects.create(workspace=ws, product=p, sku="B")
    r = c.post("/api/v1/variants/", {"product": p.pk, "sku": "C"}, format="json")
    assert r.status_code == 402 and "2 SKUs" in r.data["detail"]
    with pytest.raises(services.PlanLimitReached):
        Membership.objects.create(user=User.objects.create_user("n@example.com"), workspace=ws, role=Role.VIEWER)
    Plan.objects.filter(code="trial").update(max_skus=3)
    assert c.post("/api/v1/variants/", {"product": p.pk, "sku": "C"}, format="json").status_code == 201


@pytest.mark.django_db
def test_csv_import_over_the_sku_limit_fails_only_the_extra_rows(owner):
    import io
    c, ws = owner
    Plan.objects.filter(code="trial").update(max_skus=2)
    f = io.BytesIO(b"sku,title\nA,One\nB,Two\nC,Three\n")
    f.name = "p.csv"
    from apps.catalog.models import ImportJob
    job = ImportJob.objects.get(pk=c.post("/api/v1/products/import/", {"file": f}, format="multipart").data["job_id"])
    assert (job.succeeded, job.failed) == (2, 1) and "2 SKUs" in job.results[2]["errors"][0]


@pytest.mark.django_db
def test_only_the_owner_manages_billing(owner, auth_client):
    c, ws = owner
    admin, _ = auth_client("adm@example.com", Role.ADMIN, ws)
    manager, _ = auth_client("m@example.com", Role.MANAGER, ws)
    assert admin.post("/api/v1/billing/", {"plan": "pro"}, format="json").status_code == 403
    assert admin.get("/api/v1/billing/invoices/").status_code == 200
    assert manager.get("/api/v1/billing/invoices/").status_code == 403
    assert manager.get("/api/v1/billing/").status_code == 200
    assert manager.post("/api/v1/billing/cancel/").status_code == 403


@pytest.mark.django_db
def test_cancel_keeps_the_plan_until_the_period_ends_then_data_is_kept_then_deleted(owner):
    c, ws = owner
    c.post("/api/v1/billing/", {"plan": "starter"}, format="json")
    assert c.post("/api/v1/billing/cancel/").status_code == 200
    s = sub_of(ws)
    assert s.cancel_at_period_end and s.status == "active"
    assert c.post("/api/v1/billing/cancel/", {"undo": True}, format="json").data["cancel_at_period_end"] is False
    c.post("/api/v1/billing/cancel/")
    s.period_end = timezone.now() - timedelta(hours=1)
    s.save()
    assert services.run_billing()["ended"] == 1
    s.refresh_from_db()
    assert s.status == "ended" and 29 <= (s.delete_after - timezone.now()).days <= 30
    # AD-3: read-only while the data is kept; the Owner can still choose a plan
    assert c.get("/api/v1/products/").status_code == 200
    assert c.post("/api/v1/products/", {"title": "x"}, format="json").status_code == 402
    assert c.post("/api/v1/billing/", {"plan": "starter"}, format="json").status_code == 200
    assert c.post("/api/v1/products/", {"title": "x"}, format="json").status_code == 201
    c.post("/api/v1/billing/cancel/")
    s.refresh_from_db()
    s.period_end = timezone.now() - timedelta(hours=1)
    s.save()
    services.run_billing()
    s.refresh_from_db()
    assert services.purge_expired() == 0
    s.delete_after = timezone.now() - timedelta(minutes=1)
    s.save()
    assert services.purge_expired() == 1
    assert not Workspace.objects.filter(pk=ws.pk).exists()
    assert DeletionRecord.objects.get().workspace_id == ws.pk


@pytest.mark.django_db
def test_trial_expiry_renewal_and_unpaid_invoices(owner):
    c, ws = owner
    s = sub_of(ws)
    s.trial_ends_at = timezone.now() + timedelta(days=2)
    s.save()
    services.run_billing()
    from apps.notifications.models import Notification
    assert Notification.objects.filter(workspace=ws, kind="trial_ending").exists()
    s.trial_ends_at = timezone.now() - timedelta(minutes=1)
    s.save()
    services.run_billing()
    s.refresh_from_db()
    assert s.status == "ended"
    c.post("/api/v1/billing/", {"plan": "starter"}, format="json")
    s.refresh_from_db()
    s.period_end = timezone.now() - timedelta(minutes=1)
    s.save()
    assert services.run_billing()["renewed"] == 1 and Invoice.objects.filter(workspace=ws).count() == 2
    Invoice.objects.update(issued_at=timezone.now() - timedelta(days=8))
    assert services.run_billing()["past_due"] == 1
    s.refresh_from_db()
    assert s.status == "past_due"
    Invoice.objects.filter(workspace=ws).first()
    for inv in Invoice.objects.filter(workspace=ws):
        services.mark_paid(inv)
    s.refresh_from_db()
    assert s.status == "active"


@pytest.mark.django_db
def test_super_admin_lists_customers_failed_jobs_and_connection_problems(owner, auth_client, make_account):
    c, ws = owner
    from apps.channels.models import ConnectionStatus
    from sync.models import SyncJob
    a = make_account(ws, "amazon", marketplace="US")
    a.status, a.last_error = ConnectionStatus.NEEDS_ATTENTION, "Access revoked"
    a.save()
    SyncJob.objects.create(channel_account=a, type="publish", status="failed", idempotency_key="k1", last_error="boom")
    assert c.get("/api/v1/admin/customers/").status_code == 403  # a customer is not platform staff
    staff, _ = auth_client("staff@example.com")
    staff_user = User.objects.get(email="staff@example.com")
    staff_user.is_staff = True
    staff_user.save()
    staff.force_authenticate(staff_user)
    rows = staff.get("/api/v1/admin/customers/").data["results"]
    mine = next(r for r in rows if r["id"] == ws.pk)
    assert mine["plan"] == "Free trial" and mine["connection_problems"] == 1 and mine["owner"] == "a@example.com"
    assert staff.get("/api/v1/admin/failed-jobs/").data["results"][0]["error"] == "boom"
    assert staff.get("/api/v1/admin/connections/").data["results"][0]["status"] == "needs_attention"
    assert staff.get("/api/v1/admin/customers/?q=a@example").data["count"] >= 1
    s = sub_of(ws)
    s.plan = Plan.objects.get(code="starter")
    s.save()
    c.post("/api/v1/billing/", {"plan": "starter"}, format="json")
    inv = Invoice.objects.filter(workspace=ws).first()
    assert staff.post(f"/api/v1/admin/invoices/{inv.pk}/mark-paid/").status_code == 200
    assert c.post(f"/api/v1/admin/invoices/{inv.pk}/mark-paid/").status_code == 403


@pytest.mark.django_db
def test_support_enters_a_workspace_only_with_consent_read_only_and_logged(owner, auth_client):
    from apps.audit.models import AuditLog
    c, ws = owner
    staff, _ = auth_client("staff@example.com")
    u = User.objects.get(email="staff@example.com")
    u.is_staff = True
    u.save()
    staff.force_authenticate(u)
    staff.credentials(HTTP_X_WORKSPACE=str(ws.pk))
    assert staff.get("/api/v1/products/").status_code == 403  # no consent yet
    assert c.post("/api/v1/billing/support-access/", {"hours": 500}, format="json").status_code == 400
    assert c.post("/api/v1/billing/support-access/", {"hours": 2}, format="json").status_code == 201
    assert any(g["workspace_id"] == ws.pk for g in staff.get("/api/v1/admin/support-grants/").data)
    assert staff.get("/api/v1/products/").status_code == 200
    assert staff.post("/api/v1/products/", {"title": "x"}, format="json").status_code == 403  # view only
    assert AuditLog.objects.filter(workspace=ws, action="support.access", user=u).count() == 2
    assert c.delete("/api/v1/billing/support-access/").data["active"] is False
    assert staff.get("/api/v1/products/").status_code == 403
    other, _ = auth_client("plain@example.com")
    other.credentials(HTTP_X_WORKSPACE=str(ws.pk))
    c.post("/api/v1/billing/support-access/", {"hours": 2}, format="json")
    assert other.get("/api/v1/products/").status_code == 403  # staff only, not any user
