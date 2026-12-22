"""Best Buy Marketplace (a Mirakl marketplace). The seller gives us the marketplace address and an API key from
their seller portal; the key goes in the Authorization header. Mirakl has no webhooks for sellers, so orders
are found by the scheduled check.

Offers are written with OF24 (JSON). Mirakl treats an offer update as a full replacement: fields left out are
cleared, so every update here sends the complete offer. Best Buy lists products from its own catalog, so an
offer points at an existing product by barcode (UPC / EAN) or by Best Buy's own product ID; we do not create products."""
import json
import re
from datetime import datetime, timedelta, timezone
from urllib.parse import quote, urlparse

from connectors.base import BaseConnector
from connectors.http import ChannelRequestError, assert_public_https_url, call

PAGE = 100
DEFAULT_STATE = "11"  # Mirakl's usual code for "new"; the marketplace can change it, so it is a per-listing setting
ORDER_STATUS = {
    "WAITING_ACCEPTANCE": "new", "SHIPPING": "new",
    "SHIPPED": "shipped", "TO_COLLECT": "shipped", "RECEIVED": "shipped", "CLOSED": "shipped",
    "CANCELED": "cancelled", "REFUSED": "cancelled",
}  # states before payment (STAGING, WAITING_DEBIT...) are not sales yet and are left out


def normalize_base_url(raw: str) -> str:
    raw = (raw or "").strip()
    if raw and "://" not in raw:
        raw = "https://" + raw
    p = urlparse(raw)
    if p.scheme != "https" or not p.hostname or p.username or p.query or p.fragment:
        raise ChannelRequestError("The marketplace address must start with https://")
    return f"https://{p.netloc}{p.path.rstrip('/')}"


def error_text(body):
    try:
        data = json.loads(body or "{}")
    except ValueError:
        return ""
    return str(data.get("message") or "")[:500] if isinstance(data, dict) else ""


def product_reference(variant, content):
    """(id, type) of the Best Buy catalog product this variant is sold as, or (None, None)."""
    if content.get("product_id"):
        return str(content["product_id"]).strip(), (content.get("product_id_type") or "SKU").strip().upper()
    gtin = re.sub(r"\D", "", variant.gtin or "")
    if len(gtin) == 12:
        return gtin, "UPC"
    if len(gtin) in (13, 14):
        return gtin, "EAN"
    return None, None


