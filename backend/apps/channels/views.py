import logging
import re
import secrets
from urllib.parse import urlencode

from django.conf import settings
from django.http import HttpResponseRedirect
from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.audit import services as audit
from apps.catalog.models import ImportJob
from apps.workspaces.mixins import WorkspaceScopedMixin
from apps.workspaces.models import Role
from apps.workspaces.permissions import WorkspaceRolePermission
from connectors import IMPLEMENTED, get_connector
from connectors.amazon.connector import MARKETPLACES as AMAZON_SITES
from connectors.amazon.connector import consent_url as amazon_consent_url
from connectors.amazon.connector import valid_callback_uri
from connectors.bestbuy.connector import normalize_base_url
from connectors.ebay.connector import MARKETPLACES
from connectors.http import ChannelError, ChannelRequestError, assert_public_https_url
from connectors.shopify.connector import valid_shop
from connectors.woocommerce.connector import normalize_store_url
from sync.engine import enqueue

from .models import ChannelAccount, ConnectionStatus
from .serializers import ChannelAccountSerializer, ConfigureSerializer
from .services import make_state, read_state

MANAGE = {Role.OWNER, Role.ADMIN}
logger = logging.getLogger(__name__)
EBAY_SIGNIN = {"EBAY_US": "com", "EBAY_GB": "co.uk", "EBAY_DE": "de", "EBAY_AU": "com.au", "EBAY_CA": "ca",
               "EBAY_FR": "fr", "EBAY_IT": "it", "EBAY_ES": "es"}
FRONT = lambda path: f"{settings.FRONTEND_URL}{path}"  # noqa: E731


