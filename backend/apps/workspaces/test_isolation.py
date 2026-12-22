"""Acceptance: a Writer cannot publish, and one client cannot see another client's data. Every workspace-scoped
endpoint is tried with a second workspace's user, so a new endpoint that forgets the workspace filter fails here."""
from decimal import Decimal as D

import pytest
from django.utils import timezone

from apps.billing.models import Invoice
from apps.catalog.models import ImportJob, Product, Variant
from apps.listings.models import Approval, Listing, ListingVariant
from apps.notifications.models import Notification
from apps.orders.models import Order, OrderLine
from apps.pricing.models import PriceChange, PriceRule
from apps.reports.models import FxRate
from apps.stock.models import StockLevel
from apps.workspaces.models import Role


@pytest.fixture
def world(auth_client, make_account):
    owner, ws = auth_client("owner@client-a.com")
    stranger, other_ws = auth_client("owner@client-b.com")
    acct = make_account(ws, "amazon", marketplace="US")
    product = Product.objects.create(workspace=ws, title="Secret product")
    variant = Variant.objects.create(workspace=ws, product=product, sku="SECRET-1", cost=D("3"), price=D("9"))
    StockLevel.objects.create(workspace=ws, variant=variant, on_hand=5)
    listing = Listing.objects.create(workspace=ws, product=product, channel_account=acct, content={"title": "Secret"})
    lv = ListingVariant.objects.create(listing=listing, variant=variant, price=D("9"))
    order = Order.objects.create(workspace=ws, channel_account=acct, channel_order_id="A-1", ordered_at=timezone.now())
    OrderLine.objects.create(order=order, variant=variant, sku="SECRET-1", quantity=1, price=D("9"))
    ids = {
        "channels": acct.pk, "products": product.pk, "variants": variant.pk, "listings": listing.pk, "orders": order.pk,
        "price-rules": PriceRule.objects.create(workspace=ws, channel_account=acct, minimum=D("5")).pk,
        "jobs": ImportJob.objects.create(workspace=ws).pk,
        "notifications": Notification.objects.create(workspace=ws, kind="x", message="secret").pk,
        "fx-rates": FxRate.objects.create(workspace=ws, currency="EUR", rate=D("1.1")).pk,
        "approvals": Approval.objects.create(workspace=ws, listing=listing, proposed={"title": "x"}).pk,
    }
    PriceChange.objects.create(workspace=ws, channel_account=acct, variant=variant, listing_variant=lv, new_price=D("9"), source="manual")
    return owner, ws, stranger, other_ws, ids


@pytest.mark.django_db
def test_lists_never_show_another_workspaces_records(world):
    owner, ws, stranger, other_ws, ids = world
    for name in list(ids) + ["price-changes", "stock"]:
        r = stranger.get(f"/api/v1/{name}/")
        assert r.status_code == 200, name
        assert r.data["results"] == [] if isinstance(r.data, dict) and "results" in r.data else r.data in ([], {}), f"{name} leaked"
        assert owner.get(f"/api/v1/{name}/").status_code == 200


@pytest.mark.django_db
def test_other_workspaces_ids_are_not_found_for_read_change_or_delete(world):
    owner, ws, stranger, other_ws, ids = world
    for name, pk in ids.items():
        for method in ("get", "patch", "delete", "put"):
            r = getattr(stranger, method)(f"/api/v1/{name}/{pk}/", {}, format="json")
            assert r.status_code in (404, 405), f"{method} {name}/{pk} -> {r.status_code}"
    assert Product.objects.filter(pk=ids["products"]).exists() and Listing.objects.filter(pk=ids["listings"]).exists()


@pytest.mark.django_db
def test_actions_on_another_workspaces_records_are_refused(world):
    owner, ws, stranger, other_ws, ids = world
    lid, oid = ids["listings"], ids["orders"]
    for path in (f"listings/{lid}/publish/", f"listings/{lid}/end/", f"listings/{lid}/validate/", f"listings/{lid}/history/",
                 f"orders/{oid}/tracking/", f"orders/{oid}/costs/", f"price-rules/{ids['price-rules']}/apply/",
                 f"approvals/{ids['approvals']}/approve/", f"approvals/{ids['approvals']}/reject/"):
        r = stranger.post(f"/api/v1/{path}", {"comment": "x", "carrier": "ups", "tracking": "1"}, format="json") if "history" not in path else stranger.get(f"/api/v1/{path}")
        assert r.status_code in (404, 405), f"{path} -> {r.status_code}"
    assert stranger.post("/api/v1/listings/bulk/", {"action": "end", "ids": [lid]}, format="json").status_code == 202  # job runs, finds nothing
    job = ImportJob.objects.filter(workspace=other_ws, kind="bulk_end").first()
    assert job.results[0]["message"] == "Listing not found."
    assert stranger.post("/api/v1/listings/transfer/", {"listings": [lid], "target_account": ids["channels"], "preview": True}, format="json").status_code == 400
    for path in ("ai/generate/", "ai/score/", "ai/translate/"):
        assert stranger.post(f"/api/v1/{path}", {"listing": lid, "product": ids["products"], "channel_account": ids["channels"], "target_language": "German"}, format="json").status_code == 400


@pytest.mark.django_db
def test_a_header_naming_someone_elses_workspace_gets_nothing(world):
    owner, ws, stranger, other_ws, ids = world
    stranger.credentials(HTTP_X_WORKSPACE=str(ws.pk))
    for name in ("products", "listings", "orders", "channels", "price-rules", "reports/profit", "billing", "billing/invoices", "repricer/pause", "ai/usage"):
        assert stranger.get(f"/api/v1/{name}/").status_code == 403, name
    assert stranger.post("/api/v1/products/", {"title": "planted"}, format="json").status_code == 403
    assert not Product.objects.filter(title="planted").exists()


@pytest.mark.django_db
def test_roles_limit_what_each_member_can_do(world, auth_client, sent=None):
    owner, ws, stranger, other_ws, ids = world
    lid = ids["listings"]
    writer, _ = auth_client("writer@client-a.com", Role.WRITER, ws)
    viewer, _ = auth_client("viewer@client-a.com", Role.VIEWER, ws)
    approver, _ = auth_client("approver@client-a.com", Role.CLIENT_APPROVER, ws)
    for who in (writer, viewer, approver):
        assert who.post(f"/api/v1/listings/{lid}/publish/").status_code == 403  # a Writer cannot publish
        assert who.post("/api/v1/listings/bulk/", {"action": "publish", "ids": [lid]}, format="json").status_code == 403
        assert who.post("/api/v1/billing/", {"plan": "pro"}, format="json").status_code == 403
        assert who.post("/api/v1/repricer/pause/", {"paused": True}, format="json").status_code == 403
        assert who.delete(f"/api/v1/price-rules/{ids['price-rules']}/").status_code == 403
        assert who.post("/api/v1/channels/ebay/connect/", {}, format="json").status_code == 403
    for who in (viewer, approver):
        assert who.post("/api/v1/products/", {"title": "x"}, format="json").status_code == 403
    assert viewer.get("/api/v1/products/").status_code == 200
    assert viewer.get("/api/v1/billing/invoices/").status_code == 403
    assert writer.get("/api/v1/billing/invoices/").status_code == 403


@pytest.mark.django_db
def test_unauthenticated_requests_are_refused_everywhere(api, world):
    for name in ("products", "listings", "orders", "channels", "reports/profit", "billing", "agency/clients", "ai/usage", "admin/customers"):
        assert api.get(f"/api/v1/{name}/").status_code == 401, name
    assert api.post("/api/v1/ai/generate/", {}, format="json").status_code == 401
