import base64
import hashlib
import json
import time

import pytest
import responses
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from responses import matchers

from apps.listings.models import Listing, ListingStatus, ListingVariant
from apps.catalog.models import Product, Variant
from apps.stock.models import StockLevel
from connectors.ebay.connector import Connector
from connectors.http import ChannelAuthError, ChannelRequestError

API = "https://api.ebay.com"
INV = f"{API}/sell/inventory/v1"
POLICIES = {"fulfillment_policy_id": "F1", "payment_policy_id": "P1", "return_policy_id": "R1", "merchant_location_key": "loc1"}


@pytest.fixture
def setup(auth_client, make_account):
    c, ws = auth_client()
    a = make_account(ws, "ebay", marketplace="EBAY_US", **POLICIES)
    return c, ws, a


def make_listing(ws, a, skus=("A1",), options=False, price="10.00", **content):
    product = Product.objects.create(workspace=ws, title="Mug", images=["https://img/1.jpg"])
    listing = Listing.objects.create(workspace=ws, product=product, channel_account=a,
                                     content={"title": "Blue mug", "description": "Nice", "category_id": "20625", "aspects": {"Brand": ["Acme"]}, **content})
    for i, sku in enumerate(skus):
        v = Variant.objects.create(workspace=ws, product=product, sku=sku, options={"Colour": f"c{i}"} if options else {})
        StockLevel.objects.create(workspace=ws, variant=v, on_hand=7)
        ListingVariant.objects.create(listing=listing, variant=v, channel_sku=sku, price=price)
    return listing


def mock_aspects(required=()):
    responses.add(responses.POST, f"{API}/identity/v1/oauth2/token", json={"access_token": "app", "expires_in": 7200})
    responses.add(responses.GET, f"{API}/commerce/taxonomy/v1/get_default_category_tree_id", json={"categoryTreeId": "0"})
    responses.add(responses.GET, f"{API}/commerce/taxonomy/v1/category_tree/0/get_item_aspects_for_category", json={"aspects": [
        {"localizedAspectName": n, "aspectConstraint": {"aspectRequired": True}} for n in required]})


# ---------- connecting and tokens ----------
@pytest.mark.django_db
@responses.activate
def test_finish_connect_stores_tokens_and_learns_the_seller(make_account, auth_client):
    c, ws = auth_client()
    a = make_account(ws, "ebay")
    a.set_credentials({})
    a.save()
    responses.add(responses.POST, f"{API}/identity/v1/oauth2/token", json={
        "access_token": "AT", "expires_in": 7200, "refresh_token": "RT", "refresh_token_expires_in": 47304000},
        match=[matchers.urlencoded_params_matcher({"grant_type": "authorization_code", "code": "the-code", "redirect_uri": "Test-RuName"})])
    responses.add(responses.GET, "https://apiz.ebay.com/commerce/identity/v1/user/", json={"userId": "u1", "username": "shopper"})
    who = Connector(a).finish_connect("the-code")
    assert who == {"user_id": "u1", "username": "shopper"}
    creds = a.get_credentials()
    assert creds["refresh_token"] == "RT" and creds["access_token"] == "AT"
    auth = responses.calls[0].request.headers["Authorization"]
    assert base64.b64decode(auth.split()[1]) == b"ebay-id:ebay-secret"


@pytest.mark.django_db
@responses.activate
def test_expired_access_token_is_refreshed_and_saved(setup):
    _, _, a = setup
    a.set_credentials({"access_token": "old", "refresh_token": "RT", "expires_at": time.time() + 30, "refresh_expires_at": time.time() + 9999})
    a.save()
    responses.add(responses.POST, f"{API}/identity/v1/oauth2/token", json={"access_token": "new", "expires_in": 7200})
    assert Connector(a).access_token() == "new"
    a.refresh_from_db()
    assert a.get_credentials()["access_token"] == "new" and a.get_credentials()["refresh_token"] == "RT"


