import json
from urllib.parse import parse_qs, urlparse

import pytest
import responses

from apps.catalog.models import Product, Variant
from apps.listings.models import Listing, ListingStatus, ListingVariant
from apps.stock.models import StockLevel
from connectors.amazon.connector import Connector, valid_callback_uri
from connectors.http import ChannelAuthError, ChannelRequestError

NA = "https://sellingpartnerapi-na.amazon.com"
LWA = "https://api.amazon.com/auth/o2/token"
ITEMS = f"{NA}/listings/2021-08-01/items/A1SELLER"


@pytest.fixture
def setup(auth_client, make_account):
    c, ws = auth_client()
    a = make_account(ws, "amazon", marketplace="US")
    return c, ws, a


def make_listing(ws, a, skus=("A1",), price="10.00", gtin="", **content):
    product = Product.objects.create(workspace=ws, title="Mug", brand="Acme", images=["https://img/1.jpg", "https://img/2.jpg"])
    listing = Listing.objects.create(workspace=ws, product=product, channel_account=a, content={
        "title": "Blue mug", "description": "Nice", "product_type": "MUG", "bullets": ["Holds coffee"], **content})
    for i, sku in enumerate(skus):
        v = Variant.objects.create(workspace=ws, product=product, sku=sku, gtin=gtin, options={"Colour": f"c{i}"} if len(skus) > 1 else {})
        StockLevel.objects.create(workspace=ws, variant=v, on_hand=7)
        ListingVariant.objects.create(listing=listing, variant=v, channel_sku=sku, price=price)
    return listing


def mock_definition(required=("item_name", "brand", "color")):
    responses.add(responses.GET, f"{NA}/definitions/2020-09-01/productTypes/MUG", json={
        "schema": {"link": {"resource": "https://selling-partner-api-prod.s3.amazonaws.com/schema.json", "verb": "GET"}}})
    responses.add(responses.GET, "https://selling-partner-api-prod.s3.amazonaws.com/schema.json", json={
        "required": list(required), "properties": {n: {"title": n.title()} for n in list(required) + ["material"]}})


# ---------- connecting ----------
def test_callback_uri_must_be_seller_central():
    assert valid_callback_uri("https://sellercentral.amazon.com/apps/authorize/confirm/abc")
    assert valid_callback_uri("https://sellercentral-europe.amazon.com/x")
    assert valid_callback_uri("https://sellercentral.amazon.co.uk/x")
    for bad in ("http://sellercentral.amazon.com/x", "https://evil.com/", "https://sellercentral.amazon.com.evil.com/",
                "https://sellercentral.amazon.com@evil.com/", "https://evil.com/sellercentral.amazon.com", "", "https://sellercentral.amazon.com:8443/x"):
        assert not valid_callback_uri(bad), bad


@pytest.mark.django_db
@responses.activate
def test_full_connect_flow(auth_client, api):
    from apps.channels.models import ChannelAccount
    c, ws = auth_client()
    # 1. the seller is sent to Seller Central
    r = c.post("/api/v1/channels/amazon/connect/", {"marketplace": "DE"}, format="json")
    u = urlparse(r.data["authorize_url"])
    assert u.netloc == "sellercentral-europe.amazon.com" and u.path == "/apps/authorize/consent"
    assert parse_qs(u.query)["application_id"] == ["amzn1.sellerapps.app.test"]
    # 2. Amazon sends them to our login page, which asks us to send them back
    d = {"marketplace": "DE", "amazon_callback_uri": "https://sellercentral-europe.amazon.com/apps/authorize/confirm/x",
         "amazon_state": "amz-state", "selling_partner_id": "A1SELLER"}
    r = c.post("/api/v1/channels/amazon/connect/", d, format="json")
    q = parse_qs(urlparse(r.data["redirect_url"]).query)
    assert r.data["redirect_url"].startswith("https://sellercentral-europe.amazon.com/apps/authorize/confirm/x?")
    assert q["amazon_state"] == ["amz-state"] and q["redirect_uri"] == ["https://api.example.com/api/v1/channels/amazon/callback/"]
    # 3. Amazon sends the seller to our callback with a code
    responses.add(responses.POST, LWA, json={"refresh_token": "Atzr|RT", "access_token": "AT", "expires_in": 3600})
    cb = api.get("/api/v1/channels/amazon/callback/", {"state": q["state"][0], "selling_partner_id": "A1SELLER", "spapi_oauth_code": "code1"})
    assert cb.status_code == 302 and "connected=amazon" in cb["Location"]
    a = ChannelAccount.objects.get(pk=r.data["account"])
    assert a.status == "connected" and a.external_key == "DE:A1SELLER" and a.get_credentials()["refresh_token"] == "Atzr|RT"
    sent = parse_qs(responses.calls[0].request.body)
    assert sent["grant_type"] == ["authorization_code"] and sent["code"] == ["code1"] and sent["client_secret"] == ["amz-secret"]
    # the link works once, and only for the seller it was made for
    assert "error=" in api.get("/api/v1/channels/amazon/callback/", {"state": q["state"][0], "selling_partner_id": "A1SELLER", "spapi_oauth_code": "c"})["Location"]