class Connector(BaseConnector):
    channel = "bestbuy"

    # ---- plumbing ----
    def _creds(self):
        return self.account.get_credentials()

    def _request(self, method, path, **kwargs):
        c = self._creds()
        if not c.get("base_url") or not c.get("api_key"):
            raise ChannelRequestError("This marketplace is not connected.")
        headers = {"Authorization": c["api_key"], "Accept": "application/json", **kwargs.pop("headers", {})}
        try:
            return call(method, f"{c['base_url']}/api/{path}", headers=headers, **kwargs)
        except ChannelRequestError as exc:
            msg = error_text(exc.body)
            if msg:
                err = ChannelRequestError(msg)
                err.status_code, err.body = exc.status_code, exc.body
                raise err from exc
            raise

    @staticmethod
    def _json(r):
        try:
            return r.json() if r.content else {}
        except ValueError:
            return {}

    # ---- connecting ----
    def connect(self, base_url, api_key):
        """No approval page: the seller pastes an API key. We prove it works before saving it."""
        base = normalize_base_url(base_url)
        assert_public_https_url(base)
        if not (api_key or "").strip():
            raise ChannelRequestError("Enter the API key.")
        self.account.set_credentials({"base_url": base, "api_key": api_key.strip()})
        info = self._json(self._request("GET", "account"))  # a wrong key answers 401 here
        creds = self._creds()
        creds["shop_id"] = info.get("shop_id")
        self.account.set_credentials(creds)
        return {"shop_name": info.get("shop_name", ""), "shop_id": info.get("shop_id")}

    def disconnect(self):
        return None

    # ---- import ----
    def import_products(self):
        out, offset = [], 0
        while True:
            data = self._json(self._request("GET", "offers", params={"max": PAGE, "offset": offset}))
            offers = data.get("offers", [])
            for o in offers:
                sku = o["shop_sku"]
                out.append({
                    "external_id": f"sku:{sku}", "title": o.get("product_title") or sku, "description": "", "brand": "", "images": [], "tags": [],
                    "variants": [{"external_id": sku, "inventory_item_id": "", "sku": sku, "gtin": "", "price": o.get("price"),
                                  "quantity": o.get("quantity"), "options": {}, "weight": None}],
                })
            offset += PAGE
            if len(offers) < PAGE or offset >= data.get("total_count", 0):
                return out

    # ---- offers ----
    def _offer_body(self, lv, listing, quantity, price):
        c, cfg = listing.content, self.account.settings
        pid, ptype = product_reference(lv.variant, c)
        if not pid:
            raise ChannelRequestError(f"{lv.channel_sku or lv.variant.sku}: add a UPC/EAN barcode or the Best Buy product ID.")
        body = {
            "shop_sku": lv.channel_sku or lv.variant.sku, "product_id": pid, "product_id_type": ptype,
            "price": float(price), "quantity": int(quantity), "state_code": str(c.get("state_code") or DEFAULT_STATE),
            "update_delete": "update",
        }
        lead = c.get("leadtime_to_ship") if c.get("leadtime_to_ship") not in (None, "") else cfg.get("leadtime_to_ship")
        if lead not in (None, ""):
            body["leadtime_to_ship"] = int(lead)
        if c.get("description"):
            body["description"] = str(c["description"])[:2000]
        return body

    def _submit(self, offers):
        """OF24. Mirakl checks the offers afterwards and gives an import ID to follow."""
        data = self._json(self._request("POST", "offers", json={"offers": offers}))
        return str(data.get("import_id") or "")

    def publish(self, listing_id):
        from apps.listings.models import Listing
        from apps.listings.validation import bestbuy_problems
        from apps.stock.services import current_channel_quantity

        listing = Listing.objects.select_related("channel_account", "product").get(pk=listing_id)
        problems = bestbuy_problems(listing)
        if problems:
            raise ChannelRequestError(" | ".join(problems))
        lvs = list(listing.variants.select_related("variant"))
        quantities = {str(lv.pk): current_channel_quantity(lv) for lv in lvs}
        offers = [self._offer_body(lv, listing, quantities[str(lv.pk)], lv.price or listing.price) for lv in lvs]
        import_id = self._submit(offers)
        skus = {str(lv.pk): lv.channel_sku or lv.variant.sku for lv in lvs}
        return {"external_id": f"sku:{skus[str(lvs[0].pk)]}" if len(lvs) == 1 else f"bby{listing.pk}a{listing.channel_account_id}",
                "skus": skus, "quantities": quantities, "import_id": import_id}

    def check_listing(self, listing_id):
        """Has Mirakl finished checking the offers we sent? (OF02, and the error report OF03 when lines failed)."""
        from apps.listings.models import Listing
        listing = Listing.objects.get(pk=listing_id)
        import_id = str(listing.content.get("import_id") or "")
        if not import_id:
            return {"state": "pending", "errors": []}
        return self.import_result(import_id)

    def import_result(self, import_id):
        info = self._json(self._request("GET", f"offers/imports/{quote(str(import_id), safe='')}"))
        status = info.get("status")
        if status in ("WAITING", "RUNNING", "WAITING_SYNCHRONIZATION_PRODUCT", None):
            return {"state": "pending", "errors": []}
        if status == "FAILED" or info.get("lines_in_error"):
            errors = []
            if info.get("has_error_report"):
                report = self._request("GET", f"offers/imports/{quote(str(import_id), safe='')}/error_report").text
                errors = [ln.strip().strip('"') for ln in report.splitlines()[1:6] if ln.strip()]
            return {"state": "error", "errors": errors or [info.get("reason_status") or "Best Buy did not accept these offers."]}
        return {"state": "live", "errors": []}

    def remote_problems(self, listing):
        return []  # nothing to look up: the catalog product is found by Best Buy when the offer is checked

    def end_listing(self, listing_id):
        from apps.listings.models import Listing
        listing = Listing.objects.select_related("channel_account", "product").get(pk=listing_id)
        offers = []
        for lv in listing.variants.select_related("variant"):
            body = self._offer_body(lv, listing, 0, lv.price or listing.price)
            body["update_delete"] = "delete"
            offers.append(body)
        return {"import_id": self._submit(offers)}

    # ---- price and stock ----
    def _update(self, listing_variant_id, quantity=None, price=None):
        from apps.listings.models import ListingVariant
        from apps.stock.services import current_channel_quantity
        lv = ListingVariant.objects.select_related("listing__channel_account", "listing__product", "variant").get(pk=listing_variant_id)
        qty = current_channel_quantity(lv) if quantity is None else quantity
        use_price = price if price is not None else (lv.price or lv.listing.price)
        if not use_price:
            raise ChannelRequestError(f"{lv.channel_sku or lv.variant.sku}: no price is set.")
        return {"import_id": self._submit([self._offer_body(lv, lv.listing, qty, use_price)])}

    def update_stock(self, listing_variant_id, quantity):
        return self._update(listing_variant_id, quantity=quantity)

    def update_price(self, listing_variant_id, price):
        return self._update(listing_variant_id, price=price)

    # ---- orders ----
    def import_orders(self, since=None):
        since_dt = datetime.fromisoformat(since) if since else datetime.now(timezone.utc) - timedelta(days=30)
        started = datetime.now(timezone.utc)
        params = {"start_update_date": since_dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "max": PAGE}
        shop = self._creds().get("shop_id")
        if shop:
            params["shop_id"] = shop
        orders, offset = [], 0
        while True:
            data = self._json(self._request("GET", "orders", params={**params, "offset": offset}))
            batch = data.get("orders", [])
            for o in batch:
                n = self._order(o)
                if n:
                    orders.append(n)
            offset += PAGE
            if len(batch) < PAGE or offset >= data.get("total_count", 0):
                break
        return {"orders": orders, "cursor": (started - timedelta(minutes=5)).isoformat()}

    @staticmethod
    def _order(o):
        status = ORDER_STATUS.get(o.get("order_state"))
        if status is None:
            return None
        parse = lambda s: datetime.fromisoformat(s.replace("Z", "+00:00")) if s else None  # noqa: E731
        lines = []
        for li in o.get("order_lines", []):
            tax = sum(float(t.get("amount") or 0) for t in li.get("taxes", []))
            lines.append({"external_id": str(li["order_line_id"]), "sku": li.get("offer_sku", ""), "quantity": li.get("quantity", 1),
                          "price": li.get("price", 0), "tax": tax})
        return {
            "external_id": o["order_id"], "number": o.get("commercial_id") or o["order_id"], "status": status,
            "ordered_at": parse(o.get("created_date")), "ship_by": parse(o.get("shipping_deadline")),
            "currency": o.get("currency_iso_code") or o.get("currency") or "USD", "total": o.get("total_price", "0"), "lines": lines,
            # Best Buy expects the seller to accept an order before shipping it (OR21).
            "needs_acceptance": o.get("order_state") == "WAITING_ACCEPTANCE",
            "line_ids": [ln["external_id"] for ln in lines],
        }

    def accept_order(self, external_order_id, line_ids):
        self._request("PUT", f"orders/{quote(external_order_id, safe='')}/accept",
                      json={"order_lines": [{"accepted": True, "id": i} for i in line_ids]})

    def send_tracking(self, external_order_id, carrier, tracking, **kwargs):
        oid = quote(external_order_id, safe="")
        name = (carrier or "").strip()
        body = {"tracking_number": re.sub(r"[^A-Za-z0-9-]", "", tracking or ""), "carrier_name": name or "Other"}
        try:  # use Best Buy's own carrier code when the name matches one of its carriers
            for c in self._json(self._request("GET", "shipping/carriers")).get("carriers", []):
                if name.lower() in (str(c.get("code", "")).lower(), str(c.get("label", "")).lower()):
                    body = {"tracking_number": body["tracking_number"], "carrier_code": c["code"]}
                    break
        except ChannelRequestError:
            pass
        self._request("PUT", f"orders/{oid}/tracking", json=body)
        self._request("PUT", f"orders/{oid}/ship")  # tells Best Buy the order has shipped
