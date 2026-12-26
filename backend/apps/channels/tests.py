import base64
import hashlib
import hmac
import json
from urllib.parse import parse_qs, urlparse

import pytest
import responses

from apps.audit.models import AuditLog
from apps.catalog.models import ImportJob, Product, Variant
from apps.channels.models import ChannelAccount, ConnectionStatus
from apps.listings.models import Listing, ListingVariant
from apps.stock.models import StockLevel
from sync.models import SyncJob

WC = "https://shop.example.com/wp-json/wc/v3"
GQL = "https://demo.myshopify.com/admin/api/2026-10/graphql.json"


def state_from(url):
    return parse_qs(urlparse(url).query)["user_id" if "wc-auth" in url else "state"][0]


# ---------- WooCommerce connect ----------
@pytest.mark.django_db
@responses.activate
def test_woocommerce_connect_flow(auth_client):
    c, ws = auth_client()
    r = c.post("/api/v1/channels/woocommerce/connect/", {"store_url": "shop.example.com"}, format="json")
    assert r.status_code == 200 and r.data["authorize_url"].startswith("https://shop.example.com/wc-auth/v1/authorize?")
    account = ChannelAccount.objects.get()
    assert account.status == ConnectionStatus.DISCONNECTED  # not connected until the store approves
    state = state_from(r.data["authorize_url"])
    responses.post(f"{WC}/webhooks", json={}, status=201)
    keys = {"key_id": 1, "user_id": state, "consumer_key": "ck_1", "consumer_secret": "cs_1", "key_permissions": "read_write"}
    from rest_framework.test import APIClient
    store = APIClient()  # the store calls back with no login
    assert store.post("/api/v1/channels/woocommerce/callback/", keys, format="json").status_code == 200
    account.refresh_from_db()
    assert account.status == ConnectionStatus.CONNECTED
    creds = account.get_credentials()
    assert creds["consumer_key"] == "ck_1" and creds["webhook_secret"]
    assert len([x for x in responses.calls if x.request.url.endswith("/webhooks")]) == 2  # order.created + order.updated
    # the same approval cannot be replayed, and keys never show in the API
    assert store.post("/api/v1/channels/woocommerce/callback/", keys, format="json").status_code == 400
    assert "ck_1" not in json.dumps(c.get("/api/v1/channels/").data)


@pytest.mark.django_db
def test_woocommerce_callback_rejects_forged_requests(auth_client):
    from rest_framework.test import APIClient
    store = APIClient()
    base = {"consumer_key": "ck", "consumer_secret": "cs", "key_permissions": "read_write"}
    assert store.post("/api/v1/channels/woocommerce/callback/", {**base, "user_id": "forged"}, format="json").status_code == 400
    c, ws = auth_client()
    r = c.post("/api/v1/channels/woocommerce/connect/", {"store_url": "shop.example.com"}, format="json")
    read_only = {**base, "user_id": state_from(r.data["authorize_url"]), "key_permissions": "read"}
    assert store.post("/api/v1/channels/woocommerce/callback/", read_only, format="json").status_code == 400
    assert ChannelAccount.objects.get().status == ConnectionStatus.DISCONNECTED


@pytest.mark.django_db
def test_connect_validation_and_roles(auth_client):
    c, ws = auth_client()
    assert c.post("/api/v1/channels/woocommerce/connect/", {"store_url": "http://shop.example.com"}, format="json").status_code == 400
    assert c.post("/api/v1/channels/shopify/connect/", {"shop": "evil.com"}, format="json").status_code == 400
    assert c.post("/api/v1/channels/bestbuy/connect/", {}, format="json").status_code == 400
    mgr, _ = auth_client("m@example.com", role="manager", workspace=ws)
    assert mgr.post("/api/v1/channels/woocommerce/connect/", {"store_url": "shop.example.com"}, format="json").status_code == 403
    # the same store twice is one account
    for _ in range(2):
        c.post("/api/v1/channels/woocommerce/connect/", {"store_url": "https://shop.example.com/"}, format="json")
    assert ChannelAccount.objects.count() == 1