@pytest.mark.django_db
def test_connect_rejects_bad_input(auth_client, api):
    from apps.channels.models import ChannelAccount
    from apps.channels.services import make_state
    c, ws = auth_client()
    ok = {"amazon_callback_uri": "https://sellercentral.amazon.com/x", "amazon_state": "s", "selling_partner_id": "A1SELLER"}
    assert c.post("/api/v1/channels/amazon/connect/", {"marketplace": "ZZ"}, format="json").status_code == 400
    assert c.post("/api/v1/channels/amazon/connect/", {**ok, "amazon_callback_uri": "https://evil.com/x"}, format="json").status_code == 400
    assert c.post("/api/v1/channels/amazon/connect/", {**ok, "selling_partner_id": "bad id!"}, format="json").status_code == 400
    assert not ChannelAccount.objects.filter(channel="amazon").exists()
    # a callback for a different seller than the link was made for is refused
    a = ChannelAccount.objects.create(workspace=ws, channel="amazon", external_key="US:A1SELLER", settings={"marketplace": "US"})
    r = api.get("/api/v1/channels/amazon/callback/", {"state": make_state(a), "selling_partner_id": "A2OTHER", "spapi_oauth_code": "c"})
    assert "error=" in r["Location"]


@pytest.mark.django_db
@responses.activate
def test_access_token_refresh_and_revoked_access(setup):
    _, _, a = setup
    a.set_credentials({"refresh_token": "RT", "access_token": "old", "expires_at": 0, "selling_partner_id": "A1SELLER"})
    a.save()
    responses.add(responses.POST, LWA, json={"access_token": "new", "expires_in": 3600})
    assert Connector(a).access_token() == "new"
    responses.replace(responses.POST, LWA, status=400, json={"error": "invalid_grant"})
    a.set_credentials({"refresh_token": "RT", "access_token": "old", "expires_at": 0})
    with pytest.raises(ChannelAuthError):
        Connector(a).access_token()


# ---------- publishing ----------
@pytest.mark.django_db
@responses.activate
def test_publish_sends_each_sku_with_full_attributes(setup):
    _, ws, a = setup
    listing = make_listing(ws, a, gtin="0123456789012", attributes={"color": "Blue"})
    mock_definition()
    responses.add(responses.PUT, f"{ITEMS}/A1", json={"status": "ACCEPTED", "submissionId": "s", "issues": []})
    out = Connector(a).publish(listing.pk)
    assert out["external_id"] == "sku:A1" and out["quantities"] == {str(listing.variants.get().pk): 7}
    put = [c for c in responses.calls if c.request.method == "PUT"][0].request
    assert parse_qs(urlparse(put.url).query)["marketplaceIds"] == ["ATVPDKIKX0DER"]
    assert put.headers["x-amz-access-token"] == "amz-at"
    body = json.loads(put.body)
    at = body["attributes"]
    assert body["productType"] == "MUG" and body["requirements"] == "LISTING"
    assert at["item_name"][0]["value"] == "Blue mug" and at["brand"][0]["value"] == "Acme" and at["color"][0]["value"] == "Blue"
    assert at["purchasable_offer"][0]["our_price"][0]["schedule"][0]["value_with_tax"] == 10.0
    assert at["fulfillment_availability"] == [{"fulfillment_channel_code": "DEFAULT", "quantity": 7}]
    assert at["main_product_image_locator"][0]["media_location"] == "https://img/1.jpg" and at["other_product_image_locator_1"]
    assert at["externally_assigned_product_identifier"] == [{"type": "ean", "value": "0123456789012", "marketplace_id": "ATVPDKIKX0DER"}]
    assert "supplier_declared_has_product_identifier_exemption" not in at


