from decimal import Decimal

import pytest

from apps.catalog.models import Product, Variant
from apps.listings.models import Listing, ListingStatus, ListingVariant
from apps.notifications.models import Notification
from apps.pricing import buybox
from apps.pricing.models import BuyBoxState

pytestmark = pytest.mark.django_db


@pytest.fixture
def lv(auth_client, make_account):
    api, ws = auth_client("o@x.com")
    acct = make_account(ws, "amazon")
    p = Product.objects.create(workspace=ws, title="Mug")
    v = Variant.objects.create(workspace=ws, product=p, sku="MUG-1")
    l = Listing.objects.create(workspace=ws, product=p, channel_account=acct, status=ListingStatus.LIVE, content={"title": "Mug"})
    return api, ws, acct, ListingVariant.objects.create(listing=l, variant=v, channel_sku="MUG-1", price=10)


def offer(landed, mine=False, box=False):
    return {"seller_id": "S", "landed": Decimal(landed), "mine": mine, "buy_box": box, "shipping": Decimal("0")}


def test_states_and_the_alert_only_when_we_just_lost(lv):
    api, ws, _, x = lv
    buybox.record(x, [offer("9.99", mine=True, box=True), offer("11")])
    assert BuyBoxState.objects.get().state == "won" and not Notification.objects.exists()
    buybox.record(x, [offer("9.99", mine=True), offer("9.50", box=True)])
    s = BuyBoxState.objects.get()
    assert s.state == "lost" and s.lost_since and s.box_price == Decimal("9.50") and s.lowest_price == Decimal("9.50")
    assert Notification.objects.filter(kind="buybox_lost").count() == 1
    since = s.lost_since
    buybox.record(x, [offer("9.99", mine=True), offer("9.50", box=True)])  # still lost: no second alert, same start time
    assert Notification.objects.get(kind="buybox_lost").count == 1 and BuyBoxState.objects.get().lost_since == since
    buybox.record(x, [offer("9.99", mine=True), offer("9.50")])  # nobody holds it
    assert BuyBoxState.objects.get().state == "none"
    buybox.record(x, [offer("9.40", mine=True, box=True)])
    assert BuyBoxState.objects.get().lost_since is None


def test_no_offers_changes_nothing(lv):
    assert buybox.record(lv[3], []) is None and not BuyBoxState.objects.exists()


def test_check_account_visits_never_checked_items_first_and_survives_errors(lv, monkeypatch):
    from connectors.amazon.connector import Connector
    from connectors.http import ChannelError
    _, _, acct, x = lv
    calls = []

    def fake(self, pk):
        calls.append(pk)
        if len(calls) == 1:
            raise ChannelError("boom")
        return [offer("9", mine=True, box=True)]
    monkeypatch.setattr(Connector, "competitive_offers", fake)
    assert buybox.check_account(acct) == 0  # the failure did not crash the round
    assert buybox.check_account(acct) == 1 and BuyBoxState.objects.count() == 1


def test_endpoint_summary_lists_only_problem_offers(lv):
    api, ws, _, x = lv
    buybox.record(x, [offer("9.99", mine=True), offer("9.50", box=True)])
    r = api.get("/api/v1/buybox/").json()
    assert r["checked"] == 1 and r["lost"] == 1 and r["win_rate"] == 0.0 and r["items"][0]["sku"] == "MUG-1"
    buybox.record(x, [offer("9", mine=True, box=True)])
    r = api.get("/api/v1/buybox/").json()
    assert r["win_rate"] == 100.0 and r["items"] == []
