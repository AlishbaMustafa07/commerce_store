"""Shopify GraphQL Admin API. Sellers install the app (OAuth); stock is set at one chosen location."""
import re
import uuid
from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode

from django.conf import settings

from connectors.base import BaseConnector
from connectors.http import ChannelError, ChannelRequestError, RateLimited, call

SHOP_RE = re.compile(r"^[a-z0-9][a-z0-9-]*\.myshopify\.com$")

PRODUCTS_QUERY = """
query($cursor: String) {
  productVariants(first: 25, after: $cursor) {
    pageInfo { hasNextPage endCursor }
    nodes {
      id sku barcode price selectedOptions { name value }
      product { id title descriptionHtml vendor tags featuredMedia { preview { image { url } } } }
      inventoryItem { id inventoryLevels(first: 10) { nodes { location { id } quantities(names: ["available"]) { quantity } } } }
    }
  }
}"""
ORDERS_QUERY = """
query($cursor: String, $q: String) {
  orders(first: 25, after: $cursor, query: $q, sortKey: UPDATED_AT) {
    pageInfo { hasNextPage endCursor }
    nodes {
      id name createdAt cancelledAt displayFinancialStatus displayFulfillmentStatus currencyCode
      totalPriceSet { shopMoney { amount } }
      lineItems(first: 50) { nodes { id sku quantity originalUnitPriceSet { shopMoney { amount } } taxLines { priceSet { shopMoney { amount } } } } }
    }
  }
}"""
LOCATIONS_QUERY = "query { locations(first: 50) { nodes { id name isActive } } }"
SET_QTY = """
mutation($input: InventorySetQuantitiesInput!, $key: String!) {
  inventorySetQuantities(input: $input) @idempotent(key: $key) {
    userErrors { code field message }
  }
}"""
PRICE_MUTATION = """
mutation($productId: ID!, $variants: [ProductVariantsBulkInput!]!) {
  productVariantsBulkUpdate(productId: $productId, variants: $variants) { userErrors { field message } }
}"""
FULFILLMENT_ORDERS = "query($id: ID!) { order(id: $id) { fulfillmentOrders(first: 10) { nodes { id status } } } }"
FULFILL = """
mutation($fulfillment: FulfillmentInput!) {
  fulfillmentCreate(fulfillment: $fulfillment) { userErrors { field message } }
}"""
WEBHOOK = """
mutation($topic: WebhookSubscriptionTopic!, $url: URL!) {
  webhookSubscriptionCreate(topic: $topic, webhookSubscription: { callbackUrl: $url, format: JSON }) { userErrors { field message } }
}"""


def valid_shop(shop: str) -> bool:
    return bool(SHOP_RE.match((shop or "").strip().lower()))