class ChannelAccountViewSet(WorkspaceScopedMixin, viewsets.ReadOnlyModelViewSet):
    queryset = ChannelAccount.objects.all().order_by("id")
    serializer_class = ChannelAccountSerializer
    write_roles = MANAGE  # only Owner/Admin manage channels

    @action(detail=True, methods=["post"])
    def disconnect(self, request, pk=None):
        """AC-6: stop syncing, leave live listings untouched."""
        acct = self.get_object()
        acct.status = ConnectionStatus.DISCONNECTED
        acct.credentials_encrypted = b""
        acct.save(update_fields=["status", "credentials_encrypted"])
        audit.log(request.user, request.workspace, "channel.disconnected", acct)
        return Response(self.get_serializer(acct).data)

    @action(detail=True, methods=["patch"])
    def configure(self, request, pk=None):
        """ST-4 and Shopify locations: buffer, maximum shown quantity, which locations count."""
        acct = self.get_object()
        ser = ConfigureSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        d = dict(ser.validated_data)
        if "name" in d:
            acct.name = d.pop("name")
        acct.settings.update(d)
        acct.save(update_fields=["name", "settings"])
        return Response(self.get_serializer(acct).data)

    def _live(self, acct):
        if acct.status != ConnectionStatus.CONNECTED:
            raise ValidationError("Reconnect this channel first.")
        if acct.channel not in IMPLEMENTED:
            raise ValidationError("This channel is not available yet.")

    @action(detail=True, methods=["post"], url_path="import-products")
    def import_products(self, request, pk=None):
        """PR-1: bring the channel's products into the catalog. Returns a job ID."""
        acct = self.get_object()
        self._live(acct)
        job = ImportJob.objects.create(workspace=request.workspace, created_by=request.user, kind="channel_import")
        enqueue(acct, "import_products", f"import:{job.pk}", {"import_job_id": job.pk})
        job.refresh_from_db()
        return Response({"job_id": job.pk, "status": job.status}, status=202)

    @action(detail=True, methods=["post"], url_path="sync-orders")
    def sync_orders(self, request, pk=None):
        acct = self.get_object()
        self._live(acct)
        enqueue(acct, "import_orders", f"orders-manual:{acct.pk}:{secrets.token_hex(4)}")
        return Response(status=202)

    @action(detail=True, methods=["get"])
    def locations(self, request, pk=None):
        acct = self.get_object()
        if acct.channel != "shopify":
            raise ValidationError("Only Shopify has locations.")
        self._live(acct)
        try:
            return Response(get_connector("shopify")(acct).list_locations())
        except ChannelError as exc:
            raise ValidationError(str(exc))


    def _ebay(self, acct):
        if acct.channel != "ebay":
            raise ValidationError("This is only for eBay accounts.")
        self._live(acct)
        return get_connector("ebay")(acct)

    @action(detail=True, methods=["get"], url_path="ebay-setup")
    def ebay_setup(self, request, pk=None):
        """Policies and locations the seller can choose from (needed before the first listing)."""
        try:
            return Response(self._ebay(self.get_object()).setup_status())
        except ChannelError as exc:
            raise ValidationError(str(exc))

    @action(detail=True, methods=["post"], url_path="ebay-opt-in")
    def ebay_opt_in(self, request, pk=None):
        """Business policies must be switched on once per seller account."""
        try:
            self._ebay(self.get_object()).opt_in_policies()
        except ChannelError as exc:
            raise ValidationError(str(exc))
        return Response(status=202)

    @action(detail=True, methods=["post"], url_path="ebay-location")
    def ebay_location(self, request, pk=None):
        acct = self.get_object()
        d = request.data
        country, postal = (d.get("country") or "").upper(), (d.get("postal_code") or "").strip()
        if len(country) != 2 or not postal:
            raise ValidationError("Enter a two-letter country and a postal code.")
        key = f"loc-{secrets.token_hex(4)}"
        try:
            self._ebay(acct).create_location(key, (d.get("name") or "Warehouse")[:100], country, postal[:20], (d.get("city") or "")[:60], (d.get("state") or "")[:60])
        except ChannelError as exc:
            raise ValidationError(str(exc))
        acct.settings["merchant_location_key"] = key
        acct.save(update_fields=["settings"])
        return Response({"merchant_location_key": key}, status=201)

    @action(detail=True, methods=["get"], url_path="ebay-categories")
    def ebay_categories(self, request, pk=None):
        q = (request.query_params.get("q") or "").strip()
        if len(q) < 2:
            raise ValidationError("Type at least two letters.")
        try:
            return Response(self._ebay(self.get_object()).category_suggestions(q[:350]))
        except ChannelError as exc:
            raise ValidationError(str(exc))

    @action(detail=True, methods=["get"], url_path="ebay-aspects")
    def ebay_aspects(self, request, pk=None):
        cid = (request.query_params.get("category_id") or "").strip()
        if not cid.isdigit():
            raise ValidationError("Choose a category.")
        try:
            return Response(self._ebay(self.get_object()).category_aspects(cid))
        except ChannelError as exc:
            raise ValidationError(str(exc))


    def _amazon(self, acct):
        if acct.channel != "amazon":
            raise ValidationError("This is only for Amazon accounts.")
        self._live(acct)
        return get_connector("amazon")(acct)

    @action(detail=True, methods=["get"], url_path="amazon-product-types")
    def amazon_product_types(self, request, pk=None):
        q = (request.query_params.get("q") or "").strip()
        if len(q) < 2:
            raise ValidationError("Type at least two letters.")
        try:
            return Response(self._amazon(self.get_object()).product_type_search(q[:100]))
        except ChannelError as exc:
            raise ValidationError(str(exc))

    @action(detail=True, methods=["get"], url_path="amazon-attributes")
    def amazon_attributes(self, request, pk=None):
        pt = (request.query_params.get("product_type") or "").strip()
        if not re.fullmatch(r"[A-Z0-9_]{1,80}", pt):
            raise ValidationError("Choose a product type.")
        try:
            return Response(self._amazon(self.get_object()).product_type_attributes(pt))
        except ChannelError as exc:
            raise ValidationError(str(exc))