# ---------- Shopify connect ----------
def shopify_sign(params, secret="shopify-secret"):
    msg = "&".join(f"{k}={v}" for k, v in sorted(params.items()))
    return {**params, "hmac": hmac.new(secret.encode(), msg.encode(), hashlib.sha256).hexdigest()}


@pytest.mark.django_db
@responses.activate
def test_shopify_connect_flow(auth_client, api):
    c, ws = auth_client()
    r = c.post("/api/v1/channels/shopify/connect/", {"shop": "https://demo.myshopify.com/"}, format="json")
    assert r.status_code == 200 and "demo.myshopify.com/admin/oauth/authorize" in r.data["authorize_url"]
    state = state_from(r.data["authorize_url"])
    responses.post("https://demo.myshopify.com/admin/oauth/access_token", json={"access_token": "shpat_1", "scope": "read_products"})

    def gql(request):
        q = json.loads(request.body)["query"]
        data = {"data": {"locations": {"nodes": [{"id": "loc1", "name": "Main", "isActive": True}, {"id": "loc2", "name": "Old", "isActive": False}]}}} \
            if "locations" in q else {"data": {"webhookSubscriptionCreate": {"userErrors": []}}}
        return 200, {}, json.dumps(data)
    responses.add_callback(responses.POST, GQL, callback=gql)

    params = shopify_sign({"code": "abc", "shop": "demo.myshopify.com", "state": state, "timestamp": "1"})
    resp = api.get("/api/v1/channels/shopify/callback/", params)
    assert resp.status_code == 302 and resp["Location"] == "https://app.example.com/channels?connected=shopify"
    account = ChannelAccount.objects.get()
    assert account.status == ConnectionStatus.CONNECTED and account.get_credentials()["access_token"] == "shpat_1"
    assert account.settings["locations"] == ["loc1"] and account.settings["write_location"] == "loc1"  # inactive ones are ignored
    # the state is single use
    assert "error" in api.get("/api/v1/channels/shopify/callback/", params)["Location"]


@pytest.mark.django_db
@responses.activate
def test_shopify_connects_even_when_it_refuses_order_webhooks(auth_client, api):
    c, ws = auth_client()
    state = state_from(c.post("/api/v1/channels/shopify/connect/", {"shop": "demo.myshopify.com"}, format="json").data["authorize_url"])
    responses.post("https://demo.myshopify.com/admin/oauth/access_token", json={"access_token": "shpat_1", "scope": "read_orders"})

    def gql(request):
        if "locations" in json.loads(request.body)["query"]:
            return 200, {}, json.dumps({"data": {"locations": {"nodes": [{"id": "loc1", "name": "Main", "isActive": True}]}}})
        return 200, {}, json.dumps({"data": {"webhookSubscriptionCreate": {"userErrors": [{"message": "This app is not approved to subscribe to webhook topics containing protected customer data."}]}}})
    responses.add_callback(responses.POST, GQL, callback=gql)
    resp = api.get("/api/v1/channels/shopify/callback/", shopify_sign({"code": "abc", "shop": "demo.myshopify.com", "state": state, "timestamp": "1"}))
    assert resp["Location"] == "https://app.example.com/channels?connected=shopify"
    account = ChannelAccount.objects.get()
    assert account.status == ConnectionStatus.CONNECTED and account.last_error == ""


@pytest.mark.django_db
def test_shopify_callback_rejects_bad_signature(auth_client, api):
    c, ws = auth_client()
    r = c.post("/api/v1/channels/shopify/connect/", {"shop": "demo.myshopify.com"}, format="json")
    params = shopify_sign({"code": "abc", "shop": "demo.myshopify.com", "state": state_from(r.data["authorize_url"])}, secret="wrong")
    resp = api.get("/api/v1/channels/shopify/callback/", params)
    assert "error" in resp["Location"] and ChannelAccount.objects.get().status == ConnectionStatus.DISCONNECTED
    # a valid signature with a state meant for a different shop is refused too
    ok = shopify_sign({"code": "abc", "shop": "other.myshopify.com", "state": state_from(r.data["authorize_url"])})
    assert "error" in api.get("/api/v1/channels/shopify/callback/", ok)["Location"]