@pytest.mark.django_db
@responses.activate
def test_refused_refresh_means_reconnect(setup):
    _, _, a = setup
    a.set_credentials({"access_token": "old", "refresh_token": "RT", "expires_at": 0})
    a.save()
    responses.add(responses.POST, f"{API}/identity/v1/oauth2/token", status=400, json={"error": "invalid_grant"})
    with pytest.raises(ChannelAuthError):
        Connector(a).access_token()


# ---------- publishing ----------
@pytest.mark.django_db
@responses.activate
def test_publish_single_item(setup):
    _, ws, a = setup
    listing = make_listing(ws, a)
    mock_aspects()
    responses.add(responses.PUT, f"{INV}/inventory_item/A1", status=204)
    responses.add(responses.POST, f"{INV}/offer", status=201, json={"offerId": "O1"})
    responses.add(responses.POST, f"{INV}/offer/O1/publish", json={"listingId": "L123"})
    out = Connector(a).publish(listing.pk)
    assert out["listing_id"] == "L123" and out["external_id"] == "sku:A1" and out["offers"] == {str(listing.variants.get().pk): "O1"}
    item = json.loads([c for c in responses.calls if "/inventory_item/A1" in c.request.url][0].request.body)
    assert item["availability"]["shipToLocationAvailability"]["quantity"] == 7 and item["product"]["title"] == "Blue mug"
    offer = json.loads([c for c in responses.calls if c.request.url.endswith("/offer")][0].request.body)
    assert offer["pricingSummary"]["price"] == {"value": "10.00", "currency": "USD"}
    assert offer["listingPolicies"]["returnPolicyId"] == "R1" and offer["merchantLocationKey"] == "loc1" and offer["categoryId"] == "20625"
    assert [c for c in responses.calls if "/inventory_item/A1" in c.request.url][0].request.headers["Content-Language"] == "en-US"


@pytest.mark.django_db
@responses.activate
def test_publish_variations_uses_an_item_group(setup):
    _, ws, a = setup
    listing = make_listing(ws, a, skus=("A1", "A2"), options=True)
    mock_aspects()
    for sku in ("A1", "A2"):
        responses.add(responses.PUT, f"{INV}/inventory_item/{sku}", status=204)
    responses.add(responses.POST, f"{INV}/offer", status=201, json={"offerId": "O1"})
    responses.add(responses.POST, f"{INV}/offer", status=201, json={"offerId": "O2"})
    responses.add(responses.PUT, f"{INV}/inventory_item_group/grp{listing.pk}a{a.pk}", status=204)
    responses.add(responses.POST, f"{INV}/offer/publish_by_inventory_item_group", json={"listingId": "L9"})
    out = Connector(a).publish(listing.pk)
    assert out["external_id"] == out["group_key"] == f"grp{listing.pk}a{a.pk}"
    group = json.loads([c for c in responses.calls if "/inventory_item_group/" in c.request.url][0].request.body)
    assert group["variantSKUs"] == ["A1", "A2"]
    assert group["variesBy"]["specifications"] == [{"name": "Colour", "values": ["c0", "c1"]}]


@pytest.mark.django_db
@responses.activate
def test_publish_reuses_an_offer_eBay_says_exists(setup):
    _, ws, a = setup
    listing = make_listing(ws, a)
    mock_aspects()
    responses.add(responses.PUT, f"{INV}/inventory_item/A1", status=204)
    responses.add(responses.POST, f"{INV}/offer", status=400, json={"errors": [
        {"errorId": 25002, "message": "exists", "parameters": [{"name": "offerId", "value": "OLD"}]}]})
    responses.add(responses.PUT, f"{INV}/offer/OLD", status=204)
    responses.add(responses.POST, f"{INV}/offer/OLD/publish", json={"listingId": "L1"})
    assert Connector(a).publish(listing.pk)["offers"][str(listing.variants.get().pk)] == "OLD"


