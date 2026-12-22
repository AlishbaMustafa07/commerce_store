import json

import pytest
import requests
import responses

from connectors.http import ChannelAuthError, ChannelRequestError, RateLimited, assert_public_https_url
from connectors.shopify.connector import Connector as Shopify
from connectors.shopify.connector import valid_shop
from connectors.woocommerce.connector import Connector as Woo
from connectors.woocommerce.connector import normalize_store_url

WC = "https://shop.example.com/wp-json/wc/v3"
GQL = "https://demo.myshopify.com/admin/api/2026-10/graphql.json"


# ---------- safety checks ----------
@pytest.mark.parametrize("url", ["http://shop.example.com", "https://localhost", "https://127.0.0.1", "https://10.0.0.5",
                                 "https://169.254.169.254", "https://[::1]", "ftp://x.com", "https://"])
def test_store_addresses_must_be_public_https(url):
    with pytest.raises(ChannelRequestError):
        assert_public_https_url(url)


def test_normalize_store_url():
    assert normalize_store_url("shop.example.com/") == "https://shop.example.com"
    assert normalize_store_url("https://shop.example.com/blog/") == "https://shop.example.com/blog"
    with pytest.raises(ChannelRequestError):
        normalize_store_url("http://shop.example.com")


def test_shop_domain_check():
    assert valid_shop("my-shop.myshopify.com")
    assert not valid_shop("evil.com/my-shop.myshopify.com")
    assert not valid_shop("my-shop.myshopify.com.evil.com")
    assert not valid_shop("")


# ---------- WooCommerce ----------
@pytest.fixture
def woo(auth_client, make_account):
    _, ws = auth_client()
    return Woo(make_account(ws, "woocommerce"))


@responses.activate
def test_woo_import_products_simple_and_variable(woo):
    responses.get(f"{WC}/products", json=[
        {"id": 10, "type": "simple", "name": "Mug", "description": "<p>Nice</p>", "sku": "MUG-1", "regular_price": "9.99",
         "manage_stock": True, "stock_quantity": 7, "images": [{"src": "https://x/img.jpg"}], "tags": [{"name": "kitchen"}],
         "attributes": [], "brands": [{"name": "Acme"}], "global_unique_id": "4006381333931", "weight": "0.3"},
        {"id": 20, "type": "variable", "name": "Shirt", "description": "", "sku": "", "images": [], "tags": []},
        {"id": 30, "type": "grouped", "name": "Bundle", "images": [], "tags": []},
    ])
    responses.get(f"{WC}/products/20/variations", json=[
        {"id": 21, "sku": "SH-R", "regular_price": "20", "manage_stock": True, "stock_quantity": 3,
         "attributes": [{"name": "Colour", "option": "Red"}]},
        {"id": 22, "sku": "SH-B", "regular_price": "20", "manage_stock": False, "stock_quantity": None,
         "attributes": [{"name": "Colour", "option": "Blue"}]},
    ])
    products = woo.import_products()
    assert [p["external_id"] for p in products] == ["10", "20"]  # grouped products are skipped
    mug, shirt = products
    assert mug["brand"] == "Acme" and mug["tags"] == ["kitchen"] and mug["images"] == ["https://x/img.jpg"]
    assert mug["variants"][0] | {} == {"external_id": "", "inventory_item_id": "", "sku": "MUG-1", "gtin": "4006381333931",
                                       "price": "9.99", "quantity": 7, "options": {}, "weight": "0.3"}
    assert [(v["external_id"], v["sku"], v["quantity"], v["options"]) for v in shirt["variants"]] == [
        ("21", "SH-R", 3, {"Colour": "Red"}), ("22", "SH-B", None, {"Colour": "Blue"})]
    assert responses.calls[0].request.headers["Authorization"].startswith("Basic ")


