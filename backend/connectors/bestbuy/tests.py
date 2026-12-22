import json
from urllib.parse import parse_qs, urlparse

import pytest
import responses

from apps.catalog.models import Product, Variant
from apps.listings.models import Listing, ListingStatus, ListingVariant
from apps.stock.models import StockLevel
from connectors.bestbuy.connector import Connector, normalize_base_url
from connectors.http import ChannelAuthError, ChannelRequestError

B = "https://marketplace.example.com/api"


@pytest.fixture
def setup(auth_client, make_account):
    c, ws = auth_client()
    return c, ws, make_account(ws, "bestbuy")


def make_listing(ws, a, skus=("A1",), gtin="012345678905", price="10.00", **content):
    product = Product.objects.create(workspace=ws, title="Mug")
    listing = Listing.objects.create(workspace=ws, product=product, channel_account=a, content={"title": "Mug", **content})
    for i, sku in enumerate(skus):
        v = Variant.objects.create(workspace=ws, product=product, sku=sku, gtin=gtin if i == 0 else f"{int(gtin) + i:012d}")
        StockLevel.objects.create(workspace=ws, variant=v, on_hand=7)
        ListingVariant.objects.create(listing=listing, variant=v, channel_sku=sku, price=price)
    return listing


def test_marketplace_address_rules():
    assert normalize_base_url("marketplace.example.com/") == "https://marketplace.example.com"
    for bad in ("http://x.com", "https://user:pw@x.com", "https://x.com?a=1", ""):
        with pytest.raises(ChannelRequestError):
            normalize_base_url(bad)


# ---------- connecting ----------
@pytest.mark.django_db
@responses.activate
def test_connect_checks_the_key_and_never_returns_it(auth_client):
    from apps.channels.models import ChannelAccount
    c, ws = auth_client()
    responses.add(responses.GET, f"{B}/account", json={"shop_id": 2001, "shop_name": "My Shop"})
    r = c.post("/api/v1/channels/bestbuy/connect/", {"base_url": "marketplace.example.com", "api_key": "secret-key"}, format="json")
    assert r.status_code == 200 and "secret-key" not in json.dumps(r.data)
    a = ChannelAccount.objects.get(pk=r.data["account"])
    assert a.status == "connected" and a.external_key == "marketplace.example.com" and a.name == "Best Buy · My Shop"
    assert a.get_credentials() == {"base_url": "https://marketplace.example.com", "api_key": "secret-key", "shop_id": 2001}
    assert responses.calls[0].request.headers["Authorization"] == "secret-key"
    listing = c.get("/api/v1/channels/").data["results"][0]
    assert "secret-key" not in json.dumps(listing)


@pytest.mark.django_db
@responses.activate
def test_wrong_key_or_address_is_refused_and_leaves_nothing(auth_client):
    from apps.channels.models import ChannelAccount
    c, ws = auth_client()
    responses.add(responses.GET, f"{B}/account", status=401, json={"message": "Invalid key"})
    r = c.post("/api/v1/channels/bestbuy/connect/", {"base_url": "https://marketplace.example.com", "api_key": "bad"}, format="json")
    assert r.status_code == 400 and "api_key" in r.data and not ChannelAccount.objects.exists()
    assert c.post("/api/v1/channels/bestbuy/connect/", {"base_url": "http://marketplace.example.com", "api_key": "k"}, format="json").status_code == 400
    assert c.post("/api/v1/channels/bestbuy/connect/", {"base_url": "https://marketplace.example.com", "api_key": " "}, format="json").status_code == 400


@pytest.mark.django_db
@responses.activate
def test_reconnecting_replaces_the_key_on_the_same_account(auth_client, make_account):
    from apps.channels.models import ChannelAccount
    c, ws = auth_client()
    old = make_account(ws, "bestbuy", key="marketplace.example.com")
    old.status = "needs_attention"
    old.save()
    responses.add(responses.GET, f"{B}/account", json={"shop_id": 1})
    c.post("/api/v1/channels/bestbuy/connect/", {"base_url": "marketplace.example.com", "api_key": "new-key"}, format="json")
    old.refresh_from_db()
    assert ChannelAccount.objects.count() == 1 and old.status == "connected" and old.get_credentials()["api_key"] == "new-key"