# ---------- manage ----------
@pytest.mark.django_db
def test_configure_and_disconnect(auth_client, make_account, link, fake):
    c, ws = auth_client()
    a = make_account(ws, "woocommerce")
    lv = link(ws, a, "S")
    assert c.patch(f"/api/v1/channels/{a.pk}/configure/", {"buffer": 3, "max_shown": 20}, format="json").data["settings"]["buffer"] == 3
    assert c.patch(f"/api/v1/channels/{a.pk}/configure/", {"buffer": -1}, format="json").status_code == 400
    r = c.post(f"/api/v1/channels/{a.pk}/disconnect/")
    a.refresh_from_db()
    assert r.status_code == 200 and a.status == ConnectionStatus.DISCONNECTED and not a.credentials_encrypted
    assert Listing.objects.filter(channel_account=a).exists()  # live listings are left alone (AC-6)
    assert c.post(f"/api/v1/channels/{a.pk}/import-products/").status_code == 400
    assert AuditLog.objects.filter(action="channel.disconnected").exists()


@pytest.mark.django_db
def test_import_products_from_channel(auth_client, make_account, fake):
    c, ws = auth_client()
    existing_product = Product.objects.create(workspace=ws, title="Mine")
    Variant.objects.create(workspace=ws, product=existing_product, sku="OLD-1", gtin="4006381333931")
    a = make_account(ws, "woocommerce")
    fake.products = [
        {"external_id": "10", "title": "Mug", "description": "d", "brand": "Acme", "images": ["i"], "tags": ["kitchen"], "variants": [
            {"external_id": "", "inventory_item_id": "", "sku": "MUG-1", "gtin": "", "price": "9.99", "quantity": 7, "options": {}, "weight": None}]},
        {"external_id": "20", "title": "Shirt", "description": "", "brand": "", "images": [], "tags": [], "variants": [
            {"external_id": "21", "inventory_item_id": "", "sku": "SH-R", "gtin": "", "price": "20", "quantity": 3, "options": {"Colour": "Red"}, "weight": None},
            {"external_id": "22", "inventory_item_id": "", "sku": "SH-B", "gtin": "", "price": "20", "quantity": None, "options": {"Colour": "Blue"}, "weight": None}]},
        {"external_id": "30", "title": "Linked", "description": "", "brand": "", "images": [], "tags": [], "variants": [
            {"external_id": "", "inventory_item_id": "", "sku": "OLD-1", "gtin": "", "price": "5", "quantity": 99, "options": {}, "weight": None}]},
        {"external_id": "40", "title": "Same barcode", "description": "", "brand": "", "images": [], "tags": [], "variants": [
            {"external_id": "", "inventory_item_id": "", "sku": "OTHER", "gtin": "4006381333931", "price": "5", "quantity": 1, "options": {}, "weight": None}]},
        {"external_id": "50", "title": "No sku", "description": "", "brand": "", "images": [], "tags": [], "variants": [
            {"external_id": "", "inventory_item_id": "", "sku": "", "gtin": "", "price": "5", "quantity": 1, "options": {}, "weight": None}]},
    ]
    r = c.post(f"/api/v1/channels/{a.pk}/import-products/")
    assert r.status_code == 202
    job = c.get(f"/api/v1/jobs/{r.data['job_id']}/").data
    assert job["status"] == "done" and job["total"] == 6
    assert {x["sku"]: x["status"] for x in job["results"]} == {
        "MUG-1": "created", "SH-R": "created", "SH-B": "created", "OLD-1": "linked", "OTHER": "needs_confirmation", "": "error"}
    shirt = Variant.objects.get(sku="SH-R").product
    assert shirt.variants.count() == 2 and shirt.title == "Shirt"  # two variants of one product
    assert StockLevel.objects.get(variant__sku="MUG-1").on_hand == 7
    assert not StockLevel.objects.filter(variant__sku="SH-B").exists()  # channel did not track it
    assert not StockLevel.objects.filter(variant__sku="OLD-1").exists()  # our own count is never overwritten
    lv = ListingVariant.objects.get(variant__sku="SH-R")
    assert lv.external_id == "21" and lv.listing.external_id == "20" and lv.listing.status == "live"
    assert ListingVariant.objects.filter(variant__sku="OLD-1").exists() and not Variant.objects.filter(sku="OTHER").exists()
    # running it again changes nothing
    c.post(f"/api/v1/channels/{a.pk}/import-products/")
    assert Variant.objects.count() == 4 and Listing.objects.count() == 3
    assert ImportJob.objects.count() == 2