@pytest.mark.django_db
@responses.activate
def test_publish_shows_every_problem_before_calling_ebay(setup):
    _, ws, a = setup
    a.settings = {"marketplace": "EBAY_US"}
    a.save()
    listing = make_listing(ws, a, price="0", title="x" * 81, category_id="")
    listing.content = {"title": "x" * 81}
    listing.save()
    with pytest.raises(ChannelRequestError) as e:
        Connector(a).publish(listing.pk)
    msg = str(e.value)
    assert "81 characters" in msg and "category" in msg and "payment policy" in msg and "price above zero" in msg
    assert len(responses.calls) == 0


@pytest.mark.django_db
@responses.activate
def test_missing_required_item_specifics_stop_publishing(setup):
    _, ws, a = setup
    listing = make_listing(ws, a)
    mock_aspects(required=("Brand", "Model"))
    with pytest.raises(ChannelRequestError, match="Model"):
        Connector(a).publish(listing.pk)


@pytest.mark.django_db
@responses.activate
def test_ebay_error_text_reaches_the_seller(setup):
    _, ws, a = setup
    listing = make_listing(ws, a)
    mock_aspects()
    responses.add(responses.PUT, f"{INV}/inventory_item/A1", status=400, json={"errors": [
        {"errorId": 25001, "message": "short", "longMessage": "The condition is not valid for this category."}]})
    with pytest.raises(ChannelRequestError, match="condition is not valid"):
        Connector(a).publish(listing.pk)


# ---------- stock, price, orders, tracking ----------
@pytest.mark.django_db
@responses.activate
def test_update_stock_uses_bulk_call_and_reports_item_errors(setup, link):
    _, ws, a = setup
    lv = link(ws, a, "S1", external_id="x") if False else link(ws, a, "S1", product_ext="sku:S1", variant_ext="O5")
    responses.add(responses.POST, f"{INV}/bulk_update_price_quantity", json={"responses": [{"sku": "S1", "statusCode": 200}]})
    Connector(a).update_stock(lv.pk, 4)
    body = json.loads(responses.calls[-1].request.body)
    assert body["requests"][0] == {"sku": "S1", "shipToLocationAvailability": {"quantity": 4},
                                   "offers": [{"offerId": "O5", "availableQuantity": 4}]}
    responses.replace(responses.POST, f"{INV}/bulk_update_price_quantity", json={"responses": [
        {"sku": "S1", "statusCode": 400, "errors": [{"longMessage": "Offer not published."}]}]})
    with pytest.raises(ChannelRequestError, match="not published"):
        Connector(a).update_stock(lv.pk, 3)


@pytest.mark.django_db
@responses.activate
def test_import_orders_maps_status_lines_and_ship_by(setup):
    _, _, a = setup
    order = lambda oid, pay, cancel="NONE_REQUESTED", ful="NOT_STARTED": {  # noqa: E731
        "orderId": oid, "creationDate": "2026-12-20T10:00:00.000Z", "orderPaymentStatus": pay, "orderFulfillmentStatus": ful,
        "cancelStatus": {"cancelState": cancel}, "pricingSummary": {"total": {"value": "25.00", "currency": "USD"}},
        "lineItems": [{"lineItemId": "li1", "sku": "S1", "quantity": 2, "lineItemCost": {"value": "10.00"},
                       "taxes": [{"amount": {"value": "1.50"}}],
                       "lineItemFulfillmentInstructions": {"shipByDate": "2026-12-23T00:00:00.000Z"}}]}
    responses.add(responses.GET, f"{API}/sell/fulfillment/v1/order", json={"total": 5, "orders": [
        order("1", "PAID"), order("2", "PENDING"), order("3", "PAID", cancel="CANCELED"),
        order("4", "FULLY_REFUNDED"), order("5", "PAID", ful="FULFILLED")]})
    out = Connector(a).import_orders(since="2026-12-01T00:00:00+00:00")
    assert [(o["external_id"], o["status"]) for o in out["orders"]] == [("1", "new"), ("3", "cancelled"), ("4", "refunded"), ("5", "shipped")]
    first = out["orders"][0]
    assert first["lines"][0] == {"external_id": "li1", "sku": "S1", "quantity": 2, "price": "10.00", "tax": 1.5}
    assert first["ship_by"].isoformat().startswith("2026-12-23") and first["total"] == "25.00"
    assert "lastmodifieddate%3A%5B2026-12-01T00%3A00%3A00.000Z..%5D" in responses.calls[-1].request.url


