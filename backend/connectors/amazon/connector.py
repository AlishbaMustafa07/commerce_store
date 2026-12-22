"""Amazon Selling Partner API (SP-API). Sellers approve access in Seller Central; we keep a Login with Amazon
refresh token (it does not expire unless the seller revokes access) and exchange it for one-hour access tokens.

Listings: Listings Items API (one SKU = one offer). Product types and their required attributes: Product Type
Definitions API. Orders: Orders API v0, asked without buyer details so no restricted data is needed."""
import re
import time
from decimal import Decimal, InvalidOperation
from datetime import datetime, timedelta, timezone
from urllib.parse import quote, urlparse

from django.conf import settings
from django.core.cache import cache

from connectors.base import BaseConnector
from connectors.http import ChannelAuthError, ChannelError, ChannelRequestError, call

LWA_URL = "https://api.amazon.com/auth/o2/token"
REGIONS = {
    "NA": "https://sellingpartnerapi-na.amazon.com", "EU": "https://sellingpartnerapi-eu.amazon.com",
}
SANDBOX = {
    "NA": "https://sandbox.sellingpartnerapi-na.amazon.com", "EU": "https://sandbox.sellingpartnerapi-eu.amazon.com",
}
# code -> (marketplace id, region, currency, language tag, Seller Central address)
MARKETPLACES = {
    "US": ("ATVPDKIKX0DER", "NA", "USD", "en_US", "https://sellercentral.amazon.com"),
    "CA": ("A2EUQ1WTGCTBG2", "NA", "CAD", "en_CA", "https://sellercentral.amazon.ca"),
    "MX": ("A1AM78C64UM0Y8", "NA", "MXN", "es_MX", "https://sellercentral.amazon.com.mx"),
    "UK": ("A1F83G8C2ARO7P", "EU", "GBP", "en_GB", "https://sellercentral-europe.amazon.com"),
    "DE": ("A1PA6795UKMFR9", "EU", "EUR", "de_DE", "https://sellercentral-europe.amazon.com"),
    "FR": ("A13V1IB3VIYZZH", "EU", "EUR", "fr_FR", "https://sellercentral-europe.amazon.com"),
    "IT": ("APJ6JRA9NG5V4", "EU", "EUR", "it_IT", "https://sellercentral-europe.amazon.com"),
    "ES": ("A1RKKUPIHCS9HS", "EU", "EUR", "es_ES", "https://sellercentral-europe.amazon.com"),
}
CALLBACK_HOST = re.compile(r"^sellercentral(-[a-z]+)?\.amazon\.[a-z]{2,3}(\.[a-z]{2})?$")
REFRESH_MARGIN = 300
USER_AGENT = "ListingPlatform/1.0 (Language=Python)"
CARRIERS = {"ups": "UPS", "usps": "USPS", "fedex": "FedEx", "dhl": "DHL"}
# Attributes this platform fills in itself from the listing; sellers are not asked for them.
MANAGED = {
    "item_name", "brand", "product_description", "bullet_point", "main_product_image_locator", "condition_type",
    "purchasable_offer", "fulfillment_availability", "externally_assigned_product_identifier",
    "supplier_declared_has_product_identifier_exemption",
} | {f"other_product_image_locator_{i}" for i in range(1, 9)}


def error_text(errors):
    parts = []
    for e in errors:
        msg = (e.get("message") or e.get("code") or "").strip()
        if msg:
            parts.append(msg)
    return " | ".join(dict.fromkeys(parts))[:1500]


def parse_errors(body):
    import json
    try:
        data = json.loads(body or "{}")
    except ValueError:
        return []
    errs = data.get("errors") if isinstance(data, dict) else None
    return errs if isinstance(errs, list) else []


def valid_callback_uri(uri: str) -> bool:
    """The address Amazon asks us to send the seller back to must really be Seller Central."""
    p = urlparse(uri or "")
    return p.scheme == "https" and bool(CALLBACK_HOST.match(p.hostname or "")) and not p.username and p.port in (None, 443)


def consent_url(marketplace, state):
    from urllib.parse import urlencode
    q = {"application_id": settings.AMAZON_APP_ID, "state": state}
    if settings.AMAZON_APP_BETA:
        q["version"] = "beta"  # for an application still in Draft
    return f"{MARKETPLACES[marketplace][4]}/apps/authorize/consent?{urlencode(q)}"


def lwa_exchange(form):
    data = {**form, "client_id": settings.AMAZON_CLIENT_ID, "client_secret": settings.AMAZON_CLIENT_SECRET}
    try:
        return call("POST", LWA_URL, data=data).json()
    except ChannelRequestError as exc:
        raise ChannelAuthError("Amazon no longer accepts the saved access. Please reconnect.") from exc


