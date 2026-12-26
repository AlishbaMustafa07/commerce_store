"""WooCommerce REST API v3. Always https. Sellers approve access on their own store."""
from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode, urlparse

from connectors.base import BaseConnector
from connectors.http import ChannelRequestError, assert_public_https_url, call

PER_PAGE = 100
ORDER_STATUS = {  # pending / failed / draft orders are not sales yet, so they are not listed here
    "processing": "new", "on-hold": "new", "completed": "shipped", "cancelled": "cancelled", "refunded": "refunded",
}
WEBHOOK_TOPICS = ["order.created", "order.updated"]


def normalize_store_url(raw: str) -> str:
    raw = (raw or "").strip()
    if raw and "://" not in raw:
        raw = "https://" + raw
    p = urlparse(raw)
    if p.scheme != "https" or not p.hostname:
        raise ChannelRequestError("The store address must start with https://")
    return f"https://{p.netloc}{p.path.rstrip('/')}"


class Connector(BaseConnector):
    channel = "woocommerce"

    def _creds(self):
        return self.account.get_credentials()

    def _request(self, method, path, **kwargs):
        c = self._creds()
        if not c.get("store_url"):
            raise ChannelRequestError("This store is not connected.")
        return call(method, f"{c['store_url']}/wp-json/wc/v3/{path}", auth=(c["consumer_key"], c["consumer_secret"]), **kwargs)

    # ---- connecting ----
    def connect(self, store_url, state, return_url, callback_url):
        assert_public_https_url(store_url)
        query = urlencode({
            "app_name": "Listing Platform", "scope": "read_write", "user_id": state,
            "return_url": return_url, "callback_url": callback_url,
        })
        return f"{store_url}/wc-auth/v1/authorize?{query}"

    def finish_connect(self, store_url, consumer_key, consumer_secret, webhook_secret):
        self.account.set_credentials({
            "store_url": store_url, "consumer_key": consumer_key,
            "consumer_secret": consumer_secret, "webhook_secret": webhook_secret,
        })

    def connect_with_keys(self, store_url, consumer_key, consumer_secret, webhook_secret):
        """For keys the seller made by hand: try them on the store before calling it connected."""
        self.finish_connect(store_url, consumer_key, consumer_secret, webhook_secret)
        r = self._request("GET", "products", params={"per_page": 1})
        try:
            ok = isinstance(r.json(), list)
        except ValueError:
            ok = False
        if not ok:
            raise ChannelRequestError("That address did not answer like a WooCommerce store.")

    def register_webhooks(self, delivery_url):
        """Webhooks give fast updates; scheduled checks cover the stores where they fail."""
        secret = self._creds()["webhook_secret"]
        for topic in WEBHOOK_TOPICS:
            self._request("POST", "webhooks", json={
                "name": f"Listing Platform {topic}", "topic": topic, "delivery_url": delivery_url, "secret": secret,
            })

    def disconnect(self):
        return None  # the seller can revoke the key in their store; we simply forget it

    # ---- products ----
    def _pages(self, path, params=None):
        page = 1
        while True:
            r = self._request("GET", path, params={**(params or {}), "per_page": PER_PAGE, "page": page})
            items = r.json()
            yield from items
            if len(items) < PER_PAGE:
                return
            page += 1

    def import_products(self):
        out = []
        for p in self._pages("products", {"status": "publish"}):
            brands = p.get("brands") or []
            product = {
                "external_id": str(p["id"]), "title": p["name"], "description": p.get("description", ""),
                "brand": brands[0]["name"] if brands else "",
                "images": [i["src"] for i in p.get("images", [])], "tags": [t["name"] for t in p.get("tags", [])],
                "variants": [],
            }
            if p["type"] == "variable":
                for v in self._pages(f"products/{p['id']}/variations"):
                    product["variants"].append(self._variant(v, str(v["id"])))
            elif p["type"] == "simple":
                product["variants"].append(self._variant(p, ""))
            else:
                continue  # grouped and external products have no stock of their own
            out.append(product)
        return out

    @staticmethod
    def _variant(v, external_id):
        return {
            "external_id": external_id, "inventory_item_id": "", "sku": v.get("sku", ""),
            "gtin": v.get("global_unique_id", "") or "", "price": v.get("regular_price") or None,
            "quantity": v.get("stock_quantity") if v.get("manage_stock") else None,
            "options": {a["name"]: a["option"] for a in v.get("attributes", []) if "option" in a},
            "weight": v.get("weight") or None,
        }

    def publish(self, listing):
        raise NotImplementedError("Creating new products on WooCommerce comes with the listing editor.")

    def _lv_path(self, lv):
        pid = lv.listing.external_id
        return f"products/{pid}/variations/{lv.external_id}" if lv.external_id else f"products/{pid}"

    def update_stock(self, listing_variant_id, quantity):
        from apps.listings.models import ListingVariant
        lv = ListingVariant.objects.select_related("listing").get(pk=listing_variant_id)
        self._request("PUT", self._lv_path(lv), json={"manage_stock": True, "stock_quantity": int(quantity)})

    def update_price(self, listing_variant_id, price):
        from apps.listings.models import ListingVariant
        lv = ListingVariant.objects.select_related("listing").get(pk=listing_variant_id)
        self._request("PUT", self._lv_path(lv), json={"regular_price": str(price)})

    # ---- orders ----
    def import_orders(self, since=None):
        since = since or (datetime.now(timezone.utc) - timedelta(days=30)).isoformat()
        started = datetime.now(timezone.utc)
        orders = []
        # modified_after also returns old orders whose status changed, so cancellations are noticed.
        for o in self._pages("orders", {"modified_after": since, "dates_are_gmt": "true", "orderby": "modified", "order": "asc"}):
            status = ORDER_STATUS.get(o["status"])
            if status is None:
                continue
            orders.append({
                "external_id": str(o["id"]), "number": str(o.get("number", o["id"])), "status": status,
                "ordered_at": o.get("date_created_gmt") and datetime.fromisoformat(o["date_created_gmt"]).replace(tzinfo=timezone.utc),
                "currency": o.get("currency", "USD"), "total": o.get("total", "0"),
                "lines": [{
                    "external_id": str(li["id"]), "sku": li.get("sku", ""), "quantity": li["quantity"],
                    "price": li.get("price", 0), "tax": li.get("total_tax", 0),
                } for li in o.get("line_items", [])],
            })
        # Start the next check a little early so nothing falls in a gap; saving an order twice is harmless.
        return {"orders": orders, "cursor": (started - timedelta(minutes=2)).isoformat()}

    def send_tracking(self, external_order_id, carrier, tracking, **kwargs):
        self._request("POST", f"orders/{external_order_id}/notes", json={
            "note": f"Your order has shipped with {carrier}. Tracking number: {tracking}", "customer_note": True,
        })
        self._request("PUT", f"orders/{external_order_id}", json={"status": "completed"})