@responses.activate
def test_woo_pages_through_all_products(woo):
    page = lambda start: [{"id": i, "type": "simple", "name": "p", "sku": f"S{i}", "images": [], "tags": []} for i in range(start, start + 100)]  # noqa: E731
    responses.get(f"{WC}/products", json=page(1))
    responses.get(f"{WC}/products", json=page(101)[:5])
    assert len(woo.import_products()) == 105


@responses.activate
def test_woo_update_stock_and_price(woo, link):
    lv_simple = link(woo.account.workspace, woo.account, "A", product_ext="10")
    lv_var = link(woo.account.workspace, woo.account, "B", product_ext="20", variant_ext="21")
    responses.put(f"{WC}/products/10", json={})
    responses.put(f"{WC}/products/20/variations/21", json={})
    woo.update_stock(lv_simple.pk, 5)
    woo.update_price(lv_var.pk, "12.50")
    assert json.loads(responses.calls[0].request.body) == {"manage_stock": True, "stock_quantity": 5}
    assert json.loads(responses.calls[1].request.body) == {"regular_price": "12.50"}


@responses.activate
def test_woo_orders_map_status_and_skip_unpaid(woo):
    base = {"currency": "USD", "total": "30.00", "date_created_gmt": "2026-12-20T10:00:00", "line_items": [
        {"id": 1, "sku": "MUG-1", "quantity": 2, "price": 15, "total_tax": "0.00"}]}
    responses.get(f"{WC}/orders", json=[
        {**base, "id": 1, "number": "1", "status": "processing"}, {**base, "id": 2, "number": "2", "status": "completed"},
        {**base, "id": 3, "number": "3", "status": "cancelled"}, {**base, "id": 4, "number": "4", "status": "refunded"},
        {**base, "id": 5, "number": "5", "status": "pending"}, {**base, "id": 6, "number": "6", "status": "failed"},
    ])
    result = woo.import_orders(since="2026-12-01T00:00:00+00:00")
    assert [(o["external_id"], o["status"]) for o in result["orders"]] == [("1", "new"), ("2", "shipped"), ("3", "cancelled"), ("4", "refunded")]
    assert result["orders"][0]["lines"][0] == {"external_id": "1", "sku": "MUG-1", "quantity": 2, "price": 15, "tax": "0.00"}
    assert "modified_after=2026-12-01" in responses.calls[0].request.url


@responses.activate
def test_woo_send_tracking_adds_note_then_completes(woo):
    responses.post(f"{WC}/orders/7/notes", json={})
    responses.put(f"{WC}/orders/7", json={})
    woo.send_tracking("7", "UPS", "1Z999")
    note = json.loads(responses.calls[0].request.body)
    assert "UPS" in note["note"] and "1Z999" in note["note"] and note["customer_note"] is True
    assert json.loads(responses.calls[1].request.body) == {"status": "completed"}


@responses.activate
def test_woo_errors_are_explained(woo):
    responses.get(f"{WC}/products", status=401)
    with pytest.raises(ChannelAuthError):
        woo.import_products()
    responses.replace(responses.GET, f"{WC}/products", status=403)
    with pytest.raises(ChannelAuthError, match="firewall"):
        woo.import_products()
    responses.replace(responses.GET, f"{WC}/products", body=requests.exceptions.SSLError("bad cert"))
    with pytest.raises(ChannelRequestError, match="certificate"):
        woo.import_products()
    responses.replace(responses.GET, f"{WC}/products", status=301)
    with pytest.raises(ChannelRequestError, match="redirected"):
        woo.import_products()
    responses.replace(responses.GET, f"{WC}/products", status=429, headers={"Retry-After": "12"})
    with pytest.raises(RateLimited) as e:
        woo.import_products()
    assert e.value.retry_after == 12


def test_woo_connect_url(woo):
    url = woo.connect(store_url="https://shop.example.com", state="STATE", return_url="https://app/x", callback_url="https://api/cb")
    assert url.startswith("https://shop.example.com/wc-auth/v1/authorize?")
    assert "scope=read_write" in url and "user_id=STATE" in url and "callback_url=https%3A%2F%2Fapi%2Fcb" in url