@pytest.mark.django_db
@responses.activate
def test_no_barcode_declares_the_identifier_exemption_and_variants_are_separate_skus(setup):
    _, ws, a = setup
    listing = make_listing(ws, a, skus=("A1", "A2"), attributes={"color": "x"})
    mock_definition()
    for sku in ("A1", "A2"):
        responses.add(responses.PUT, f"{ITEMS}/{sku}", json={"status": "ACCEPTED", "issues": []})
    out = Connector(a).publish(listing.pk)
    assert out["external_id"] == f"amz{listing.pk}a{a.pk}" and sorted(out["skus"].values()) == ["A1", "A2"]
    puts = [json.loads(c.request.body) for c in responses.calls if c.request.method == "PUT"]
    assert all(p["attributes"]["supplier_declared_has_product_identifier_exemption"][0]["value"] is True for p in puts)
    assert puts[0]["attributes"]["colour"][0]["value"] == "c0"  # an option with no mapping uses its own lower-case name


@pytest.mark.django_db
@responses.activate
def test_invalid_submission_reports_amazons_messages(setup):
    _, ws, a = setup
    listing = make_listing(ws, a, attributes={"color": "Blue"})
    mock_definition()
    responses.add(responses.PUT, f"{ITEMS}/A1", json={"status": "INVALID", "issues": [
        {"severity": "ERROR", "message": "'color' is required."}, {"severity": "WARNING", "message": "meh"}]})
    with pytest.raises(ChannelRequestError, match="A1: 'color' is required."):
        Connector(a).publish(listing.pk)


@pytest.mark.django_db
@responses.activate
def test_missing_required_attributes_and_local_problems_stop_publishing(setup):
    _, ws, a = setup
    listing = make_listing(ws, a)
    mock_definition(required=("item_name", "color", "material"))
    with pytest.raises(ChannelRequestError) as e:
        Connector(a).publish(listing.pk)
    assert "Color (color)" in str(e.value) and "Material (material)" in str(e.value) and "brand" not in str(e.value).lower().replace("acme", "")
    bad = make_listing(ws, a, skus=("X" * 41,), price="0", product_type="", title="")
    with pytest.raises(ChannelRequestError) as e2:
        Connector(a).publish(bad.pk)
    assert "product type" in str(e2.value) and "40 characters" in str(e2.value) and "price above zero" in str(e2.value)


@pytest.mark.django_db
@responses.activate
def test_schema_must_come_from_amazon(setup):
    _, _, a = setup
    responses.add(responses.GET, f"{NA}/definitions/2020-09-01/productTypes/MUG", json={"schema": {"link": {"resource": "https://internal.example/x"}}})
    with pytest.raises(ChannelRequestError):
        Connector(a).product_type_attributes("MUG")


@pytest.mark.django_db
@responses.activate
def test_product_type_search_and_attribute_list(setup):
    _, _, a = setup
    responses.add(responses.GET, f"{NA}/definitions/2020-09-01/productTypes", json={"productTypes": [{"name": "MUG", "displayName": "Mug"}]})
    assert Connector(a).product_type_search("mug") == [{"name": "MUG", "display_name": "Mug"}]
    mock_definition()
    attrs = Connector(a).product_type_attributes("MUG")
    assert [(x["name"], x["required"], x["managed"]) for x in attrs] == [
        ("item_name", True, True), ("brand", True, True), ("color", True, False), ("material", False, False)]


@pytest.mark.django_db
@responses.activate
def test_check_listing_states(setup):
    _, ws, a = setup
    listing = make_listing(ws, a)
    con = Connector(a)
    responses.add(responses.GET, f"{ITEMS}/A1", status=404, json={"errors": [{"code": "NOT_FOUND", "message": "nope"}]})
    assert con.check_listing(listing.pk)["state"] == "pending"
    responses.replace(responses.GET, f"{ITEMS}/A1", json={"summaries": [{"status": ["BUYABLE", "DISCOVERABLE"]}], "issues": []})
    assert con.check_listing(listing.pk) == {"state": "live", "errors": []}
    responses.replace(responses.GET, f"{ITEMS}/A1", json={"summaries": [{"status": []}], "issues": [{"severity": "ERROR", "message": "Image too small."}]})
    assert con.check_listing(listing.pk) == {"state": "error", "errors": ["A1: Image too small."]}