@pytest.mark.django_db
@responses.activate
def test_send_tracking_ships_every_line(setup):
    _, _, a = setup
    responses.add(responses.GET, f"{API}/sell/fulfillment/v1/order/99", json={"lineItems": [{"lineItemId": "li1", "quantity": 2}]})
    responses.add(responses.POST, f"{API}/sell/fulfillment/v1/order/99/shipping_fulfillment", status=201)
    Connector(a).send_tracking("99", "fedex", "1Z 99-88")
    body = json.loads(responses.calls[-1].request.body)
    assert body["lineItems"] == [{"lineItemId": "li1", "quantity": 2}]
    assert body["shippingCarrierCode"] == "FedEx" and body["trackingNumber"] == "1Z9988"


# ---------- import from eBay ----------
@pytest.mark.django_db
@responses.activate
def test_import_products_groups_variations(setup):
    _, _, a = setup
    responses.add(responses.GET, f"{INV}/inventory_item", json={"total": 3, "inventoryItems": [
        {"sku": "ONE", "product": {"title": "Single", "aspects": {"Brand": ["Acme"]}, "imageUrls": ["i"]},
         "availability": {"shipToLocationAvailability": {"quantity": 3}}},
        {"sku": "R", "groupIds": ["G1"], "product": {"title": "Shirt red", "aspects": {"Colour": ["Red"]}}, "availability": {"shipToLocationAvailability": {"quantity": 1}}},
        {"sku": "B", "groupIds": ["G1"], "product": {"title": "Shirt blue", "aspects": {"Colour": ["Blue"]}}, "availability": {"shipToLocationAvailability": {"quantity": 2}}}]})
    responses.add(responses.GET, f"{INV}/inventory_item_group/G1", json={"title": "Shirt", "variesBy": {"specifications": [{"name": "Colour"}]}})
    responses.add(responses.GET, f"{INV}/offer", json={"offers": [{"offerId": "OF", "marketplaceId": "EBAY_US", "pricingSummary": {"price": {"value": "9.99"}}}]})
    products = Connector(a).import_products()
    assert [p["external_id"] for p in products] == ["sku:ONE", "G1"]
    g = products[1]
    assert g["title"] == "Shirt" and [v["options"] for v in g["variants"]] == [{"Colour": "Red"}, {"Colour": "Blue"}]
    assert g["variants"][0]["external_id"] == "OF" and g["variants"][0]["price"] == "9.99" and products[0]["brand"] == "Acme"


# ---------- taxonomy ----------
@pytest.mark.django_db
@responses.activate
def test_category_suggestions_and_aspects(setup):
    _, _, a = setup
    responses.add(responses.POST, f"{API}/identity/v1/oauth2/token", json={"access_token": "app", "expires_in": 7200})
    responses.add(responses.GET, f"{API}/commerce/taxonomy/v1/get_default_category_tree_id", json={"categoryTreeId": "0"})
    responses.add(responses.GET, f"{API}/commerce/taxonomy/v1/category_tree/0/get_category_suggestions", json={"categorySuggestions": [
        {"category": {"categoryId": "20625", "categoryName": "Mugs"},
         "categoryTreeNodeAncestors": [{"categoryName": "Kitchen"}, {"categoryName": "Home"}]}]})
    responses.add(responses.GET, f"{API}/commerce/taxonomy/v1/category_tree/0/get_item_aspects_for_category", json={"aspects": [
        {"localizedAspectName": "Brand", "aspectConstraint": {"aspectRequired": True, "aspectMode": "FREE_TEXT"}, "aspectValues": []},
        {"localizedAspectName": "Colour", "aspectConstraint": {"aspectRequired": False}, "aspectValues": [{"localizedValue": "Red"}]}]})
    con = Connector(a)
    assert con.category_suggestions("mug") == [{"id": "20625", "name": "Mugs", "path": "Home > Kitchen"}]
    aspects = con.category_aspects("20625")
    assert aspects[0]["required"] and aspects[0]["free_text"] and aspects[1]["values"] == ["Red"]


