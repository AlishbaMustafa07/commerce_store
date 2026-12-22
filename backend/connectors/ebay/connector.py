"""eBay Sell APIs (Inventory, Account, Fulfillment, Taxonomy, Identity). OAuth authorization-code flow.

Listings are created through the Inventory API: inventory item (one per SKU) -> offer -> publish.
Several SKUs in one listing use an inventory item group. Note for sellers: listings made through the
Inventory API cannot be edited in Seller Hub, only through the API."""
import base64
import json
import re
import time
from datetime import datetime, timedelta, timezone
from urllib.parse import quote, urlencode

from django.conf import settings
from django.core.cache import cache

from connectors.base import BaseConnector
from connectors.http import ChannelAuthError, ChannelError, ChannelRequestError, call

HOSTS = {
    "production": {"api": "https://api.ebay.com", "apiz": "https://apiz.ebay.com", "auth": "https://auth.ebay.com"},
    "sandbox": {"api": "https://api.sandbox.ebay.com", "apiz": "https://apiz.sandbox.ebay.com", "auth": "https://auth.sandbox.ebay.com"},
}
SCOPE_BASE = "https://api.ebay.com/oauth/api_scope"
USER_SCOPES = [
    f"{SCOPE_BASE}/sell.inventory", f"{SCOPE_BASE}/sell.account", f"{SCOPE_BASE}/sell.fulfillment",
    f"{SCOPE_BASE}/commerce.identity.readonly",
]
MARKETPLACES = {  # marketplace id -> (currency, Content-Language)
    "EBAY_US": ("USD", "en-US"), "EBAY_GB": ("GBP", "en-GB"), "EBAY_DE": ("EUR", "de-DE"), "EBAY_AU": ("AUD", "en-AU"),
    "EBAY_CA": ("CAD", "en-CA"), "EBAY_FR": ("EUR", "fr-FR"), "EBAY_IT": ("EUR", "it-IT"), "EBAY_ES": ("EUR", "es-ES"),
}
REFRESH_MARGIN = 300  # renew an access token that has less than five minutes left
PAGE = 100
CARRIERS = {"ups": "UPS", "usps": "USPS", "fedex": "FedEx", "dhl": "DHL"}


def host(kind="api"):
    return HOSTS.get(settings.EBAY_ENV, HOSTS["production"])[kind]


def basic_header():
    raw = f"{settings.EBAY_CLIENT_ID}:{settings.EBAY_CLIENT_SECRET}".encode()
    return {"Authorization": "Basic " + base64.b64encode(raw).decode()}


def parse_errors(body):
    """eBay sends {"errors":[{errorId, message, longMessage, parameters}]}. Returns that list (or [])."""
    try:
        data = json.loads(body or "{}")
    except ValueError:
        return []
    errs = data.get("errors") if isinstance(data, dict) else None
    return errs if isinstance(errs, list) else []


def error_message(errors):
    parts = [(e.get("longMessage") or e.get("message") or "").strip() for e in errors]
    return " | ".join(dict.fromkeys(p for p in parts if p))[:1500]


def _json_of(r):
    try:
        return r.json() if r.content else {}
    except ValueError:
        return {}


def app_token():
    """A token for calls that need no seller (taxonomy, notification public keys). Cached until it expires."""
    key = f"ebay-app-token:{settings.EBAY_ENV}"
    token = cache.get(key)
    if token:
        return token
    r = call("POST", f"{host()}/identity/v1/oauth2/token", headers=basic_header(),
             data={"grant_type": "client_credentials", "scope": SCOPE_BASE})
    data = r.json()
    cache.set(key, data["access_token"], max(int(data.get("expires_in", 7200)) - 120, 60))
    return data["access_token"]


def consent_url(state):
    query = urlencode({
        "client_id": settings.EBAY_CLIENT_ID, "redirect_uri": settings.EBAY_RUNAME, "response_type": "code",
        "scope": " ".join(USER_SCOPES), "state": state,
    })
    return f"{host('auth')}/oauth2/authorize?{query}"