# ---------- Shopify ----------
@pytest.fixture
def shop(auth_client, make_account):
    _, ws = auth_client()
    return Shopify(make_account(ws, "shopify", locations=["loc1"], write_location="loc1"))


def gql_reply(**by_marker):
    """Answers GraphQL requests by looking for a marker word in the query."""
    def cb(request):
        body = json.loads(request.body)
        for marker, data in by_marker.items():
            if marker in body["query"]:
                payload = data(body["variables"]) if callable(data) else data
                return 200, {}, json.dumps(payload)
        return 200, {}, json.dumps({"errors": [{"message": "unexpected query"}]})
    responses.add_callback(responses.POST, GQL, callback=cb, content_type="application/json")


def variant(vid, sku, qty_by_location, pid="gid://shopify/Product/1", colour="Red"):
    return {"id": vid, "sku": sku, "barcode": "", "price": "10.00", "selectedOptions": [{"name": "Colour", "value": colour}, {"name": "Title", "value": colour}],
            "product": {"id": pid, "title": "Shirt", "descriptionHtml": "<p>x</p>", "vendor": "Acme", "tags": ["new"],
                        "featuredMedia": {"preview": {"image": {"url": "https://x/i.jpg"}}}},
            "inventoryItem": {"id": f"inv-{sku}", "inventoryLevels": {"nodes": [
                {"location": {"id": loc}, "quantities": [{"quantity": q}]} for loc, q in qty_by_location.items()]}}}


@responses.activate
def test_shopify_import_groups_variants_and_counts_only_chosen_locations(shop):
    pages = iter([
        {"data": {"productVariants": {"pageInfo": {"hasNextPage": True, "endCursor": "c1"},
                                     "nodes": [variant("v1", "SH-R", {"loc1": 4, "loc2": 100})]}}},
        {"data": {"productVariants": {"pageInfo": {"hasNextPage": False, "endCursor": None},
                                     "nodes": [variant("v2", "SH-B", {"loc1": 2}, colour="Blue")]}}},
    ])
    gql_reply(productVariants=lambda v: next(pages))
    products = shop.import_products()
    assert len(products) == 1 and products[0]["brand"] == "Acme" and products[0]["images"] == ["https://x/i.jpg"]
    assert [(v["sku"], v["quantity"], v["options"]) for v in products[0]["variants"]] == [
        ("SH-R", 4, {"Colour": "Red"}), ("SH-B", 2, {"Colour": "Blue"})]  # loc2 does not count
    assert products[0]["variants"][0]["inventory_item_id"] == "inv-SH-R"
    assert responses.calls[0].request.headers["X-Shopify-Access-Token"] == "tok"


@responses.activate
def test_shopify_update_stock_sets_absolute_quantity_with_idempotency(shop, link):
    lv = link(shop.account.workspace, shop.account, "SH-R", product_ext="gid://shopify/Product/1", variant_ext="v1")
    sent = []
    gql_reply(inventorySetQuantities=lambda v: sent.append(v) or {"data": {"inventorySetQuantities": {"userErrors": []}}})
    shop.update_stock(lv.pk, 6, idempotency_key="stock:1:9")
    shop.update_stock(lv.pk, 6, idempotency_key="stock:1:9")
    q = sent[0]["input"]["quantities"][0]
    assert sent[0]["input"]["name"] == "available"
    assert q == {"inventoryItemId": "inv-SH-R", "locationId": "loc1", "quantity": 6, "changeFromQuantity": None}
    assert sent[0]["key"] == sent[1]["key"]  # the same job always sends the same key
    assert "@idempotent" in json.loads(responses.calls[0].request.body)["query"]