@pytest.mark.django_db
def test_only_owner_or_admin_can_connect(auth_client):
    from apps.workspaces.models import Role
    _, ws = auth_client()
    viewer, _ = auth_client("v@example.com", Role.MANAGER, ws)
    assert viewer.post("/api/v1/channels/bestbuy/connect/", {"base_url": "x.com", "api_key": "k"}, format="json").status_code == 403


# ---------- offers ----------
@pytest.mark.django_db
@responses.activate
def test_publish_sends_complete_offers_and_waits_for_review(setup):
    _, ws, a = setup
    listing = make_listing(ws, a, leadtime_to_ship=3)
    responses.add(responses.POST, f"{B}/offers", json={"import_id": 77})
    out = Connector(a).publish(listing.pk)
    assert out["import_id"] == "77" and out["external_id"] == "sku:A1"
    body = json.loads(responses.calls[0].request.body)
    assert body == {"offers": [{"shop_sku": "A1", "product_id": "012345678905", "product_id_type": "UPC", "price": 10.0, "quantity": 7,
                                "state_code": "11", "update_delete": "update", "leadtime_to_ship": 3}]}


@pytest.mark.django_db
@responses.activate
def test_ean_and_explicit_product_id(setup):
    _, ws, a = setup
    ean = make_listing(ws, a, gtin="123456789012")  # 12 digits = UPC
    ean2 = make_listing(ws, a, skus=("E1",), gtin="4006381333931")
    explicit = make_listing(ws, a, skus=("X1",), gtin="", product_id="BBY-1", product_id_type="sku")
    responses.add(responses.POST, f"{B}/offers", json={"import_id": 1})
    for l in (ean, ean2, explicit):
        Connector(a).publish(l.pk)
    sent = [json.loads(c.request.body)["offers"][0] for c in responses.calls]
    assert [(o["product_id_type"], o["product_id"]) for o in sent] == [("UPC", "123456789012"), ("EAN", "4006381333931"), ("SKU", "BBY-1")]


@pytest.mark.django_db
@responses.activate
def test_problems_are_listed_before_calling_best_buy(setup):
    _, ws, a = setup
    listing = make_listing(ws, a, gtin="", price="0")
    with pytest.raises(ChannelRequestError) as e:
        Connector(a).publish(listing.pk)
    assert "price above zero" in str(e.value) and "barcode" in str(e.value) and not responses.calls


@pytest.mark.django_db
@responses.activate
def test_stock_update_resends_the_whole_offer_so_nothing_is_cleared(setup, link):
    _, ws, a = setup
    lv = link(ws, a, "S1", product_ext="sku:S1", variant_ext="S1")
    lv.variant.gtin = "012345678905"
    lv.variant.save()
    lv.price = "19.99"
    lv.save()
    responses.add(responses.POST, f"{B}/offers", json={"import_id": 9})
    assert Connector(a).update_stock(lv.pk, 4) == {"import_id": "9"}
    o = json.loads(responses.calls[-1].request.body)["offers"][0]
    assert o["quantity"] == 4 and o["price"] == 19.99 and o["product_id"] == "012345678905" and o["state_code"] == "11"
    Connector(a).update_price(lv.pk, "21.00")
    o = json.loads(responses.calls[-1].request.body)["offers"][0]
    assert o["price"] == 21.0 and o["quantity"] == 10


@pytest.mark.django_db
@responses.activate
def test_import_result_states(setup):
    _, _, a = setup
    con = Connector(a)
    for status, extra, expected in (
        ("RUNNING", {}, "pending"), ("COMPLETE", {"lines_in_error": 0}, "live"), ("COMPLETE", {"lines_in_error": 1, "has_error_report": True}, "error"),
        ("FAILED", {"reason_status": "Bad file"}, "error")):
        responses.add(responses.GET, f"{B}/offers/imports/5", json={"status": status, **extra})
        if extra.get("has_error_report"):
            responses.add(responses.GET, f"{B}/offers/imports/5/error_report", body='"sku";"error"\n"A1";"Unknown product"\n')
        res = con.import_result(5)
        assert res["state"] == expected, status
        responses.reset()
    responses.add(responses.GET, f"{B}/offers/imports/5", json={"status": "COMPLETE", "lines_in_error": 1, "has_error_report": True})
    responses.add(responses.GET, f"{B}/offers/imports/5/error_report", body='"sku";"error"\n"A1";"Unknown product"\n')
    assert con.import_result(5)["errors"] == ['A1";"Unknown product']