class Connector(BaseConnector):
    channel = "amazon"

    # ---- plumbing ----
    @property
    def code(self):
        return self.account.settings.get("marketplace", "US")

    @property
    def mid(self):
        return MARKETPLACES[self.code][0]

    @property
    def currency(self):
        return MARKETPLACES[self.code][2]

    @property
    def lang(self):
        return MARKETPLACES[self.code][3]

    @property
    def seller(self):
        return self.account.get_credentials().get("selling_partner_id", "")

    def _base(self):
        hosts = SANDBOX if settings.AMAZON_ENV == "sandbox" else REGIONS
        return hosts[MARKETPLACES[self.code][1]]

    def access_token(self):
        c = self.account.get_credentials()
        if not c.get("refresh_token"):
            raise ChannelAuthError("This Amazon account is not connected.")
        if c.get("expires_at", 0) - time.time() < REFRESH_MARGIN:
            data = lwa_exchange({"grant_type": "refresh_token", "refresh_token": c["refresh_token"]})
            c["access_token"], c["expires_at"] = data["access_token"], int(time.time()) + int(data.get("expires_in", 3600))
            self.account.set_credentials(c)
            self.account.save(update_fields=["credentials_encrypted"])
        return c["access_token"]

    def _request(self, method, path, **kwargs):
        headers = {"x-amz-access-token": self.access_token(), "User-Agent": USER_AGENT, "Accept": "application/json"}
        try:
            return call(method, f"{self._base()}{path}", headers=headers, **kwargs)
        except ChannelRequestError as exc:
            errors = parse_errors(exc.body)
            if errors:
                err = ChannelRequestError(error_text(errors))
                err.status_code, err.body, err.errors = exc.status_code, exc.body, errors
                raise err from exc
            raise

    @staticmethod
    def _json(r):
        try:
            return r.json() if r.content else {}
        except ValueError:
            return {}

    # ---- connecting ----
    def connect(self, state=None):
        if not (settings.AMAZON_APP_ID and settings.AMAZON_CLIENT_ID and settings.AMAZON_CLIENT_SECRET):
            raise ChannelRequestError("Amazon is not set up on this server yet.")
        return consent_url(self.code, state or "")

    def finish_connect(self, code, selling_partner_id):
        redirect = f"{settings.BACKEND_URL}/api/v1/channels/amazon/callback/"
        data = lwa_exchange({"grant_type": "authorization_code", "code": code, "redirect_uri": redirect})
        self.account.set_credentials({
            "refresh_token": data["refresh_token"], "access_token": data.get("access_token", ""),
            "expires_at": int(time.time()) + int(data.get("expires_in", 3600)), "selling_partner_id": selling_partner_id,
        })

    def disconnect(self):
        return None  # the seller can revoke the app in Seller Central; we forget the token

    # ---- product types (which attributes a category needs) ----
    def product_type_search(self, keywords):
        r = self._request("GET", "/definitions/2020-09-01/productTypes", params={"keywords": keywords, "marketplaceIds": self.mid})
        return [{"name": p["name"], "display_name": p.get("displayName", p["name"])} for p in self._json(r).get("productTypes", [])][:30]

    def product_type_attributes(self, product_type):
        key = f"amz-pt:{self.mid}:{product_type}"
        out = cache.get(key)
        if out is None:
            r = self._request("GET", f"/definitions/2020-09-01/productTypes/{quote(product_type, safe='')}", params={
                "marketplaceIds": self.mid, "requirements": "LISTING", "locale": "DEFAULT", "productTypeVersion": "LATEST"})
            link = (self._json(r).get("schema") or {}).get("link", {}).get("resource", "")
            p = urlparse(link)
            if p.scheme != "https" or not (p.hostname or "").endswith(".amazonaws.com"):
                raise ChannelRequestError("Amazon sent an unexpected schema address.")
            schema = call("GET", link).json()
            required = set(schema.get("required", []))
            props = schema.get("properties", {})
            out = [{"name": n, "title": props.get(n, {}).get("title", n), "required": n in required, "managed": n in MANAGED}
                   for n in list(schema.get("required", [])) + [n for n in props if n not in required][:40]]
            cache.set(key, out, 86400)
        return out

    def remote_problems(self, listing):
        """What Amazon says is still missing (needs a network call, so it is separate from the local checks)."""
        c = listing.content
        try:
            attrs = self.product_type_attributes(c["product_type"])
        except ChannelError as exc:
            return [f"Could not check required attributes: {exc}"]
        have = set(c.get("attributes") or {}) | MANAGED
        have |= {(c.get("option_attributes") or {}).get(n, n) for lv in listing.variants.select_related("variant") for n in (lv.variant.options or {})}
        return [f"Amazon needs the attribute: {a['title']} ({a['name']})" for a in attrs if a["required"] and a["name"] not in have]

    # ---- import ----
    def import_products(self):
        out, token = [], None
        while True:
            params = {"marketplaceIds": self.mid, "includedData": "summaries,offers,fulfillmentAvailability", "pageSize": 20}
            if token:
                params["pageToken"] = token
            data = self._json(self._request("GET", f"/listings/2021-08-01/items/{quote(self.seller, safe='')}", params=params))
            for it in data.get("items", []):
                out.append(self._item(it))
            token = (data.get("pagination") or {}).get("nextToken")
            if not token:
                return out

    def _item(self, it):
        sku = it["sku"]
        summary = next((s for s in it.get("summaries", []) if s.get("marketplaceId") == self.mid), (it.get("summaries") or [{}])[0])
        offer = next((o for o in it.get("offers", []) if o.get("marketplaceId") == self.mid), {})
        avail = it.get("fulfillmentAvailability") or []
        mfn = next((a for a in avail if a.get("fulfillmentChannelCode") == "DEFAULT"), None)
        fba = bool(avail) and mfn is None  # Amazon holds and counts this stock itself: we must never overwrite it
        price = (offer.get("price") or {}).get("amount")
        return {
            "external_id": f"sku:{sku}", "title": summary.get("itemName") or sku, "description": "", "brand": "",
            "images": [(summary.get("mainImage") or {}).get("link")] if summary.get("mainImage") else [], "tags": [],
            "variants": [{"external_id": sku, "inventory_item_id": "FBA" if fba else "", "sku": sku, "gtin": "",
                          "price": price, "quantity": None if fba or mfn is None else mfn.get("quantity"), "options": {}, "weight": None}],
        }

    # ---- publishing ----
    def _attributes(self, listing, lv, qty):
        from apps.listings.models import Listing  # noqa: F401  (documents the dependency)
        mk, lang, c = self.mid, self.lang, listing.content
        lt = lambda v: [{"value": v, "language_tag": lang, "marketplace_id": mk}]  # noqa: E731
        attrs = {}
        for name, v in (c.get("attributes") or {}).items():
            attrs[name] = v if isinstance(v, list) else lt(str(v))
            for entry in attrs[name]:
                if isinstance(entry, dict):
                    entry.setdefault("marketplace_id", mk)
        for opt, value in (lv.variant.options or {}).items():
            attrs[(c.get("option_attributes") or {}).get(opt, opt.lower())] = lt(str(value))
        attrs["item_name"] = lt(c["title"])
        attrs["brand"] = lt(c.get("brand") or listing.product.brand)
        attrs["product_description"] = lt(c.get("description") or c["title"])
        if c.get("bullets"):
            attrs["bullet_point"] = [{"value": b, "language_tag": lang, "marketplace_id": mk} for b in c["bullets"][:5]]
        images = [i for i in (c.get("images") or listing.product.images or []) if i]
        attrs["main_product_image_locator"] = [{"media_location": images[0], "marketplace_id": mk}]
        for i, url in enumerate(images[1:9], 1):
            attrs[f"other_product_image_locator_{i}"] = [{"media_location": url, "marketplace_id": mk}]
        attrs["condition_type"] = [{"value": "new_new", "marketplace_id": mk}]
        price = lv.price or listing.price
        attrs["purchasable_offer"] = [{"marketplace_id": mk, "currency": self.currency,
                                       "our_price": [{"schedule": [{"value_with_tax": float(price)}]}]}]
        attrs["fulfillment_availability"] = [{"fulfillment_channel_code": "DEFAULT", "quantity": int(qty)}]
        gtin = re.sub(r"\D", "", lv.variant.gtin or "")
        kind = {12: "upc", 13: "ean", 14: "gtin"}.get(len(gtin))
        if kind:
            attrs["externally_assigned_product_identifier"] = [{"type": kind, "value": gtin, "marketplace_id": mk}]
        else:
            attrs["supplier_declared_has_product_identifier_exemption"] = [{"value": True, "marketplace_id": mk}]
        return attrs

    def publish(self, listing_id):
        """Sends each SKU to Amazon. Amazon checks it afterwards, so the listing is "in review" until check_listing says more."""
        from apps.listings.models import Listing
        from apps.listings.validation import amazon_problems
        from apps.stock.services import current_channel_quantity

        listing = Listing.objects.select_related("channel_account", "product").get(pk=listing_id)
        problems = amazon_problems(listing)
        if not problems:
            problems = self.remote_problems(listing)
        if problems:
            raise ChannelRequestError(" | ".join(problems))
        skus, quantities = {}, {}
        lvs = list(listing.variants.select_related("variant"))
        for lv in lvs:
            sku = lv.channel_sku or lv.variant.sku
            qty = current_channel_quantity(lv)
            body = {"productType": listing.content["product_type"], "requirements": "LISTING",
                    "attributes": self._attributes(listing, lv, qty)}
            r = self._request("PUT", f"/listings/2021-08-01/items/{quote(self.seller, safe='')}/{quote(sku, safe='')}",
                              params={"marketplaceIds": self.mid, "issueLocale": self.lang}, json=body)
            self._check_submission(self._json(r), sku)
            skus[str(lv.pk)], quantities[str(lv.pk)] = sku, qty
        single = len(lvs) == 1
        return {"external_id": f"sku:{skus[str(lvs[0].pk)]}" if single else f"amz{listing.pk}a{listing.channel_account_id}",
                "skus": skus, "quantities": quantities}

    @staticmethod
    def _check_submission(data, sku):
        if data.get("status") == "ACCEPTED":
            return
        errs = [i.get("message", "") for i in data.get("issues", []) if i.get("severity") == "ERROR"] or ["Amazon did not accept this item."]
        raise ChannelRequestError(f"{sku}: " + " | ".join(dict.fromkeys(e for e in errs if e)))

    def check_listing(self, listing_id):
        """Asked a few minutes after publishing: is it buyable yet, or did Amazon find errors?"""
        from apps.listings.models import Listing
        listing = Listing.objects.select_related("channel_account").get(pk=listing_id)
        states, errors = [], []
        for lv in listing.variants.select_related("variant"):
            sku = lv.channel_sku or lv.variant.sku
            try:
                data = self._json(self._request("GET", f"/listings/2021-08-01/items/{quote(self.seller, safe='')}/{quote(sku, safe='')}", params={
                    "marketplaceIds": self.mid, "includedData": "summaries,issues", "issueLocale": self.lang}))
            except ChannelRequestError as exc:
                if exc.status_code == 404:  # Amazon has not created it yet
                    states.append("pending")
                    continue
                raise
            found = [i.get("message", "") for i in data.get("issues", []) if i.get("severity") == "ERROR"]
            status = {s for summ in data.get("summaries", []) for s in summ.get("status", [])}
            if found:
                errors += [f"{sku}: {m}" for m in found]
                states.append("error")
            elif "BUYABLE" in status:
                states.append("live")
            else:
                states.append("pending")
        state = "error" if "error" in states else "pending" if "pending" in states or not states else "live"
        return {"state": state, "errors": errors}

    def end_listing(self, listing_id):
        """Removes the seller's offers for these SKUs. Publishing again recreates them."""
        from apps.listings.models import Listing
        listing = Listing.objects.get(pk=listing_id)
        for lv in listing.variants.select_related("variant"):
            sku = lv.channel_sku or lv.variant.sku
            try:
                self._request("DELETE", f"/listings/2021-08-01/items/{quote(self.seller, safe='')}/{quote(sku, safe='')}",
                              params={"marketplaceIds": self.mid})
            except ChannelRequestError as exc:
                if exc.status_code != 404:  # already gone is fine
                    raise
        return {}

    # ---- price and stock ----
    def _patch(self, sku, path, value):
        r = self._request("PATCH", f"/listings/2021-08-01/items/{quote(self.seller, safe='')}/{quote(sku, safe='')}",
                          params={"marketplaceIds": self.mid, "issueLocale": self.lang},
                          json={"productType": "PRODUCT", "patches": [{"op": "replace", "path": path, "value": value}]})
        self._check_submission(self._json(r), sku)

    def _sku(self, listing_variant_id):
        from apps.listings.models import ListingVariant
        lv = ListingVariant.objects.select_related("variant").get(pk=listing_variant_id)
        if lv.inventory_item_id == "FBA":
            raise ChannelRequestError("This item is fulfilled by Amazon (FBA); Amazon manages its stock.")
        return lv.channel_sku or lv.variant.sku

    def update_stock(self, listing_variant_id, quantity):
        self._patch(self._sku(listing_variant_id), "/attributes/fulfillment_availability",
                    [{"fulfillment_channel_code": "DEFAULT", "quantity": int(quantity)}])

    def update_price(self, listing_variant_id, price):
        self._patch(self._sku(listing_variant_id), "/attributes/purchasable_offer", [{
            "marketplace_id": self.mid, "currency": self.currency,
            "our_price": [{"schedule": [{"value_with_tax": float(price)}]}]}])

    def competitive_offers(self, listing_variant_id):
        """Current offers on this item (Product Pricing API), for the repricer. Needs the Pricing role on the app."""
        sku = self._sku(listing_variant_id)
        r = self._request("GET", f"/products/pricing/v0/listings/{quote(sku, safe='')}/offers",
                          params={"MarketplaceId": self.mid, "ItemCondition": "New", "CustomerType": "Consumer"})
        offers = []
        for o in self._json(r).get("payload", {}).get("Offers", []) or []:
            try:
                price = Decimal(str((o.get("ListingPrice") or {}).get("Amount")))
                shipping = Decimal(str((o.get("Shipping") or {}).get("Amount") or 0))
            except (InvalidOperation, TypeError):
                continue
            offers.append({"seller_id": o.get("SellerId", ""), "landed": price + shipping, "mine": bool(o.get("MyOffer")),
                           "buy_box": bool(o.get("IsBuyBoxWinner")), "shipping": shipping})
        return offers

    # ---- orders ----
    def import_orders(self, since=None):
        since_dt = datetime.fromisoformat(since) if since else datetime.now(timezone.utc) - timedelta(days=30)
        started = datetime.now(timezone.utc)
        # Amazon wants the start time to be at least two minutes in the past.
        since_dt = min(since_dt, started - timedelta(minutes=3))
        params = {"MarketplaceIds": self.mid, "LastUpdatedAfter": since_dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}
        orders = []
        while True:
            payload = self._json(self._request("GET", "/orders/v0/orders", params=params)).get("payload", {})
            for o in payload.get("Orders", []):
                n = self._order(o)
                if n:
                    orders.append(n)
            token = payload.get("NextToken")
            if not token:
                break
            params = {"NextToken": token}
        return {"orders": orders, "cursor": (started - timedelta(minutes=5)).isoformat()}

    def _order(self, o):
        status = {"Unshipped": "new", "PartiallyShipped": "new", "Shipped": "shipped", "Canceled": "cancelled"}.get(o.get("OrderStatus"))
        # Pending orders are not paid yet. FBA orders (AFN) are packed by Amazon from stock Amazon counts, not ours.
        if status is None or o.get("FulfillmentChannel") == "AFN":
            return None
        oid = o["AmazonOrderId"]
        items = self._json(self._request("GET", f"/orders/v0/orders/{quote(oid, safe='')}/orderItems")).get("payload", {}).get("OrderItems", [])
        amount = lambda m: (m or {}).get("Amount", 0)  # noqa: E731
        total = o.get("OrderTotal") or {}
        parse = lambda s: datetime.fromisoformat(s.replace("Z", "+00:00")) if s else None  # noqa: E731
        return {
            "external_id": oid, "number": oid, "status": status, "ordered_at": parse(o.get("PurchaseDate")),
            "ship_by": parse(o.get("LatestShipDate")), "currency": total.get("CurrencyCode", self.currency), "total": total.get("Amount", "0"),
            "lines": [{"external_id": i["OrderItemId"], "sku": i.get("SellerSKU", ""), "quantity": i.get("QuantityOrdered", 1),
                       "price": amount(i.get("ItemPrice")), "tax": amount(i.get("ItemTax"))} for i in items],
        }

    def send_tracking(self, external_order_id, carrier, tracking, **kwargs):
        oid = quote(external_order_id, safe="")
        items = self._json(self._request("GET", f"/orders/v0/orders/{oid}/orderItems")).get("payload", {}).get("OrderItems", [])
        if not items:
            raise ChannelRequestError("Amazon has no items for this order.")
        name = CARRIERS.get((carrier or "").strip().lower())
        self._request("POST", f"/orders/v0/orders/{oid}/shipmentConfirmation", json={
            "marketplaceId": self.mid,
            "packageDetail": {
                "packageReferenceId": "1", "carrierCode": name or "Other", "carrierName": name or (carrier or "Other").strip(),
                "shippingMethod": "Standard", "trackingNumber": re.sub(r"[^A-Za-z0-9]", "", tracking or ""),
                "shipDate": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "orderItems": [{"orderItemId": i["OrderItemId"], "quantity": i.get("QuantityOrdered", 1)} for i in items],
            },
        })