@pytest.mark.django_db
def test_failed_product_import_shows_the_reason(auth_client, make_account, fake):
    from connectors.http import ChannelRequestError
    c, ws = auth_client()
    a = make_account(ws, "woocommerce")
    fake.fail_with = ChannelRequestError("The store's security certificate is invalid or has expired.")
    r = c.post(f"/api/v1/channels/{a.pk}/import-products/")
    job = c.get(f"/api/v1/jobs/{r.data['job_id']}/").data
    assert job["status"] == "failed" and "certificate" in job["error"]
    a.refresh_from_db()
    assert "certificate" in a.last_error


@pytest.mark.django_db
def test_manual_order_sync_and_scheduled_check(auth_client, make_account, fake):
    from sync.tasks import check_orders
    c, ws = auth_client()
    a = make_account(ws, "woocommerce")
    other = make_account(ws, "shopify")
    other.status = ConnectionStatus.DISCONNECTED
    other.save()
    ebay = make_account(ws, "woocommerce")  # stands in for a channel without a connector
    ebay.channel = "unknown"  # a channel with no connector yet must be left out
    ebay.save()
    assert c.post(f"/api/v1/channels/{a.pk}/sync-orders/").status_code == 202
    check_orders()
    check_orders()  # same two-minute window: no duplicate job
    names = [(call[0], call[1]) for call in fake.calls]
    assert (a.pk, "import_orders") in names and all(pk == a.pk for pk, _ in names)
    assert SyncJob.objects.filter(idempotency_key__startswith=f"orders:{a.pk}:").count() == 1


# ---------- webhooks ----------
def b64sig(secret, body):
    return base64.b64encode(hmac.new(secret.encode(), body, hashlib.sha256).digest()).decode()


@pytest.mark.django_db
def test_woocommerce_webhook(auth_client, make_account, api, fake):
    c, ws = auth_client()
    a = make_account(ws, "woocommerce")
    url = f"/api/v1/webhooks/woocommerce/{a.pk}/"
    body = json.dumps({"id": 5}).encode()
    headers = {"HTTP_X_WC_WEBHOOK_TOPIC": "order.created", "HTTP_X_WC_WEBHOOK_DELIVERY_ID": "d1"}
    bad = api.post(url, body, content_type="application/json", HTTP_X_WC_WEBHOOK_SIGNATURE=b64sig("wrong", body), **headers)
    assert bad.status_code == 401 and not fake.calls
    good = {"HTTP_X_WC_WEBHOOK_SIGNATURE": b64sig("whsec", body), **headers}
    assert api.post(url, body, content_type="application/json", **good).status_code == 200
    assert api.post(url, body, content_type="application/json", **good).status_code == 200  # the store delivers twice
    assert [c_[1] for c_ in fake.calls] == ["import_orders"]  # one check only
    # other topics are acknowledged but do nothing
    other = {**good, "HTTP_X_WC_WEBHOOK_TOPIC": "product.updated", "HTTP_X_WC_WEBHOOK_DELIVERY_ID": "d2"}
    api.post(url, body, content_type="application/json", **other)
    assert len(fake.calls) == 1