# ---------- API: connect, callback, setup, listings ----------
@pytest.mark.django_db
@responses.activate
def test_connect_and_callback_flow(auth_client, api):
    from apps.channels.models import ChannelAccount
    from urllib.parse import parse_qs, urlparse
    c, ws = auth_client()
    r = c.post("/api/v1/channels/ebay/connect/", {"marketplace": "EBAY_GB"}, format="json")
    assert r.status_code == 200
    q = parse_qs(urlparse(r.data["authorize_url"]).query)
    assert q["client_id"] == ["ebay-id"] and q["redirect_uri"] == ["Test-RuName"] and "sell.inventory" in q["scope"][0]
    responses.add(responses.POST, f"{API}/identity/v1/oauth2/token", json={"access_token": "AT", "expires_in": 7200, "refresh_token": "RT"})
    responses.add(responses.GET, "https://apiz.ebay.com/commerce/identity/v1/user/", json={"userId": "u1", "username": "seller1"})
    cb = api.get("/api/v1/channels/ebay/callback/", {"code": "c", "state": q["state"][0]})
    assert cb.status_code == 302 and "connected=ebay" in cb["Location"]
    a = ChannelAccount.objects.get(pk=r.data["account"])
    assert a.status == "connected" and a.external_key == "EBAY_GB:u1" and a.settings["ebay_user_id"] == "u1" and a.name == "seller1"
    # the same link cannot be used twice
    assert "error=" in api.get("/api/v1/channels/ebay/callback/", {"code": "c", "state": q["state"][0]})["Location"]
    # bad site, bad state
    assert c.post("/api/v1/channels/ebay/connect/", {"marketplace": "EBAY_ZZ"}, format="json").status_code == 400
    assert "error=" in api.get("/api/v1/channels/ebay/callback/", {"code": "c", "state": "junk"})["Location"]


@pytest.mark.django_db
@responses.activate
def test_reconnecting_a_known_seller_keeps_the_old_account(auth_client, make_account, api):
    from apps.channels.models import ChannelAccount
    from urllib.parse import parse_qs, urlparse
    c, ws = auth_client()
    old = make_account(ws, "ebay", key="EBAY_US:u1", marketplace="EBAY_US")
    old.status = "needs_attention"
    old.save()
    r = c.post("/api/v1/channels/ebay/connect/", {}, format="json")
    state = parse_qs(urlparse(r.data["authorize_url"]).query)["state"][0]
    responses.add(responses.POST, f"{API}/identity/v1/oauth2/token", json={"access_token": "NEW", "expires_in": 7200, "refresh_token": "RT2"})
    responses.add(responses.GET, "https://apiz.ebay.com/commerce/identity/v1/user/", json={"userId": "u1", "username": "seller1"})
    api.get("/api/v1/channels/ebay/callback/", {"code": "c", "state": state})
    assert ChannelAccount.objects.filter(channel="ebay").count() == 1
    old.refresh_from_db()
    assert old.status == "connected" and old.get_credentials()["refresh_token"] == "RT2"