@pytest.mark.django_db
@responses.activate
def test_end_listing_deletes_the_offers(setup):
    _, ws, a = setup
    listing = make_listing(ws, a)
    responses.add(responses.POST, f"{B}/offers", json={"import_id": 3})
    assert Connector(a).end_listing(listing.pk) == {"import_id": "3"}
    assert json.loads(responses.calls[0].request.body)["offers"][0]["update_delete"] == "delete"


@pytest.mark.django_db
@responses.activate
def test_import_products_from_offers(setup):
    _, _, a = setup
    responses.add(responses.GET, f"{B}/offers", json={"total_count": 2, "offers": [
        {"shop_sku": "S1", "product_title": "Mug", "price": 9.5, "quantity": 4}, {"shop_sku": "S2", "price": 3, "quantity": 0}]})
    p = Connector(a).import_products()
    assert [(x["external_id"], x["title"], x["variants"][0]["quantity"], x["variants"][0]["price"]) for x in p] == [("sku:S1", "Mug", 4, 9.5), ("sku:S2", "S2", 0, 3)]


# ---------- orders ----------
ORDER = lambda oid, state, **kw: {"order_id": oid, "commercial_id": f"C-{oid}", "order_state": state, "created_date": "2026-12-20T10:00:00Z",  # noqa: E731
                                  "shipping_deadline": "2026-12-23T00:00:00Z", "currency_iso_code": "USD", "total_price": 25.0,
                                  "customer": {"firstname": "Jo"}, "order_lines": [{"order_line_id": "L1", "offer_sku": "S1", "quantity": 2, "price": 10.0,
                                                                                    "taxes": [{"amount": 0.8}, {"amount": 0.2}]}], **kw}


@pytest.mark.django_db
@responses.activate
def test_import_orders_maps_states_and_flags_acceptance(setup):
    _, _, a = setup
    responses.add(responses.GET, f"{B}/orders", json={"total_count": 6, "orders": [
        ORDER("o1", "WAITING_ACCEPTANCE"), ORDER("o2", "SHIPPING"), ORDER("o3", "STAGING"), ORDER("o4", "WAITING_DEBIT_PAYMENT"),
        ORDER("o5", "SHIPPED"), ORDER("o6", "REFUSED")]})
    out = Connector(a).import_orders(since="2026-12-01T00:00:00+00:00")
    assert [(o["external_id"], o["status"], o["needs_acceptance"]) for o in out["orders"]] == [
        ("o1", "new", True), ("o2", "new", False), ("o5", "shipped", False), ("o6", "cancelled", False)]
    o = out["orders"][0]
    assert o["lines"] == [{"external_id": "L1", "sku": "S1", "quantity": 2, "price": 10.0, "tax": 1.0}] and o["number"] == "C-o1"
    assert o["ship_by"].isoformat().startswith("2026-12-23") and "customer" not in o and "Jo" not in json.dumps(o, default=str)
    q = parse_qs(urlparse(responses.calls[0].request.url).query)
    assert q["start_update_date"] == ["2026-12-01T00:00:00Z"] and q["shop_id"] == ["2001"]


@pytest.mark.django_db
@responses.activate
def test_order_pages(setup):
    _, _, a = setup
    many = [ORDER(f"p{i}", "SHIPPING") for i in range(100)]
    responses.add(responses.GET, f"{B}/orders", json={"total_count": 101, "orders": many})
    responses.add(responses.GET, f"{B}/orders", json={"total_count": 101, "orders": [ORDER("last", "SHIPPING")]})
    assert len(Connector(a).import_orders()["orders"]) == 101
    assert parse_qs(urlparse(responses.calls[1].request.url).query)["offset"] == ["100"]


@pytest.mark.django_db
@responses.activate
def test_send_tracking_uses_carrier_code_when_known_then_ships(setup):
    _, _, a = setup
    responses.add(responses.GET, f"{B}/shipping/carriers", json={"carriers": [{"code": "UPS", "label": "UPS"}]})
    responses.add(responses.PUT, f"{B}/orders/o1/tracking", status=204)
    responses.add(responses.PUT, f"{B}/orders/o1/ship", status=204)
    Connector(a).send_tracking("o1", "ups", "1Z 99-88")
    assert json.loads(responses.calls[1].request.body) == {"tracking_number": "1Z99-88", "carrier_code": "UPS"}
    assert responses.calls[2].request.url.endswith("/orders/o1/ship")
    responses.reset()
    responses.add(responses.GET, f"{B}/shipping/carriers", json={"carriers": []})
    responses.add(responses.PUT, f"{B}/orders/o1/tracking", status=204)
    responses.add(responses.PUT, f"{B}/orders/o1/ship", status=204)
    Connector(a).send_tracking("o1", "Local Courier", "AB1")
    assert json.loads(responses.calls[1].request.body) == {"tracking_number": "AB1", "carrier_name": "Local Courier"}