@pytest.mark.django_db
@responses.activate
def test_end_listing_deletes_skus_and_ignores_already_gone(setup):
    _, ws, a = setup
    listing = make_listing(ws, a, skus=("A1", "A2"))
    responses.add(responses.DELETE, f"{ITEMS}/A1", json={"status": "ACCEPTED"})
    responses.add(responses.DELETE, f"{ITEMS}/A2", status=404, json={"errors": [{"message": "gone"}]})
    Connector(a).end_listing(listing.pk)
    assert [c.request.method for c in responses.calls] == ["DELETE", "DELETE"]


# ---------- stock, price ----------
@pytest.mark.django_db
@responses.activate
def test_update_stock_and_price_patch_the_listing(setup, link):
    _, ws, a = setup
    lv = link(ws, a, "S1", product_ext="sku:S1", variant_ext="S1")
    responses.add(responses.PATCH, f"{ITEMS}/S1", json={"status": "ACCEPTED", "issues": []})
    Connector(a).update_stock(lv.pk, 4)
    assert json.loads(responses.calls[-1].request.body)["patches"] == [
        {"op": "replace", "path": "/attributes/fulfillment_availability", "value": [{"fulfillment_channel_code": "DEFAULT", "quantity": 4}]}]
    Connector(a).update_price(lv.pk, "12.5")
    p = json.loads(responses.calls[-1].request.body)["patches"][0]
    assert p["path"] == "/attributes/purchasable_offer" and p["value"][0]["our_price"][0]["schedule"][0]["value_with_tax"] == 12.5
    responses.replace(responses.PATCH, f"{ITEMS}/S1", json={"status": "INVALID", "issues": [{"severity": "ERROR", "message": "Bad quantity."}]})
    with pytest.raises(ChannelRequestError, match="Bad quantity"):
        Connector(a).update_stock(lv.pk, 3)


@pytest.mark.django_db
@responses.activate
def test_fba_stock_is_never_overwritten(setup, link):
    from sync.engine import enqueue
    from sync.models import SyncJob
    _, ws, a = setup
    lv = link(ws, a, "F1", product_ext="sku:F1", variant_ext="F1")
    lv.inventory_item_id = "FBA"
    lv.save()
    with pytest.raises(ChannelRequestError, match="FBA"):
        Connector(a).update_stock(lv.pk, 4)
    job, _ = enqueue(a, "update_stock", "fba1", {"listing_variant_id": lv.pk})
    job.refresh_from_db()
    assert job.status == SyncJob.Status.SKIPPED and len(responses.calls) == 0


# ---------- import ----------
@pytest.mark.django_db
@responses.activate
def test_import_pages_and_marks_fba(setup):
    _, _, a = setup
    item = lambda sku, avail: {"sku": sku, "summaries": [{"marketplaceId": "ATVPDKIKX0DER", "itemName": f"Item {sku}", "mainImage": {"link": "https://i/1.jpg"}}],  # noqa: E731
                               "offers": [{"marketplaceId": "ATVPDKIKX0DER", "price": {"amount": "9.99"}}], "fulfillmentAvailability": avail}
    responses.add(responses.GET, ITEMS, json={"items": [item("M1", [{"fulfillmentChannelCode": "DEFAULT", "quantity": 5}])], "pagination": {"nextToken": "t2"}})
    responses.add(responses.GET, ITEMS, json={"items": [item("F1", [{"fulfillmentChannelCode": "AMAZON_NA", "quantity": 20}]), item("N1", [])]})
    products = Connector(a).import_products()
    v = {p["variants"][0]["sku"]: p["variants"][0] for p in products}
    assert v["M1"]["quantity"] == 5 and v["M1"]["inventory_item_id"] == "" and v["M1"]["price"] == "9.99"
    assert v["F1"]["quantity"] is None and v["F1"]["inventory_item_id"] == "FBA"
    assert v["N1"]["quantity"] is None and v["N1"]["inventory_item_id"] == ""
    assert parse_qs(urlparse(responses.calls[1].request.url).query)["pageToken"] == ["t2"]
    assert products[0]["external_id"] == "sku:M1" and products[0]["images"] == ["https://i/1.jpg"]