@pytest.mark.django_db
@responses.activate
def test_ebay_setup_lists_policies_and_configure_saves_choices(setup):
    c, _, a = setup
    responses.add(responses.GET, f"{API}/sell/account/v1/program/get_opted_in_programs", json={"programs": [{"programType": "SELLING_POLICY_MANAGEMENT"}]})
    responses.add(responses.GET, f"{API}/sell/account/v1/fulfillment_policy", json={"fulfillmentPolicies": [{"fulfillmentPolicyId": "F1", "name": "Ship"}]})
    responses.add(responses.GET, f"{API}/sell/account/v1/payment_policy", json={"paymentPolicies": [{"paymentPolicyId": "P1", "name": "Pay"}]})
    responses.add(responses.GET, f"{API}/sell/account/v1/return_policy", json={"returnPolicies": [{"returnPolicyId": "R1", "name": "Ret"}]})
    responses.add(responses.GET, f"{INV}/location", json={"locations": [{"merchantLocationKey": "loc1", "name": "Main"}]})
    r = c.get(f"/api/v1/channels/{a.pk}/ebay-setup/")
    assert r.status_code == 200 and r.data["opted_in"] and r.data["fulfillment_policies"] == [{"id": "F1", "name": "Ship"}]
    assert r.data["locations"] == [{"id": "loc1", "name": "Main"}]
    assert c.patch(f"/api/v1/channels/{a.pk}/configure/", {"payment_policy_id": "P9"}, format="json").data["settings"]["payment_policy_id"] == "P9"


@pytest.mark.django_db
def test_listing_api_validates_and_publishes(setup, fake, monkeypatch):
    c, ws, a = setup
    product = Product.objects.create(workspace=ws, title="Mug", images=["https://img/1.jpg"])
    v = Variant.objects.create(workspace=ws, product=product, sku="A1")
    StockLevel.objects.create(workspace=ws, variant=v, on_hand=5)
    body = {"product": product.pk, "channel_account": a.pk, "content": {"title": "Blue mug", "category_id": "20625"},
            "variants": [{"variant": v.pk, "price": "12.50"}]}
    r = c.post("/api/v1/listings/", body, format="json")
    assert r.status_code == 201, r.data
    lid = r.data["id"]
    assert c.post("/api/v1/listings/", body, format="json").status_code == 400  # one listing per product and channel
    # eBay's own fields cannot be written from the browser
    assert c.patch(f"/api/v1/listings/{lid}/", {"content": {"group_key": "x"}}, format="json").status_code == 400
    # a variant of another product is refused
    other = Variant.objects.create(workspace=ws, product=Product.objects.create(workspace=ws, title="Other"), sku="Z")
    assert c.patch(f"/api/v1/listings/{lid}/", {"variants": [{"variant": other.pk}]}, format="json").status_code == 400
    monkeypatch.setattr("connectors.ebay.connector.Connector.category_aspects", lambda self, cid: [{"name": "Brand", "required": True}])
    assert c.post(f"/api/v1/listings/{lid}/validate/").data["problems"] == ["Item specific required: Brand"]
    assert c.patch(f"/api/v1/listings/{lid}/", {"content": {"title": "Blue mug", "category_id": "20625", "aspects": {"Brand": ["Acme"]}}}, format="json").status_code == 200
    assert c.post(f"/api/v1/listings/{lid}/validate/").data["ok"] is True
    # publish runs through the sync engine
    from connectors.ebay import connector as ebay_connector
    monkeypatch.setattr("sync.tasks.get_connector", lambda ch: type("C", (), {
        "__init__": lambda s, acct: None,
        "publish": lambda s, listing_id: {"listing_id": "L1", "external_id": "sku:A1", "group_key": "", "offers": {str(ListingVariant.objects.get().pk): "O1"},
                                          "quantities": {str(ListingVariant.objects.get().pk): 5}}}))
    r = c.post(f"/api/v1/listings/{lid}/publish/")
    assert r.status_code == 202
    listing = Listing.objects.get(pk=lid)
    assert listing.status == ListingStatus.LIVE and listing.external_id == "sku:A1" and listing.content["ebay_listing_id"] == "L1"
    lv = listing.variants.get()
    assert lv.external_id == "O1" and lv.quantity_sent == 5
    assert c.post(f"/api/v1/listings/{lid}/publish/").status_code == 400  # already live