@pytest.mark.django_db
def test_shopify_webhook_and_compliance(auth_client, make_account, api, fake):
    c, ws = auth_client()
    a = make_account(ws, "shopify", key="demo.myshopify.com")
    url = f"/api/v1/webhooks/shopify/{a.pk}/"
    body = b'{"id": 1}'
    h = {"HTTP_X_SHOPIFY_TOPIC": "orders/create", "HTTP_X_SHOPIFY_WEBHOOK_ID": "w1", "HTTP_X_SHOPIFY_SHOP_DOMAIN": "demo.myshopify.com"}
    assert api.post(url, body, content_type="application/json", HTTP_X_SHOPIFY_HMAC_SHA256="nope", **h).status_code == 401
    sig = {"HTTP_X_SHOPIFY_HMAC_SHA256": b64sig("shopify-secret", body), **h}
    assert api.post(url, body, content_type="application/json", **sig).status_code == 200
    assert [c_[1] for c_ in fake.calls] == ["import_orders"]
    # a request for another shop is ignored
    wrong = {**sig, "HTTP_X_SHOPIFY_SHOP_DOMAIN": "other.myshopify.com", "HTTP_X_SHOPIFY_WEBHOOK_ID": "w2"}
    api.post(url, body, content_type="application/json", **wrong)
    assert len(fake.calls) == 1

    # privacy webhooks are verified, logged, and shop/redact removes the shop
    comp = "/api/v1/webhooks/shopify/compliance/"
    body = json.dumps({"shop_domain": "demo.myshopify.com", "customer": {"id": 9}}).encode()
    topic = lambda t: {"HTTP_X_SHOPIFY_HMAC_SHA256": b64sig("shopify-secret", body), "HTTP_X_SHOPIFY_TOPIC": t}  # noqa: E731
    assert api.post(comp, body, content_type="application/json", HTTP_X_SHOPIFY_HMAC_SHA256="bad", HTTP_X_SHOPIFY_TOPIC="shop/redact").status_code == 401
    assert ChannelAccount.objects.exists()
    assert api.post(comp, body, content_type="application/json", **topic("customers/data_request")).status_code == 200
    assert api.post(comp, body, content_type="application/json", **topic("customers/redact")).status_code == 200
    assert ChannelAccount.objects.exists()
    assert api.post(comp, body, content_type="application/json", **topic("shop/redact")).status_code == 200
    assert not ChannelAccount.objects.exists()
    assert set(AuditLog.objects.values_list("action", flat=True)) >= {"shopify.customers.data_request", "shopify.customers.redact", "shopify.shop.redact"}


@pytest.mark.django_db
@responses.activate
def test_woocommerce_connect_with_pasted_keys(auth_client):
    c, ws = auth_client()
    url = "/api/v1/channels/woocommerce/connect/"
    body = {"store_url": "shop.example.com", "consumer_key": "ck_1", "consumer_secret": "cs_1"}
    responses.get(f"{WC}/products", json={"code": "woocommerce_rest_cannot_view"}, status=401)
    assert c.post(url, body, format="json").status_code == 400
    assert not ChannelAccount.objects.exists()  # wrong keys leave nothing behind
    responses.replace(responses.GET, f"{WC}/products", json=[], status=200)
    r = c.post(url, body, format="json")
    assert r.status_code == 200 and r.data["connected"] is True
    account = ChannelAccount.objects.get()
    assert account.status == ConnectionStatus.CONNECTED
    assert account.get_credentials()["consumer_key"] == "ck_1"
    assert "cs_1" not in json.dumps(c.get("/api/v1/channels/").data)
    assert c.post(url, {**body, "consumer_secret": ""}, format="json").status_code == 400


@pytest.mark.django_db
def test_demo_login_opens_the_channel_without_keys_and_connects_nothing(auth_client, settings):
    settings.AMAZON_APP_ID = settings.EBAY_CLIENT_ID = settings.SHOPIFY_API_KEY = ""
    c, ws = auth_client()
    cases = [("amazon", {"marketplace": "UK"}, "https://sellercentral"), ("ebay", {"marketplace": "EBAY_GB"}, "https://signin.ebay.co.uk/"),
             ("shopify", {"shop": "demo.myshopify.com"}, "https://demo.myshopify.com/admin")]
    for channel, body, start in cases:
        settings.DEMO_CHANNEL_LOGIN = True
        r = c.post(f"/api/v1/channels/{channel}/connect/", body, format="json")
        assert r.status_code == 200 and r.data["authorize_url"].startswith(start)
        assert not ChannelAccount.objects.exists()
    settings.DEMO_CHANNEL_LOGIN = False
    assert c.post("/api/v1/channels/amazon/connect/", {"marketplace": "UK"}, format="json").status_code == 400