# ---------- through the sync engine ----------
@pytest.mark.django_db
def test_new_order_is_ingested_then_accepted_unless_oversold(setup, link, fake, monkeypatch):
    from apps.orders.models import Order
    from sync.engine import enqueue
    _, ws, a = setup
    link(ws, a, "S1", on_hand=5)
    link(ws, a, "S2", on_hand=0, product_ext="p2")
    ok = {**{"external_id": "o1", "number": "o1", "status": "new", "ordered_at": None, "currency": "USD", "total": "5",
             "lines": [{"external_id": "L1", "sku": "S1", "quantity": 1, "price": "5", "tax": 0}]}, "needs_acceptance": True, "line_ids": ["L1"]}
    sold_out = {**ok, "external_id": "o2", "number": "o2", "lines": [{"external_id": "L2", "sku": "S2", "quantity": 1, "price": "5", "tax": 0}], "line_ids": ["L2"]}
    fake.orders.extend([ok, sold_out])
    from conftest import FakeConnector
    FakeConnector.accept_order = lambda self, **kw: FakeConnector.calls.append((self.account.pk, "accept_order", kw))
    enqueue(a, "import_orders", "orders-x")
    accepts = [c for c in FakeConnector.calls if c[1] == "accept_order"]
    assert accepts == [(a.pk, "accept_order", {"external_order_id": "o1", "line_ids": ["L1"]})]
    assert Order.objects.get(channel_order_id="o2").status == "oversold"


@pytest.mark.django_db
def test_publish_goes_in_review_then_live(setup, monkeypatch):
    from sync.tasks import check_amazon_listings
    c, ws, a = setup
    listing = make_listing(ws, a)
    lv = listing.variants.get()
    state = {"s": "pending"}

    class Fake:
        def __init__(self, acct): ...
        def publish(self, listing_id):
            return {"external_id": "sku:A1", "skus": {str(lv.pk): "A1"}, "quantities": {str(lv.pk): 7}, "import_id": "77"}
        def check_listing(self, listing_id):
            return {"state": state["s"], "errors": ["A1: Unknown product"] if state["s"] == "error" else []}
    monkeypatch.setattr("sync.tasks.get_connector", lambda ch: Fake)
    assert c.post(f"/api/v1/listings/{listing.pk}/publish/").status_code == 202
    listing.refresh_from_db()
    assert listing.status == ListingStatus.IN_REVIEW and listing.content["import_id"] == "77"
    import time
    monkeypatch.setattr(time, "time", lambda: 1_000_000)
    check_amazon_listings()
    assert Listing.objects.get(pk=listing.pk).status == ListingStatus.IN_REVIEW
    state["s"] = "live"
    monkeypatch.setattr(time, "time", lambda: 2_000_000)
    check_amazon_listings()
    assert Listing.objects.get(pk=listing.pk).status == ListingStatus.LIVE


@pytest.mark.django_db
def test_stock_import_failures_are_reported_to_the_seller(setup, link, monkeypatch):
    from apps.notifications.models import Notification
    from sync.engine import enqueue
    from sync.tasks import check_bestbuy_imports
    _, ws, a = setup
    lv = link(ws, a, "S1", on_hand=6, product_ext="sku:S1", variant_ext="S1")

    class Fake:
        def __init__(self, acct): ...
        def update_stock(self, **kw):
            return {"import_id": "55"}
        def import_result(self, import_id):
            return {"state": "error", "errors": ["S1: Unknown product"]}
    monkeypatch.setattr("sync.tasks.get_connector", lambda ch: Fake)
    enqueue(a, "update_stock", "bb1", {"listing_variant_id": lv.pk})
    a.refresh_from_db()
    assert [i["id"] for i in a.settings["pending_imports"]] == ["55"]
    check_bestbuy_imports()
    a.refresh_from_db()
    assert a.settings["pending_imports"] == []
    assert "Unknown product" in Notification.objects.get(workspace=ws, kind="sync_failed").message
