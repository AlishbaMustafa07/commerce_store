import pytest

from apps.catalog.models import Product, Variant
from apps.channels.models import ConnectionStatus
from apps.listings.diagnosis import diagnose
from apps.listings.models import Approval, Listing, ListingStatus, ListingVariant
from apps.stock.models import StockLevel

pytestmark = pytest.mark.django_db


@pytest.fixture
def setup(auth_client, make_account):
    api, ws = auth_client("o@x.com")
    acct = make_account(ws, "amazon")
    p = Product.objects.create(workspace=ws, title="Mug")
    v = Variant.objects.create(workspace=ws, product=p, sku="MUG-1", price=10)
    l = Listing.objects.create(workspace=ws, product=p, channel_account=acct, status=ListingStatus.DRAFT,
                               content={"title": "Mug", "product_type": "HOME", "brand": "B", "images": ["https://x/y.jpg"]})
    ListingVariant.objects.create(listing=l, variant=v, channel_sku="MUG-1")
    return api, ws, acct, v, l


def codes(l):
    return [r["code"] for r in diagnose(l)["reasons"]]


def test_draft_with_missing_details_lists_each_problem(setup):
    _, _, _, _, l = setup
    l.content = {"title": ""}
    l.save()
    d = diagnose(l)
    assert not d["live"] and "incomplete" in codes(l)
    assert any("title" in r["message"].lower() for r in d["reasons"])


def test_channel_messages_become_plain_causes(setup):
    _, _, _, _, l = setup
    l.status, l.errors = ListingStatus.ERROR, ["The brand requires approval before you can list in this category."]
    l.save()
    r = next(r for r in diagnose(l)["reasons"] if r["source"] == "channel")
    assert r["code"] == "gated" and "approval" in r["fix"].lower() and r["channel_message"].startswith("The brand")
    l.errors = ["Item is suppressed because of missing attributes"]
    assert diagnose(l)["reasons"][0]["code"] == "suppressed" or "suppressed" in codes(l)
    l.errors = ["Something nobody has seen"]
    assert "channel_rejected" in codes(l)


def test_disconnected_channel_and_pending_approval_come_first(setup):
    api, ws, acct, v, l = setup
    acct.status, acct.last_error = ConnectionStatus.NEEDS_ATTENTION, "token expired"
    acct.save()
    l.status = ListingStatus.AWAITING_APPROVAL
    l.save()
    c = codes(l)
    assert c[0] == "channel_down" and "awaiting_approval" in c


def test_live_but_out_of_stock_is_flagged_but_still_live(setup):
    _, ws, _, v, l = setup
    l.status = ListingStatus.LIVE
    l.save()
    assert diagnose(l)["headline"] == "Live and selling."
    StockLevel.objects.create(workspace=ws, variant=v, on_hand=0)
    d = diagnose(l)
    assert d["live"] and "no_stock" in codes(l)


def test_endpoint_is_workspace_scoped(setup, auth_client):
    api, _, _, _, l = setup
    assert api.get(f"/api/v1/listings/{l.pk}/why/").status_code == 200
    stranger, _ = auth_client("s@x.com")
    assert stranger.get(f"/api/v1/listings/{l.pk}/why/").status_code == 404