# ---------- orders ----------
@pytest.mark.django_db
@responses.activate
def test_import_orders_maps_status_skips_pending_and_fba(setup):
    _, _, a = setup
    o = lambda oid, status, ch="MFN": {"AmazonOrderId": oid, "PurchaseDate": "2026-12-20T10:00:00Z", "OrderStatus": status,  # noqa: E731
                                       "FulfillmentChannel": ch, "LatestShipDate": "2026-12-23T00:00:00Z", "OrderTotal": {"CurrencyCode": "USD", "Amount": "25.00"}}
    responses.add(responses.GET, f"{NA}/orders/v0/orders", json={"payload": {"Orders": [o("1-1", "Unshipped"), o("1-2", "Pending")], "NextToken": "nt"}})
    responses.add(responses.GET, f"{NA}/orders/v0/orders", json={"payload": {"Orders": [o("1-3", "Canceled"), o("1-4", "Shipped"), o("1-5", "Unshipped", "AFN")]}})
    for oid in ("1-1", "1-3", "1-4"):
        responses.add(responses.GET, f"{NA}/orders/v0/orders/{oid}/orderItems", json={"payload": {"OrderItems": [
            {"OrderItemId": "i1", "SellerSKU": "S1", "QuantityOrdered": 2, "ItemPrice": {"Amount": "10.00"}, "ItemTax": {"Amount": "0.80"}}]}})
    out = Connector(a).import_orders(since="2026-12-01T00:00:00+00:00")
    assert [(x["external_id"], x["status"]) for x in out["orders"]] == [("1-1", "new"), ("1-3", "cancelled"), ("1-4", "shipped")]
    first = out["orders"][0]
    assert first["lines"] == [{"external_id": "i1", "sku": "S1", "quantity": 2, "price": "10.00", "tax": "0.80"}]
    assert first["ship_by"].isoformat().startswith("2026-12-23") and first["total"] == "25.00"
    q1, q2 = (parse_qs(urlparse(responses.calls[i].request.url).query) for i in (0, 2))
    assert q1["LastUpdatedAfter"] == ["2026-12-01T00:00:00Z"] and q1["MarketplaceIds"] == ["ATVPDKIKX0DER"]
    assert q2 == {"NextToken": ["nt"]} or "NextToken" in q2


@pytest.mark.django_db
@responses.activate
def test_send_tracking_confirms_shipment(setup):
    _, _, a = setup
    responses.add(responses.GET, f"{NA}/orders/v0/orders/1-1/orderItems", json={"payload": {"OrderItems": [{"OrderItemId": "i1", "QuantityOrdered": 2}]}})
    responses.add(responses.POST, f"{NA}/orders/v0/orders/1-1/shipmentConfirmation", status=204)
    Connector(a).send_tracking("1-1", "ups", "1Z 99-88")
    pd = json.loads(responses.calls[-1].request.body)["packageDetail"]
    assert pd["carrierCode"] == "UPS" and pd["trackingNumber"] == "1Z9988" and pd["orderItems"] == [{"orderItemId": "i1", "quantity": 2}]
    Connector(a).send_tracking("1-1", "Local Courier", "AB1")
    pd = json.loads(responses.calls[-1].request.body)["packageDetail"]
    assert pd["carrierCode"] == "Other" and pd["carrierName"] == "Local Courier"