class ConnectView(APIView):
    """Start connecting a channel. Returns the address the seller approves access at."""
    permission_classes = [WorkspaceRolePermission]
    write_roles = MANAGE

    def post(self, request, channel):
        ws = request.workspace
        if channel == "woocommerce":
            try:
                url = normalize_store_url(request.data.get("store_url"))
                assert_public_https_url(url)
            except ChannelRequestError as exc:
                raise ValidationError({"store_url": str(exc)})
            key = url.split("://", 1)[1]
            consumer_key = str(request.data.get("consumer_key") or "").strip()
            consumer_secret = str(request.data.get("consumer_secret") or "").strip()
            if consumer_key or consumer_secret:
                return self._woocommerce_keys(request, url, consumer_key, consumer_secret)
            account, _ = ChannelAccount.objects.get_or_create(
                workspace=ws, channel="woocommerce", external_key=key, defaults={"name": key})
            account.settings["store_url"] = url
            account.save(update_fields=["settings"])
            state = make_state(account)
            auth_url = get_connector("woocommerce")(account).connect(
                store_url=url, state=state, return_url=FRONT("/channels?connected=woocommerce"),
                callback_url=f"{settings.BACKEND_URL}/api/v1/channels/woocommerce/callback/")
        elif channel == "shopify":
            shop = (request.data.get("shop") or "").strip().lower().removeprefix("https://").rstrip("/")
            if not valid_shop(shop):
                raise ValidationError({"shop": "Enter the shop address, like my-shop.myshopify.com."})
            if not settings.SHOPIFY_API_KEY or not settings.SHOPIFY_API_SECRET:
                if settings.DEMO_CHANNEL_LOGIN:
                    return Response({"authorize_url": f"https://{shop}/admin"})
                raise ValidationError("Shopify is not set up on this server yet.")
            account, _ = ChannelAccount.objects.get_or_create(
                workspace=ws, channel="shopify", external_key=shop, defaults={"name": shop})
            state = make_state(account)
            auth_url = get_connector("shopify")(account).connect(
                shop=shop, state=state, redirect_uri=f"{settings.BACKEND_URL}/api/v1/channels/shopify/callback/")
        elif channel == "ebay":
            marketplace = (request.data.get("marketplace") or "EBAY_US").upper()
            if marketplace not in MARKETPLACES:
                raise ValidationError({"marketplace": "Choose a supported eBay site."})
            if settings.DEMO_CHANNEL_LOGIN and not (settings.EBAY_CLIENT_ID and settings.EBAY_CLIENT_SECRET and settings.EBAY_RUNAME):
                return Response({"authorize_url": f"https://signin.ebay.{EBAY_SIGNIN[marketplace]}/"})
            # The real seller is learned when eBay sends them back; until then the key is a placeholder.
            account = ChannelAccount.objects.create(
                workspace=ws, channel="ebay", name=f"eBay {marketplace[5:]}", country=marketplace[5:7] if len(marketplace) > 6 else "US",
                external_key=f"{marketplace}:pending-{secrets.token_hex(6)}", settings={"marketplace": marketplace})
            state = make_state(account)
            try:
                auth_url = get_connector("ebay")(account).connect(state=state)
            except ChannelRequestError as exc:
                account.delete()
                raise ValidationError(str(exc))
        elif channel == "amazon":
            return self._amazon_connect(request)
        elif channel == "bestbuy":
            return self._bestbuy_connect(request)
        else:
            raise ValidationError("This channel is not available yet.")
        audit.log(request.user, ws, "channel.connect_started", account)
        return Response({"account": account.pk, "authorize_url": auth_url})


    def _woocommerce_keys(self, request, url, consumer_key, consumer_secret):
        """The seller pastes a REST API key made in their store. Needs no callback, so it also works
        when this server has no public address."""
        ws = request.workspace
        if not consumer_key.startswith("ck_") or not consumer_secret.startswith("cs_"):
            raise ValidationError({"consumer_key": "Paste both keys: the consumer key starts with ck_ and the secret with cs_."})
        key = url.split("://", 1)[1]
        account, created = ChannelAccount.objects.get_or_create(
            workspace=ws, channel="woocommerce", external_key=key, defaults={"name": key})
        account.settings["store_url"] = url
        connector = get_connector("woocommerce")(account)
        try:
            connector.connect_with_keys(url, consumer_key, consumer_secret, secrets.token_urlsafe(32))
        except ChannelError as exc:
            if created:
                account.delete()
            raise ValidationError({"consumer_key": f"The store did not accept these keys. {exc}"})
        account.status, account.last_error = ConnectionStatus.CONNECTED, ""
        account.save(update_fields=["credentials_encrypted", "status", "last_error", "settings"])
        if settings.BACKEND_URL.startswith("https://"):
            try:
                connector.register_webhooks(f"{settings.BACKEND_URL}/api/v1/webhooks/woocommerce/{account.pk}/")
            except ChannelError as exc:  # scheduled checks still work
                account.last_error = f"Fast updates are off: {exc}"
                account.save(update_fields=["last_error"])
        audit.log(request.user, ws, "channel.connected", account)
        return Response({"account": account.pk, "connected": True})

    def _bestbuy_connect(self, request):
        """Best Buy has no approval page: the seller pastes the marketplace address and an API key from their portal."""
        ws = request.workspace
        try:
            base = normalize_base_url(request.data.get("base_url"))
            assert_public_https_url(base)
        except ChannelRequestError as exc:
            raise ValidationError({"base_url": str(exc)})
        key = base.split("://", 1)[1]
        account, created = ChannelAccount.objects.get_or_create(workspace=ws, channel="bestbuy", external_key=key, defaults={"name": f"Best Buy ({key})"})
        try:
            info = get_connector("bestbuy")(account).connect(base, str(request.data.get("api_key") or ""))
        except ChannelError as exc:
            if created:
                account.delete()
            raise ValidationError({"api_key": str(exc)})
        account.status, account.last_error = ConnectionStatus.CONNECTED, ""
        if info.get("shop_name") and created:
            account.name = f"Best Buy · {info['shop_name']}"[:200]
        account.save(update_fields=["credentials_encrypted", "status", "last_error", "name"])
        audit.log(request.user, ws, "channel.connected", account)
        return Response({"account": account.pk, "connected": True})

    def _amazon_connect(self, request):
        """Two steps share this address. Without amazon_callback_uri: send the seller to Seller Central to approve.
        With it: Amazon has sent the seller to our login page, so tie that seller to this workspace and send them back."""
        d, ws = request.data, request.workspace
        site = (d.get("marketplace") or "US").upper()
        if site not in AMAZON_SITES:
            raise ValidationError({"marketplace": "Choose a supported Amazon site."})
        if not (settings.AMAZON_APP_ID and settings.AMAZON_CLIENT_ID and settings.AMAZON_CLIENT_SECRET):
            if settings.DEMO_CHANNEL_LOGIN and not d.get("amazon_callback_uri"):
                return Response({"authorize_url": f"{AMAZON_SITES[site][4]}/"})
            raise ValidationError("Amazon is not set up on this server yet.")
        callback = d.get("amazon_callback_uri")
        if not callback:
            return Response({"authorize_url": amazon_consent_url(site, secrets.token_urlsafe(16))})
        seller, amazon_state = str(d.get("selling_partner_id") or ""), str(d.get("amazon_state") or "")
        if not valid_callback_uri(callback) or not re.fullmatch(r"[A-Z0-9]{8,20}", seller) or not amazon_state:
            raise ValidationError("Amazon's request could not be verified. Please start again.")
        account, _ = ChannelAccount.objects.get_or_create(
            workspace=ws, channel="amazon", external_key=f"{site}:{seller}", defaults={"name": f"Amazon {site}", "settings": {"marketplace": site}})
        state = make_state(account)
        sep = "&" if "?" in callback else "?"
        url = callback + sep + urlencode({"redirect_uri": f"{settings.BACKEND_URL}/api/v1/channels/amazon/callback/",
                                          "amazon_state": amazon_state, "state": state})
        audit.log(request.user, ws, "channel.connect_started", account)
        return Response({"account": account.pk, "redirect_url": url})