@pytest.mark.django_db
def test_failed_publish_keeps_ebays_messages_on_the_listing(setup, monkeypatch):
    c, ws, a = setup
    listing = make_listing(ws, a)

    class Boom:
        def __init__(self, acct): ...
        def publish(self, listing_id):
            raise ChannelRequestError("The condition is not valid. | Missing photo.")
    monkeypatch.setattr("sync.tasks.get_connector", lambda ch: Boom)
    assert c.post(f"/api/v1/listings/{listing.pk}/publish/").status_code == 202
    listing.refresh_from_db()
    assert listing.status == ListingStatus.ERROR and listing.errors == ["The condition is not valid.", "Missing photo."]


@pytest.mark.django_db
def test_viewer_cannot_publish_and_other_workspace_cannot_see(setup, auth_client):
    from apps.workspaces.models import Role
    _, ws, a = setup
    listing = make_listing(ws, a)
    viewer, _ = auth_client("v@example.com", Role.VIEWER, ws)
    assert viewer.get("/api/v1/listings/").status_code == 200
    assert viewer.post(f"/api/v1/listings/{listing.pk}/publish/").status_code == 403
    stranger, _ = auth_client("s@example.com")
    assert stranger.get("/api/v1/listings/").data["results"] == []


# ---------- daily revision limit ----------
@pytest.mark.django_db
def test_stock_update_skipped_when_ebay_already_has_the_number(setup, link):
    from sync.engine import enqueue
    from sync.models import SyncJob
    _, ws, a = setup
    lv = link(ws, a, "S1", on_hand=6, product_ext="sku:S1", variant_ext="O1")
    lv.quantity_sent = 6
    lv.save()
    job, _ = enqueue(a, "update_stock", "k1", {"listing_variant_id": lv.pk})
    job.refresh_from_db()
    assert job.status == SyncJob.Status.SKIPPED


@pytest.mark.django_db
def test_daily_limit_waits_instead_of_calling_ebay(setup, link, monkeypatch):
    from sync import ebay
    from sync.models import SyncJob
    from sync.tasks import run_sync_job
    from apps.notifications.models import Notification
    _, ws, a = setup
    lv = link(ws, a, "S1", on_hand=6, product_ext="sku:S1", variant_ext="O1")
    for _ in range(ebay.DAILY_LIMIT):
        ebay.record(a, lv.listing_id)
    scheduled = []
    monkeypatch.setattr(run_sync_job, "apply_async", lambda **kw: scheduled.append(kw))
    from sync.engine import enqueue
    job, _ = enqueue(a, "update_stock", "k2", {"listing_variant_id": lv.pk})
    scheduled.clear()  # the first dispatch was captured too; now run it as a worker would
    run_sync_job.run(job.pk)
    job.refresh_from_db()
    assert job.status == SyncJob.Status.RETRYING and job.attempts == 0
    assert scheduled[-1]["countdown"] <= 3600 and scheduled[-1]["queue"] == "stock"
    assert Notification.objects.filter(workspace=ws, kind="sync_delayed").count() == 1


@pytest.mark.django_db
def test_stock_update_records_a_revision(setup, link, monkeypatch):
    from sync import ebay
    from sync.engine import enqueue
    _, ws, a = setup
    lv = link(ws, a, "S1", on_hand=6, product_ext="sku:S1", variant_ext="O1")

    class Ok:
        def __init__(self, acct): ...
        def update_stock(self, **kw): ...
    monkeypatch.setattr("sync.tasks.get_connector", lambda ch: Ok)
    enqueue(a, "update_stock", "k3", {"listing_variant_id": lv.pk})
    lv.refresh_from_db()
    a.refresh_from_db()
    assert lv.quantity_sent == 6 and ebay.used_today(a, lv.listing_id) == 1