class Connector(BaseConnector):
    channel = "shopify"

    def _creds(self):
        return self.account.get_credentials()

    def _token_url(self, shop):
        return f"https://{shop}/admin/oauth/access_token"

    def _store_tokens(self, shop, data, previous=None):
        """Keep the token, and (for Shopify's expiring offline tokens) the refresh token and when it stops working."""
        creds = {"shop": shop, "access_token": data["access_token"], "scope": data.get("scope", (previous or {}).get("scope", ""))}
        if data.get("refresh_token"):
            creds["refresh_token"] = data["refresh_token"]
            creds["expires_at"] = (datetime.now(timezone.utc) + timedelta(seconds=int(data.get("expires_in") or 3600))).isoformat()
        self.account.set_credentials(creds)
        self.account.save(update_fields=["credentials_encrypted"])
        return creds

    def _fresh_creds(self):
        """Shopify no longer accepts non-expiring tokens: the access token lasts an hour and is renewed with the refresh token."""
        c = self._creds()
        if not c.get("refresh_token") or not c.get("expires_at"):
            return c
        if datetime.fromisoformat(c["expires_at"]) - datetime.now(timezone.utc) > timedelta(minutes=2):
            return c
        r = call("POST", self._token_url(c["shop"]), json={
            "client_id": settings.SHOPIFY_API_KEY, "client_secret": settings.SHOPIFY_API_SECRET,
            "grant_type": "refresh_token", "refresh_token": c["refresh_token"],
        })
        return self._store_tokens(c["shop"], r.json(), previous=c)

    def gql(self, query, variables=None):
        c = self._fresh_creds()
        if not c.get("access_token"):
            raise ChannelRequestError("This shop is not connected.")
        url = f"https://{c['shop']}/admin/api/{settings.SHOPIFY_API_VERSION}/graphql.json"
        r = call("POST", url, json={"query": query, "variables": variables or {}},
                 headers={"X-Shopify-Access-Token": c["access_token"]})
        body = r.json()
        for err in body.get("errors") or []:
            if (err.get("extensions") or {}).get("code") == "THROTTLED":
                raise RateLimited("Shopify asked us to slow down.", retry_after=5)
        if body.get("errors"):
            raise ChannelRequestError(f"Shopify error: {str(body['errors'])[:300]}")
        return body["data"]

    @staticmethod
    def _check(payload):
        errors = payload.get("userErrors") or []
        if errors:
            raise ChannelRequestError("Shopify refused the change: " + "; ".join(e["message"] for e in errors))

    # ---- connecting (OAuth) ----
    def connect(self, shop, state, redirect_uri):
        query = urlencode({
            "client_id": settings.SHOPIFY_API_KEY, "scope": settings.SHOPIFY_SCOPES,
            "redirect_uri": redirect_uri, "state": state,
        })
        return f"https://{shop}/admin/oauth/authorize?{query}"

    def finish_connect(self, shop, code):
        r = call("POST", self._token_url(shop), json={
            "client_id": settings.SHOPIFY_API_KEY, "client_secret": settings.SHOPIFY_API_SECRET, "code": code,
            "expiring": 1,  # Shopify rejects non-expiring offline tokens for new apps
        })
        self._store_tokens(shop, r.json())

    def disconnect(self):
        return None

    def list_locations(self):
        nodes = self.gql(LOCATIONS_QUERY)["locations"]["nodes"]
        return [{"id": n["id"], "name": n["name"]} for n in nodes if n["isActive"]]

    def register_webhooks(self, delivery_url):
        for topic in ("ORDERS_CREATE", "ORDERS_UPDATED", "ORDERS_CANCELLED"):
            self._check(self.gql(WEBHOOK, {"topic": topic, "url": delivery_url})["webhookSubscriptionCreate"])

    # ---- products ----
    def import_products(self):
        counted = set(self.account.settings.get("locations") or [])  # empty means every location counts
        products, cursor = {}, None
        while True:
            page = self.gql(PRODUCTS_QUERY, {"cursor": cursor})["productVariants"]
            for v in page["nodes"]:
                p = v["product"]
                entry = products.setdefault(p["id"], {
                    "external_id": p["id"], "title": p["title"], "description": p.get("descriptionHtml", ""),
                    "brand": p.get("vendor", ""), "tags": p.get("tags", []),
                    "images": [((p.get("featuredMedia") or {}).get("preview") or {}).get("image", {}).get("url")]
                    if (p.get("featuredMedia") or {}).get("preview") else [],
                    "variants": [],
                })
                levels = v["inventoryItem"]["inventoryLevels"]["nodes"]
                qty = sum(q["quantity"] for lv in levels if not counted or lv["location"]["id"] in counted
                          for q in lv["quantities"])
                entry["variants"].append({
                    "external_id": v["id"], "inventory_item_id": v["inventoryItem"]["id"], "sku": v.get("sku") or "",
                    "gtin": v.get("barcode") or "", "price": v.get("price"), "quantity": qty,
                    "options": {o["name"]: o["value"] for o in v["selectedOptions"] if o["name"] != "Title"},
                    "weight": None,
                })
            if not page["pageInfo"]["hasNextPage"]:
                return list(products.values())
            cursor = page["pageInfo"]["endCursor"]

    def publish(self, listing):
        raise NotImplementedError("Creating new products on Shopify comes with the listing editor.")

    def update_stock(self, listing_variant_id, quantity, idempotency_key=None):
        from apps.listings.models import ListingVariant
        lv = ListingVariant.objects.get(pk=listing_variant_id)
        cfg = self.account.settings
        location = cfg.get("write_location") or (cfg.get("locations") or [None])[0]
        if not location:
            raise ChannelRequestError("Choose which Shopify location holds your stock.")
        key = str(uuid.uuid5(uuid.NAMESPACE_URL, idempotency_key or f"{lv.pk}:{quantity}:{uuid.uuid4()}"))
        data = self.gql(SET_QTY, {"key": key, "input": {
            "name": "available", "reason": "correction",
            "quantities": [{"inventoryItemId": lv.inventory_item_id, "locationId": location,
                            "quantity": int(quantity), "changeFromQuantity": None}],  # we are the source of truth
        }})
        self._check(data["inventorySetQuantities"])

    def update_price(self, listing_variant_id, price):
        from apps.listings.models import ListingVariant
        lv = ListingVariant.objects.select_related("listing").get(pk=listing_variant_id)
        data = self.gql(PRICE_MUTATION, {"productId": lv.listing.external_id,
                                         "variants": [{"id": lv.external_id, "price": str(price)}]})
        self._check(data["productVariantsBulkUpdate"])

    # ---- orders ----
    def import_orders(self, since=None):
        since = since or (datetime.now(timezone.utc) - timedelta(days=30)).isoformat()
        started = datetime.now(timezone.utc)
        orders, cursor = [], None
        while True:
            page = self.gql(ORDERS_QUERY, {"cursor": cursor, "q": f"updated_at:>={since}"})["orders"]
            for o in page["nodes"]:
                if o["cancelledAt"]:
                    status = "cancelled"
                elif o["displayFinancialStatus"] in ("REFUNDED",):
                    status = "refunded"
                elif o["displayFulfillmentStatus"] == "FULFILLED":
                    status = "shipped"
                else:
                    status = "new"
                orders.append({
                    "external_id": o["id"], "number": o["name"], "status": status,
                    "ordered_at": datetime.fromisoformat(o["createdAt"].replace("Z", "+00:00")),
                    "currency": o["currencyCode"], "total": o["totalPriceSet"]["shopMoney"]["amount"],
                    "lines": [{
                        "external_id": li["id"], "sku": li.get("sku") or "", "quantity": li["quantity"],
                        "price": li["originalUnitPriceSet"]["shopMoney"]["amount"],
                        "tax": sum(float(t["priceSet"]["shopMoney"]["amount"]) for t in li["taxLines"]),
                    } for li in o["lineItems"]["nodes"]],
                })
            if not page["pageInfo"]["hasNextPage"]:
                break
            cursor = page["pageInfo"]["endCursor"]
        return {"orders": orders, "cursor": (started - timedelta(minutes=2)).isoformat()}

    def send_tracking(self, external_order_id, carrier, tracking, **kwargs):
        fos = self.gql(FULFILLMENT_ORDERS, {"id": external_order_id})["order"]["fulfillmentOrders"]["nodes"]
        open_ones = [f["id"] for f in fos if f["status"] in ("OPEN", "IN_PROGRESS")]
        if not open_ones:
            raise ChannelRequestError("Nothing left to fulfil on this Shopify order.")
        data = self.gql(FULFILL, {"fulfillment": {
            "lineItemsByFulfillmentOrder": [{"fulfillmentOrderId": f} for f in open_ones],
            "trackingInfo": {"company": carrier, "number": tracking},
            "notifyCustomer": True,
        }})
        self._check(data["fulfillmentCreate"])