class WooCommerceCallback(APIView):
    """The store posts the new API keys here after the seller approves. Public, but needs our signed state."""
    permission_classes = [AllowAny]
    authentication_classes = []

    def post(self, request):
        data = request.data
        account = read_state(str(data.get("user_id", "")))
        if not account or account.channel != "woocommerce" or data.get("key_permissions") != "read_write":
            return Response(status=400)
        connector = get_connector("woocommerce")(account)
        connector.finish_connect(account.settings["store_url"], data["consumer_key"], data["consumer_secret"], secrets.token_urlsafe(32))
        account.status = ConnectionStatus.CONNECTED
        account.last_error = ""
        account.save(update_fields=["credentials_encrypted", "status", "last_error", "settings"])
        try:
            connector.register_webhooks(f"{settings.BACKEND_URL}/api/v1/webhooks/woocommerce/{account.pk}/")
        except ChannelError as exc:  # scheduled checks still work
            account.last_error = f"Fast updates are off: {exc}"
            account.save(update_fields=["last_error"])
        return Response(status=200)


class ShopifyCallback(APIView):
    """Shopify sends the seller's browser here after they install the app."""
    permission_classes = [AllowAny]
    authentication_classes = []

    def get(self, request):
        from connectors.shopify.connector import Connector
        import hashlib
        import hmac

        params = request.query_params.dict()
        message = "&".join(f"{k}={v}" for k, v in sorted(params.items()) if k != "hmac")
        good = hmac.new(settings.SHOPIFY_API_SECRET.encode(), message.encode(), hashlib.sha256).hexdigest()
        fail = lambda why: HttpResponseRedirect(FRONT("/channels?" + urlencode({"error": why})))  # noqa: E731
        if not settings.SHOPIFY_API_SECRET or not hmac.compare_digest(good, params.get("hmac", "")):
            return fail("Shopify's request could not be verified.")
        account = read_state(params.get("state", ""))
        if not account or account.channel != "shopify" or account.external_key != params.get("shop"):
            return fail("This connection link expired. Please start again.")
        connector = Connector(account)
        try:
            connector.finish_connect(account.external_key, params.get("code", ""))
            account.status = ConnectionStatus.CONNECTED
            account.last_error = ""
            account.save(update_fields=["credentials_encrypted", "status", "last_error", "settings"])
            locations = connector.list_locations()
            account.settings.setdefault("locations", [loc["id"] for loc in locations])
            account.settings.setdefault("write_location", locations[0]["id"] if locations else "")
            account.save(update_fields=["settings"])
        except ChannelError as exc:
            account.last_error = str(exc)[:500]
            account.save(update_fields=["last_error", "settings"])
            return fail(str(exc))
        try:
            connector.register_webhooks(f"{settings.BACKEND_URL}/api/v1/webhooks/shopify/{account.pk}/")
        except ChannelError as exc:
            # Order webhooks need Shopify's "protected customer data" approval, and need a public https address.
            # Without them new orders are still picked up by the regular order check, so the connection stays fine.
            logger.warning("Shopify webhooks not registered for account %s: %s", account.pk, exc)
        return HttpResponseRedirect(FRONT("/channels?connected=shopify"))