class Connector(BaseConnector):
    channel = "ebay"

    # ---- plumbing ----
    @property
    def marketplace(self):
        return self.account.settings.get("marketplace", "EBAY_US")

    @property
    def currency(self):
        return MARKETPLACES.get(self.marketplace, ("USD", "en-US"))[0]

    def _token_request(self, form):
        try:
            r = call("POST", f"{host()}/identity/v1/oauth2/token", headers=basic_header(), data=form)
        except ChannelRequestError as exc:
            raise ChannelAuthError("eBay no longer accepts the saved access. Please reconnect.") from exc
        return r.json()

    def _store_tokens(self, data, previous=None):
        now = int(time.time())
        c = dict(previous or {})
        c["access_token"] = data["access_token"]
        c["expires_at"] = now + int(data.get("expires_in", 7200))
        if data.get("refresh_token"):
            c["refresh_token"] = data["refresh_token"]
            c["refresh_expires_at"] = now + int(data.get("refresh_token_expires_in", 47304000))
        self.account.set_credentials(c)
        return c

    def access_token(self, force=False):
        """Access tokens last about two hours. Renew before they run out (the refresh token lasts about 18 months)."""
        c = self.account.get_credentials()
        if not c.get("refresh_token"):
            raise ChannelAuthError("This eBay account is not connected.")
        if force or c.get("expires_at", 0) - time.time() < REFRESH_MARGIN:
            data = self._token_request({"grant_type": "refresh_token", "refresh_token": c["refresh_token"], "scope": " ".join(USER_SCOPES)})
            c = self._store_tokens(data, c)
            self.account.save(update_fields=["credentials_encrypted"])
        return c["access_token"]

    def _request(self, method, path, *, kind="api", token=None, language=False, **kwargs):
        headers = {"Authorization": f"Bearer {token or self.access_token()}", "Accept": "application/json"}
        if language:
            headers["Content-Language"] = MARKETPLACES.get(self.marketplace, ("USD", "en-US"))[1]
        if "json" in kwargs:
            headers["Content-Type"] = "application/json"
        try:
            return call(method, f"{host(kind)}{path}", headers=headers, **kwargs)
        except ChannelRequestError as exc:
            errors = parse_errors(exc.body)
            if errors:
                err = ChannelRequestError(error_message(errors))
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
    def connect(self, state):
        if not (settings.EBAY_CLIENT_ID and settings.EBAY_CLIENT_SECRET and settings.EBAY_RUNAME):
            raise ChannelRequestError("eBay is not set up on this server yet.")
        return consent_url(state)

    def finish_connect(self, code):
        data = self._token_request({"grant_type": "authorization_code", "code": code, "redirect_uri": settings.EBAY_RUNAME})
        self._store_tokens(data)
        who = self._json(self._request("GET", "/commerce/identity/v1/user/", kind="apiz"))
        return {"user_id": who.get("userId", ""), "username": who.get("username", "")}

    def disconnect(self):
        return None  # the seller can revoke access in their eBay account; we forget the tokens

    # ---- account setup: programme, policies, location ----
    def setup_status(self):
        programs = self._json(self._request("GET", "/sell/account/v1/program/get_opted_in_programs")).get("programs", [])
        opted_in = any(p.get("programType") == "SELLING_POLICY_MANAGEMENT" for p in programs)
        out = {"opted_in": opted_in, "fulfillment_policies": [], "payment_policies": [], "return_policies": [], "locations": []}
        if opted_in:
            q = {"marketplace_id": self.marketplace}
            for key, path, field, ident in (
                ("fulfillment_policies", "fulfillment_policy", "fulfillmentPolicies", "fulfillmentPolicyId"),
                ("payment_policies", "payment_policy", "paymentPolicies", "paymentPolicyId"),
                ("return_policies", "return_policy", "returnPolicies", "returnPolicyId"),
            ):
                data = self._json(self._request("GET", f"/sell/account/v1/{path}", params=q))
                out[key] = [{"id": p[ident], "name": p.get("name", "")} for p in data.get(field, [])]
        locs = self._json(self._request("GET", "/sell/inventory/v1/location", params={"limit": 100}))
        out["locations"] = [{"id": loc["merchantLocationKey"], "name": loc.get("name", loc["merchantLocationKey"])} for loc in locs.get("locations", [])]
        return out

    def opt_in_policies(self):
        self._request("POST", "/sell/account/v1/program/opt_in", json={"programType": "SELLING_POLICY_MANAGEMENT"})

    def create_location(self, key, name, country, postal_code, city="", state=""):
        address = {"country": country, "postalCode": postal_code}
        if city:
            address["city"] = city
        if state:
            address["stateOrProvince"] = state
        self._request("POST", f"/sell/inventory/v1/location/{quote(key, safe='')}", json={
            "name": name, "location": {"address": address}, "locationTypes": ["WAREHOUSE"], "merchantLocationStatus": "ENABLED",
        })

    # ---- categories and item specifics (Taxonomy, no seller login needed) ----
    def _tree_id(self):
        key = f"ebay-tree:{settings.EBAY_ENV}:{self.marketplace}"
        tree = cache.get(key)
        if not tree:
            r = self._request("GET", "/commerce/taxonomy/v1/get_default_category_tree_id", token=app_token(),
                              params={"marketplace_id": self.marketplace})
            tree = self._json(r)["categoryTreeId"]
            cache.set(key, tree, 86400)
        return tree

    def category_suggestions(self, query):
        r = self._request("GET", f"/commerce/taxonomy/v1/category_tree/{self._tree_id()}/get_category_suggestions",
                          token=app_token(), params={"q": query})
        return [{"id": s["category"]["categoryId"], "name": s["category"]["categoryName"],
                 "path": " > ".join(a["categoryName"] for a in reversed(s.get("categoryTreeNodeAncestors", [])))}
                for s in self._json(r).get("categorySuggestions", [])]

    def category_aspects(self, category_id):
        """Item specifics for a category. required=True ones must be filled before publishing (LI-6)."""
        key = f"ebay-aspects:{self.marketplace}:{category_id}"
        out = cache.get(key)
        if out is None:
            r = self._request("GET", f"/commerce/taxonomy/v1/category_tree/{self._tree_id()}/get_item_aspects_for_category",
                              token=app_token(), params={"category_id": category_id})
            out = []
            for a in self._json(r).get("aspects", []):
                cons = a.get("aspectConstraint", {})
                out.append({
                    "name": a["localizedAspectName"], "required": bool(cons.get("aspectRequired")),
                    "multiple": cons.get("itemToAspectCardinality") == "MULTI",
                    "free_text": cons.get("aspectMode") == "FREE_TEXT",
                    "values": [v["localizedValue"] for v in a.get("aspectValues", [])][:200],
                })
            cache.set(key, out, 86400)
        return out

    def remote_problems(self, listing):
        c = listing.content
        try:
            required = [a["name"] for a in self.category_aspects(c["category_id"]) if a["required"]]
        except ChannelError as exc:
            return [f"Could not check item specifics: {exc}"]
        have = {k for k, v in (c.get("aspects") or {}).items() if any(str(x).strip() for x in (v if isinstance(v, list) else [v]))}
        option_map = c.get("option_aspects") or {}
        have |= {option_map.get(n, n) for lv in listing.variants.select_related("variant") for n in (lv.variant.options or {})}
        return [f"Item specific required: {n}" for n in required if n not in have]

    # ---- products: import from the seller's eBay inventory ----
    def _pages(self, path, field, params=None):
        offset = 0
        while True:
            data = self._json(self._request("GET", path, params={**(params or {}), "limit": PAGE, "offset": offset}))
            items = data.get(field, [])
            yield from items
            offset += PAGE
            if len(items) < PAGE or offset >= data.get("total", 0):
                return

    def _offers_for(self, sku):
        try:
            data = self._json(self._request("GET", "/sell/inventory/v1/offer", params={"sku": sku, "marketplace_id": self.marketplace, "limit": 20}))
        except ChannelRequestError:
            return None  # a SKU with no offer yet is simply not listed
        for o in data.get("offers", []):
            if o.get("marketplaceId") == self.marketplace:
                return o
        return None

    def import_products(self):
        items = list(self._pages("/sell/inventory/v1/inventory_item", "inventoryItems"))
        groups, singles = {}, []
        for it in items:
            gids = it.get("groupIds") or []
            (groups.setdefault(gids[0], []) if gids else singles).append(it)
        out = []
        for it in singles:
            out.append(self._product(f"sku:{it['sku']}", it["product"].get("title", it["sku"]), it["product"], [it], None))
        for key, members in groups.items():
            try:
                group = self._json(self._request("GET", f"/sell/inventory/v1/inventory_item_group/{quote(key, safe='')}"))
            except ChannelRequestError:
                group = {}
            varies = [s["name"] for s in group.get("variesBy", {}).get("specifications", [])]
            out.append(self._product(key, group.get("title") or members[0]["product"].get("title", key), group or members[0]["product"], members, varies))
        return out

    def _product(self, external_id, title, source, members, varies):
        aspects0 = (members[0]["product"].get("aspects") or {})
        brand = (aspects0.get("Brand") or [""])[0]
        variants = []
        for it in members:
            prod = it["product"]
            aspects = prod.get("aspects") or {}
            offer = self._offers_for(it["sku"])
            qty = (it.get("availability", {}).get("shipToLocationAvailability") or {}).get("quantity")
            gtin = ((prod.get("ean") or prod.get("upc") or prod.get("gtin") or [""]) or [""])[0]
            variants.append({
                "external_id": (offer or {}).get("offerId", ""), "inventory_item_id": it["sku"], "sku": it["sku"], "gtin": gtin,
                "price": ((offer or {}).get("pricingSummary", {}).get("price") or {}).get("value"),
                "quantity": qty,
                "options": {n: (aspects.get(n) or [""])[0] for n in (varies or [])},
                "weight": None,
            })
        return {
            "external_id": external_id, "title": title, "description": source.get("description", ""), "brand": brand,
            "images": source.get("imageUrls") or members[0]["product"].get("imageUrls") or [], "tags": [], "variants": variants,
        }

    # ---- publishing (LI-9) ----
    def publish(self, listing_id):
        """Create or update the inventory items and offers, then publish. Safe to repeat after a failure."""
        from apps.listings.models import Listing
        from apps.listings.validation import ebay_problems
        from apps.stock.services import current_channel_quantity

        listing = Listing.objects.select_related("channel_account", "product").get(pk=listing_id)
        problems = ebay_problems(listing)
        if problems:
            raise ChannelRequestError(" | ".join(problems))
        cfg, c = self.account.settings, listing.content
        lvs = list(listing.variants.select_related("variant"))
        single = len(lvs) == 1 and not (lvs[0].variant.options or {})
        option_map = c.get("option_aspects") or {}
        images = [i for i in (c.get("images") or listing.product.images or []) if i][:24]
        base_aspects = {k: list(v) if isinstance(v, (list, tuple)) else [v] for k, v in (c.get("aspects") or {}).items()}
        try:
            required = [a["name"] for a in self.category_aspects(c["category_id"]) if a["required"]]
        except ChannelError:
            required = []  # the list is a help; eBay itself still checks when publishing
        have = {k for k, v in base_aspects.items() if any(str(x).strip() for x in v)}
        have |= {option_map.get(n, n) for lv in lvs for n in (lv.variant.options or {})}
        missing = [n for n in required if n not in have]
        if missing:
            raise ChannelRequestError("Required item specifics are missing: " + ", ".join(missing))
        offers, quantities = {}, {}
        for lv in lvs:
            sku = lv.channel_sku or lv.variant.sku
            qty = current_channel_quantity(lv)
            quantities[str(lv.pk)] = qty
            aspects = dict(base_aspects)
            for name, value in (lv.variant.options or {}).items():
                aspects[option_map.get(name, name)] = [value]
            product = {"title": c["title"][:80], "description": c.get("description") or c["title"], "aspects": aspects, "imageUrls": images}
            gtin = re.sub(r"\D", "", lv.variant.gtin or "")
            if len(gtin) == 13:
                product["ean"] = [gtin]
            elif len(gtin) == 12:
                product["upc"] = [gtin]
            self._request("PUT", f"/sell/inventory/v1/inventory_item/{quote(sku, safe='')}", language=True, json={
                "condition": c.get("condition", "NEW"), "product": product,
                "availability": {"shipToLocationAvailability": {"quantity": qty}},
            })
            price = lv.price or listing.price
            body = {
                "sku": sku, "marketplaceId": self.marketplace, "format": "FIXED_PRICE", "availableQuantity": qty,
                "categoryId": str(c["category_id"]), "listingDescription": c.get("description") or c["title"],
                "listingPolicies": {"fulfillmentPolicyId": cfg["fulfillment_policy_id"], "paymentPolicyId": cfg["payment_policy_id"],
                                    "returnPolicyId": cfg["return_policy_id"]},
                "merchantLocationKey": cfg["merchant_location_key"], "listingDuration": "GTC",
                "pricingSummary": {"price": {"value": f"{price:.2f}", "currency": self.currency}},
            }
            offers[str(lv.pk)] = self._save_offer(lv.external_id, body)
        if single:
            offer_id = next(iter(offers.values()))
            ebay_listing_id = self._json(self._request("POST", f"/sell/inventory/v1/offer/{offer_id}/publish")).get("listingId", "")
            return {"listing_id": ebay_listing_id, "external_id": f"sku:{lvs[0].channel_sku or lvs[0].variant.sku}", "group_key": "",
                    "offers": offers, "quantities": quantities}
        key = f"grp{listing.pk}a{listing.channel_account_id}"
        specs = {}
        for lv in lvs:
            for name, value in (lv.variant.options or {}).items():
                specs.setdefault(option_map.get(name, name), [])
                if value not in specs[option_map.get(name, name)]:
                    specs[option_map.get(name, name)].append(value)
        group = {
            "inventoryItemGroupKey": key, "title": c["title"][:80], "description": c.get("description") or c["title"],
            "imageUrls": images, "variantSKUs": [lv.channel_sku or lv.variant.sku for lv in lvs], "aspects": base_aspects,
            "variesBy": {"aspectsImageVariesBy": list(specs)[:1], "specifications": [{"name": n, "values": v} for n, v in specs.items()]},
        }
        self._request("PUT", f"/sell/inventory/v1/inventory_item_group/{key}", language=True, json=group)
        r = self._request("POST", "/sell/inventory/v1/offer/publish_by_inventory_item_group",
                          json={"inventoryItemGroupKey": key, "marketplaceId": self.marketplace})
        return {"listing_id": self._json(r).get("listingId", ""), "external_id": key, "group_key": key,
                "offers": offers, "quantities": quantities}

    def _save_offer(self, offer_id, body):
        if offer_id:
            self._request("PUT", f"/sell/inventory/v1/offer/{offer_id}", language=True, json=body)
            return offer_id
        try:
            return self._json(self._request("POST", "/sell/inventory/v1/offer", language=True, json=body))["offerId"]
        except ChannelRequestError as exc:
            # A retry after a lost answer: eBay says the offer exists and tells us its ID.
            for e in getattr(exc, "errors", []):
                if e.get("errorId") == 25002:
                    found = next((p["value"] for p in e.get("parameters", []) if p.get("name") == "offerId"), "")
                    if found:
                        self._request("PUT", f"/sell/inventory/v1/offer/{found}", language=True, json=body)
                        return found
            raise

    def end_listing(self, listing_id):
        """Stops the listing on eBay. Offers stay, so publishing again relists it."""
        from apps.listings.models import Listing
        listing = Listing.objects.select_related("channel_account").get(pk=listing_id)
        key = listing.content.get("group_key")
        if key:
            self._request("POST", "/sell/inventory/v1/offer/withdraw_by_inventory_item_group",
                          json={"inventoryItemGroupKey": key, "marketplaceId": self.marketplace})
        else:
            for lv in listing.variants.exclude(external_id=""):
                self._request("POST", f"/sell/inventory/v1/offer/{lv.external_id}/withdraw")
        return {}

    # ---- price and stock ----
    def _bulk(self, request):
        data = self._json(self._request("POST", "/sell/inventory/v1/bulk_update_price_quantity", json={"requests": [request]}))
        for resp in data.get("responses", []):
            code = resp.get("statusCode", 200)
            if code >= 400:
                msg = error_message(resp.get("errors", [])) or f"eBay refused the update ({code})."
                if code >= 500:
                    raise ChannelError(msg)
                raise ChannelRequestError(msg)

    def update_stock(self, listing_variant_id, quantity):
        from apps.listings.models import ListingVariant
        lv = ListingVariant.objects.select_related("variant").get(pk=listing_variant_id)
        if not lv.external_id:
            raise ChannelRequestError("This item has no eBay offer yet.")
        sku = lv.channel_sku or lv.variant.sku
        self._bulk({"sku": sku, "shipToLocationAvailability": {"quantity": int(quantity)},
                    "offers": [{"offerId": lv.external_id, "availableQuantity": int(quantity)}]})

    def update_price(self, listing_variant_id, price):
        from apps.listings.models import ListingVariant
        lv = ListingVariant.objects.select_related("variant").get(pk=listing_variant_id)
        if not lv.external_id:
            raise ChannelRequestError("This item has no eBay offer yet.")
        self._bulk({"sku": lv.channel_sku or lv.variant.sku,
                    "offers": [{"offerId": lv.external_id, "price": {"value": f"{float(price):.2f}", "currency": self.currency}}]})

    # ---- orders ----
    def import_orders(self, since=None):
        since_dt = datetime.fromisoformat(since) if since else datetime.now(timezone.utc) - timedelta(days=30)
        started = datetime.now(timezone.utc)
        flt = f"lastmodifieddate:[{since_dt.astimezone(timezone.utc).strftime('%Y-%m-%dT%H:%M:%S.000Z')}..]"
        orders, offset = [], 0
        while True:
            # eBay wants the brackets in the filter percent-encoded.
            r = self._request("GET", f"/sell/fulfillment/v1/order?filter={quote(flt, safe='')}&limit=200&offset={offset}")
            data = self._json(r)
            batch = data.get("orders", [])
            for o in batch:
                n = self._order(o)
                if n:
                    orders.append(n)
            offset += 200
            if len(batch) < 200 or offset >= data.get("total", 0):
                break
        return {"orders": orders, "cursor": (started - timedelta(minutes=2)).isoformat()}

    @staticmethod
    def _order(o):
        pay = o.get("orderPaymentStatus")
        if pay not in ("PAID", "FULLY_REFUNDED", "PARTIALLY_REFUNDED"):
            return None  # not paid yet (or payment failed): not a sale
        if (o.get("cancelStatus") or {}).get("cancelState") == "CANCELED":
            status = "cancelled"
        elif pay == "FULLY_REFUNDED":
            status = "refunded"
        elif o.get("orderFulfillmentStatus") == "FULFILLED":
            status = "shipped"
        else:
            status = "new"
        total = (o.get("pricingSummary") or {}).get("total") or {}
        lines, ship_by = [], None
        for li in o.get("lineItems", []):
            tax = sum(float((t.get("amount") or {}).get("value", 0)) for t in li.get("taxes", []))
            lines.append({"external_id": li["lineItemId"], "sku": li.get("sku", ""), "quantity": li.get("quantity", 1),
                          "price": (li.get("lineItemCost") or {}).get("value", 0), "tax": tax})
            by = (li.get("lineItemFulfillmentInstructions") or {}).get("shipByDate")
            if by and (ship_by is None or by < ship_by):
                ship_by = by
        parse = lambda s: datetime.fromisoformat(s.replace("Z", "+00:00")) if s else None  # noqa: E731
        return {
            "external_id": o["orderId"], "number": o["orderId"], "status": status, "ordered_at": parse(o.get("creationDate")),
            "ship_by": parse(ship_by), "currency": total.get("currency", "USD"), "total": total.get("value", "0"), "lines": lines,
        }

    def send_tracking(self, external_order_id, carrier, tracking, **kwargs):
        oid = quote(external_order_id, safe="")
        order = self._json(self._request("GET", f"/sell/fulfillment/v1/order/{oid}"))
        items = [{"lineItemId": li["lineItemId"], "quantity": li.get("quantity", 1)} for li in order.get("lineItems", [])]
        if not items:
            raise ChannelRequestError("eBay has no items for this order.")
        self._request("POST", f"/sell/fulfillment/v1/order/{oid}/shipping_fulfillment", json={
            "lineItems": items, "shippedDate": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z"),
            "shippingCarrierCode": CARRIERS.get((carrier or "").strip().lower(), (carrier or "").strip()),
            "trackingNumber": re.sub(r"[^A-Za-z0-9]", "", tracking or ""),  # eBay accepts letters and digits only
        })