@responses.activate
def test_shopify_errors(shop, link):
    lv = link(shop.account.workspace, shop.account, "SH-R", variant_ext="v1")
    gql_reply(inventorySetQuantities={"data": {"inventorySetQuantities": {"userErrors": [{"message": "Item not stocked here"}]}}})
    with pytest.raises(ChannelRequestError, match="not stocked"):
        shop.update_stock(lv.pk, 1)
    responses.reset()
    responses.post(GQL, json={"errors": [{"message": "Throttled", "extensions": {"code": "THROTTLED"}}]})
    with pytest.raises(RateLimited):
        shop.update_stock(lv.pk, 1)
    responses.reset()
    responses.post(GQL, status=401)
    with pytest.raises(ChannelAuthError):
        shop.update_stock(lv.pk, 1)


def test_shopify_stock_needs_a_location(auth_client, make_account, link):
    _, ws = auth_client()
    s = Shopify(make_account(ws, "shopify"))
    lv = link(ws, s.account, "X")
    with pytest.raises(ChannelRequestError, match="location"):
        s.update_stock(lv.pk, 1)


@responses.activate
def test_shopify_orders_status(shop):
    def order(i, **kw):
        return {"id": f"gid://shopify/Order/{i}", "name": f"#100{i}", "createdAt": "2026-12-20T10:00:00Z", "cancelledAt": None,
                "displayFinancialStatus": "PAID", "displayFulfillmentStatus": "UNFULFILLED", "currencyCode": "USD",
                "totalPriceSet": {"shopMoney": {"amount": "30.00"}},
                "lineItems": {"nodes": [{"id": "li1", "sku": "SH-R", "quantity": 2, "originalUnitPriceSet": {"shopMoney": {"amount": "15.00"}},
                                         "taxLines": [{"priceSet": {"shopMoney": {"amount": "1.50"}}}]}]}, **kw}
    gql_reply(orders={"data": {"orders": {"pageInfo": {"hasNextPage": False, "endCursor": None}, "nodes": [
        order(1), order(2, displayFulfillmentStatus="FULFILLED"), order(3, cancelledAt="2026-12-21T00:00:00Z"),
        order(4, displayFinancialStatus="REFUNDED")]}}})
    result = shop.import_orders(since="2026-12-01T00:00:00+00:00")
    assert [o["status"] for o in result["orders"]] == ["new", "shipped", "cancelled", "refunded"]
    assert result["orders"][0]["lines"][0] == {"external_id": "li1", "sku": "SH-R", "quantity": 2, "price": "15.00", "tax": 1.5}
    assert "updated_at:>=2026-12-01" in json.loads(responses.calls[0].request.body)["variables"]["q"]


@responses.activate
def test_shopify_tracking_fulfils_only_open_fulfillment_orders(shop):
    sent = []
    gql_reply(
        fulfillmentOrders={"data": {"order": {"fulfillmentOrders": {"nodes": [
            {"id": "fo1", "status": "OPEN"}, {"id": "fo2", "status": "CLOSED"}, {"id": "fo3", "status": "IN_PROGRESS"}]}}}},
        fulfillmentCreate=lambda v: sent.append(v) or {"data": {"fulfillmentCreate": {"userErrors": []}}},
    )
    shop.send_tracking("gid://shopify/Order/1", "UPS", "1Z999")
    f = sent[0]["fulfillment"]
    assert [x["fulfillmentOrderId"] for x in f["lineItemsByFulfillmentOrder"]] == ["fo1", "fo3"]
    assert f["trackingInfo"] == {"company": "UPS", "number": "1Z999"} and f["notifyCustomer"] is True


def test_shopify_connect_url(shop):
    url = shop.connect(shop="demo.myshopify.com", state="S", redirect_uri="https://api/cb")
    assert url.startswith("https://demo.myshopify.com/admin/oauth/authorize?")
    assert "client_id=shopify-key" in url and "state=S" in url and "write_inventory" in url