class EbayCallback(APIView):
    """eBay sends the seller's browser here (the RuName's accepted URL) after they approve."""
    permission_classes = [AllowAny]
    authentication_classes = []

    def get(self, request):
        fail = lambda why: HttpResponseRedirect(FRONT("/channels?" + urlencode({"error": why})))  # noqa: E731
        account = read_state(request.query_params.get("state", ""))
        code = request.query_params.get("code", "")
        if not account or account.channel != "ebay" or not code:
            return fail("This connection link expired or was cancelled. Please start again.")
        try:
            who = get_connector("ebay")(account).finish_connect(code)
        except ChannelError as exc:
            if "pending-" in account.external_key:
                account.delete()  # a connection that never completed leaves nothing behind
            return fail(str(exc))
        marketplace = account.settings.get("marketplace", "EBAY_US")
        key = f"{marketplace}:{who['user_id'] or who['username'] or account.pk}"
        existing = ChannelAccount.objects.filter(workspace=account.workspace, channel="ebay", external_key=key).exclude(pk=account.pk).first()
        if existing:  # reconnecting an account we already know: keep its listings and settings
            existing.credentials_encrypted = account.credentials_encrypted
            existing.status, existing.last_error = ConnectionStatus.CONNECTED, ""
            existing.save(update_fields=["credentials_encrypted", "status", "last_error"])
            account.delete()
            return HttpResponseRedirect(FRONT("/channels?connected=ebay"))
        account.external_key = key
        account.name = who["username"] or account.name
        account.settings.update({"ebay_user_id": who["user_id"], "ebay_username": who["username"]})
        account.status, account.last_error = ConnectionStatus.CONNECTED, ""
        account.save(update_fields=["external_key", "name", "settings", "status", "last_error"])
        return HttpResponseRedirect(FRONT("/channels?connected=ebay"))


class AmazonCallback(APIView):
    """Amazon sends the seller's browser here with a one-time code once they approve in Seller Central."""
    permission_classes = [AllowAny]
    authentication_classes = []

    def get(self, request):
        fail = lambda why: HttpResponseRedirect(FRONT("/channels?" + urlencode({"error": why})))  # noqa: E731
        p = request.query_params
        account = read_state(p.get("state", ""))
        seller, code = p.get("selling_partner_id", ""), p.get("spapi_oauth_code", "")
        if not account or account.channel != "amazon" or not code or not account.external_key.endswith(f":{seller}"):
            return fail("This connection link expired or was cancelled. Please start again.")
        try:
            get_connector("amazon")(account).finish_connect(code, seller)
        except ChannelError as exc:
            return fail(str(exc))
        account.status, account.last_error = ConnectionStatus.CONNECTED, ""
        account.save(update_fields=["credentials_encrypted", "status", "last_error", "settings"])
        return HttpResponseRedirect(FRONT("/channels?connected=amazon"))