# ---------- account deletion notice ----------
URL = "/api/v1/webhooks/ebay/account-deletion/"


def test_challenge_response(api, settings):
    r = api.get(URL, {"challenge_code": "abc123"})
    expected = hashlib.sha256(("abc123" + settings.EBAY_VERIFICATION_TOKEN + "https://api.example.com/api/v1/webhooks/ebay/account-deletion/").encode()).hexdigest()
    assert r.status_code == 200 and r.json() == {"challengeResponse": expected}
    assert api.get(URL).status_code == 400


@pytest.fixture
def signed():
    """Returns (post, key_id): post(body_dict) sends a notice signed with a key eBay "published"."""
    private = ec.generate_private_key(ec.SECP256R1())
    pem = private.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo).decode()
    return private, "".join(pem.strip().splitlines()[1:-1])


def sign_header(private, body, kid="kid1"):
    sig = base64.b64encode(private.sign(body, ec.ECDSA(hashes.SHA1()))).decode()
    return base64.b64encode(json.dumps({"alg": "ecdsa", "kid": kid, "signature": sig, "digest": "SHA1"}).encode()).decode()


NOTICE = {"metadata": {"topic": "MARKETPLACE_ACCOUNT_DELETION"}, "notification": {"notificationId": "n1", "data": {"username": "seller1", "userId": "u1", "eiasToken": "e"}}}


@pytest.mark.django_db
@responses.activate
def test_verified_deletion_notice_removes_the_account(setup, api, signed):
    from apps.audit.models import AuditLog
    from apps.channels.models import ChannelAccount
    _, ws, a = setup
    a.settings["ebay_user_id"] = "u1"
    a.save()
    keep = ChannelAccount.objects.create(workspace=ws, channel="ebay", external_key="EBAY_US:u2", settings={"ebay_user_id": "u2"})
    private, key = signed
    responses.add(responses.POST, f"{API}/identity/v1/oauth2/token", json={"access_token": "app", "expires_in": 7200})
    responses.add(responses.GET, f"{API}/commerce/notification/v1/public_key/kid1", json={"algorithm": "ECDSA", "digest": "SHA1", "key": key})
    body = json.dumps(NOTICE).encode()
    r = api.post(URL, body, content_type="application/json", HTTP_X_EBAY_SIGNATURE=sign_header(private, body))
    assert r.status_code == 200
    assert not ChannelAccount.objects.filter(pk=a.pk).exists() and ChannelAccount.objects.filter(pk=keep.pk).exists()
    assert AuditLog.objects.filter(action="ebay.account_deleted").exists()


@pytest.mark.django_db
@responses.activate
def test_unverified_deletion_notices_do_nothing(setup, api, signed):
    from apps.channels.models import ChannelAccount
    _, ws, a = setup
    a.settings["ebay_user_id"] = "u1"
    a.save()
    private, key = signed
    other = ec.generate_private_key(ec.SECP256R1())
    responses.add(responses.POST, f"{API}/identity/v1/oauth2/token", json={"access_token": "app", "expires_in": 7200})
    responses.add(responses.GET, f"{API}/commerce/notification/v1/public_key/kid1", json={"digest": "SHA1", "key": key})
    body = json.dumps(NOTICE).encode()
    for header in ("", "not-base64!!", sign_header(other, body), sign_header(private, body + b" ")):
        assert api.post(URL, body, content_type="application/json", HTTP_X_EBAY_SIGNATURE=header).status_code == 412
    # a key id with odd characters is never looked up
    assert api.post(URL, body, content_type="application/json", HTTP_X_EBAY_SIGNATURE=sign_header(private, body, kid="../x")).status_code == 412
    assert ChannelAccount.objects.filter(pk=a.pk).exists()