# ---------- listing API and review loop ----------
@pytest.mark.django_db
def test_listing_api_and_review_to_live(setup, monkeypatch):
    from sync.tasks import check_amazon_listings
    c, ws, a = setup
    product = Product.objects.create(workspace=ws, title="Mug", brand="Acme", images=["https://i/1.jpg"])
    v = Variant.objects.create(workspace=ws, product=product, sku="A1")
    StockLevel.objects.create(workspace=ws, variant=v, on_hand=5)
    body = {"product": product.pk, "channel_account": a.pk, "variants": [{"variant": v.pk, "price": "9.00"}],
            "content": {"title": "Blue mug", "product_type": "MUG", "attributes": {"color": "Blue"}, "bullets": ["x"]}}
    r = c.post("/api/v1/listings/", body, format="json")
    assert r.status_code == 201, r.data
    lid = r.data["id"]
    assert c.patch(f"/api/v1/listings/{lid}/", {"content": {"bullets": "not a list"}}, format="json").status_code == 400
    monkeypatch.setattr("connectors.amazon.connector.Connector.remote_problems", lambda self, listing: ["Amazon needs the attribute: Material (material)"])
    assert c.post(f"/api/v1/listings/{lid}/validate/").data["problems"] == ["Amazon needs the attribute: Material (material)"]
    monkeypatch.setattr("connectors.amazon.connector.Connector.remote_problems", lambda self, listing: [])
    assert c.post(f"/api/v1/listings/{lid}/validate/").data["ok"] is True

    state = {"check": "pending"}

    class Fake:
        def __init__(self, acct): ...
        def publish(self, listing_id):
            lv = ListingVariant.objects.get()
            return {"external_id": "sku:A1", "skus": {str(lv.pk): "A1"}, "quantities": {str(lv.pk): 5}}
        def check_listing(self, listing_id):
            return {"state": state["check"], "errors": ["A1: Image too small."] if state["check"] == "error" else []}
    monkeypatch.setattr("sync.tasks.get_connector", lambda ch: Fake)
    assert c.post(f"/api/v1/listings/{lid}/publish/").status_code == 202
    listing = Listing.objects.get(pk=lid)
    assert listing.status == ListingStatus.IN_REVIEW and listing.external_id == "sku:A1" and listing.variants.get().quantity_sent == 5
    import time
    monkeypatch.setattr(time, "time", lambda: 1_000_000)
    check_amazon_listings()  # still reviewing
    assert Listing.objects.get(pk=lid).status == ListingStatus.IN_REVIEW
    state["check"] = "live"
    monkeypatch.setattr(time, "time", lambda: 2_000_000)
    check_amazon_listings()
    assert Listing.objects.get(pk=lid).status == ListingStatus.LIVE


@pytest.mark.django_db
def test_review_errors_land_on_the_listing(setup, monkeypatch):
    from sync.tasks import check_amazon_listings
    _, ws, a = setup
    listing = make_listing(ws, a)
    listing.status = ListingStatus.IN_REVIEW
    listing.save()

    class Fake:
        def __init__(self, acct): ...
        def check_listing(self, listing_id):
            return {"state": "error", "errors": ["A1: Image too small."]}
    monkeypatch.setattr("sync.tasks.get_connector", lambda ch: Fake)
    check_amazon_listings()
    listing.refresh_from_db()
    assert listing.status == ListingStatus.ERROR and listing.errors == ["A1: Image too small."]


@pytest.mark.django_db
def test_stock_changed_during_review_is_sent_when_it_goes_live(setup, monkeypatch):
    from sync.tasks import check_amazon_listings
    _, ws, a = setup
    listing = make_listing(ws, a)
    lv = listing.variants.get()
    lv.quantity_sent = 3  # stock was 3 when we published, now 7
    lv.save()
    listing.status = ListingStatus.IN_REVIEW
    listing.save()
    sent = []

    class Fake:
        def __init__(self, acct): ...
        def check_listing(self, listing_id):
            return {"state": "live", "errors": []}
        def update_stock(self, listing_variant_id, quantity):
            sent.append(quantity)
    monkeypatch.setattr("sync.tasks.get_connector", lambda ch: Fake)
    check_amazon_listings()
    assert sent == [7]


@pytest.mark.django_db
@responses.activate
def test_channel_endpoints_for_product_types(setup):
    c, _, a = setup
    responses.add(responses.GET, f"{NA}/definitions/2020-09-01/productTypes", json={"productTypes": [{"name": "MUG", "displayName": "Mug"}]})
    assert c.get(f"/api/v1/channels/{a.pk}/amazon-product-types/", {"q": "mug"}).data == [{"name": "MUG", "display_name": "Mug"}]
    assert c.get(f"/api/v1/channels/{a.pk}/amazon-attributes/", {"product_type": "mug; drop"}).status_code == 400
    assert c.get(f"/api/v1/channels/{a.pk}/amazon-product-types/", {"q": "m"}).status_code == 400
