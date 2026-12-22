"""Webhook receivers. Every request is checked with the channel's signature before anything happens."""
import base64
import hashlib
import json

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from django.conf import settings
from django.core.cache import cache
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.audit import services as audit
from apps.channels.models import ChannelAccount, ConnectionStatus
from apps.channels.services import verify_hmac_b64

from .engine import enqueue

ORDER_TOPICS = {"order.created", "order.updated", "orders/create", "orders/updated", "orders/cancelled"}


class PublicWebhookView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = []  # senders share addresses; every request is checked by its signature instead


def _account(channel, account_id):
    return ChannelAccount.objects.filter(pk=account_id, channel=channel).exclude(status=ConnectionStatus.DISCONNECTED).first()


def _queue_order_check(account, delivery_id, body):
    key = f"webhook:{account.pk}:{delivery_id or hashlib.sha256(body).hexdigest()}"
    enqueue(account, "import_orders", key)  # same delivery twice makes one job


class WooCommerceWebhook(PublicWebhookView):
    def post(self, request, account_id):
        account = _account("woocommerce", account_id)
        secret = account.get_credentials().get("webhook_secret", "") if account else ""
        body = request.body
        if not account or not secret or not verify_hmac_b64(secret, body, request.headers.get("X-WC-Webhook-Signature", "")):
            return Response(status=401)
        if request.headers.get("X-WC-Webhook-Topic", "") in ORDER_TOPICS:
            _queue_order_check(account, request.headers.get("X-WC-Webhook-Delivery-ID"), body)
        return Response(status=200)


class ShopifyWebhook(PublicWebhookView):
    def post(self, request, account_id):
        body = request.body
        if not verify_hmac_b64(settings.SHOPIFY_API_SECRET, body, request.headers.get("X-Shopify-Hmac-Sha256", "")) or not settings.SHOPIFY_API_SECRET:
            return Response(status=401)
        account = _account("shopify", account_id)
        if not account or account.get_credentials().get("shop") != request.headers.get("X-Shopify-Shop-Domain"):
            return Response(status=200)  # unknown shop: nothing to do, nothing to reveal
        if request.headers.get("X-Shopify-Topic", "") in ORDER_TOPICS:
            _queue_order_check(account, request.headers.get("X-Shopify-Webhook-Id"), body)
        return Response(status=200)


class ShopifyCompliance(PublicWebhookView):
    """The three privacy webhooks every Shopify app must answer."""
    def post(self, request):
        body = request.body
        if not settings.SHOPIFY_API_SECRET or not verify_hmac_b64(settings.SHOPIFY_API_SECRET, body, request.headers.get("X-Shopify-Hmac-Sha256", "")):
            return Response(status=401)
        topic = request.headers.get("X-Shopify-Topic", "")
        try:
            payload = json.loads(body or b"{}")
        except ValueError:
            return Response(status=400)
        shop = payload.get("shop_domain") or request.headers.get("X-Shopify-Shop-Domain", "")
        account = ChannelAccount.objects.filter(channel="shopify", external_key=shop).first()
        workspace = account.workspace if account else None
        # We keep no buyer personal data beyond order records, so a customer request has nothing more to remove.
        audit.log(None, workspace, f"shopify.{topic.replace('/', '.')}", after={"shop": shop, "request": payload.get("orders_requested") or payload.get("orders_to_redact")})
        if topic == "shop/redact":
            ChannelAccount.objects.filter(channel="shopify", external_key=shop).delete()
        return Response(status=200)


def _ebay_endpoint():
    return f"{settings.BACKEND_URL}/api/v1/webhooks/ebay/account-deletion/"


def _ebay_public_key(kid):
    """eBay's public key for a signature. Cached for an hour so we do not hit eBay's call limits."""
    from connectors.ebay.connector import _json_of, app_token, host
    from connectors.http import call
    cache_key = f"ebay-pubkey:{settings.EBAY_ENV}:{kid}"
    data = cache.get(cache_key)
    if data is None:
        r = call("GET", f"{host()}/commerce/notification/v1/public_key/{kid}", headers={"Authorization": f"Bearer {app_token()}"})
        data = _json_of(r)
        cache.set(cache_key, data, 3600)
    return data


def ebay_signature_valid(request) -> bool:
    """X-EBAY-SIGNATURE is base64 JSON {alg, kid, signature, digest}. The signature covers the raw body.
    Without this check anyone could post a fake notice and make us delete a seller's data."""
    from connectors.http import ChannelError
    try:
        header = json.loads(base64.b64decode(request.headers.get("X-EBAY-SIGNATURE", "")))
        kid, sig = header["kid"], base64.b64decode(header["signature"])
        if not isinstance(kid, str) or not kid.replace("-", "").replace("_", "").isalnum():
            return False
        key = _ebay_public_key(kid)
        pem = key["key"]
        if "BEGIN" not in pem:
            pem = f"-----BEGIN PUBLIC KEY-----\n{pem}\n-----END PUBLIC KEY-----"
        digest = {"SHA1": hashes.SHA1, "SHA256": hashes.SHA256}.get(str(key.get("digest", "SHA1")).upper().replace("-", ""), hashes.SHA1)
        public = serialization.load_pem_public_key(pem.encode())
        from cryptography.hazmat.primitives.asymmetric import ec
        public.verify(sig, request.body, ec.ECDSA(digest()))
        return True
    except (ValueError, KeyError, TypeError, InvalidSignature, ChannelError):
        return False


class EbayAccountDeletion(PublicWebhookView):
    """eBay's marketplace account deletion notice. GET answers the one-time challenge; POST must be verified."""

    def get(self, request):
        code, token = request.query_params.get("challenge_code", ""), settings.EBAY_VERIFICATION_TOKEN
        if not code or not token:
            return Response(status=400)
        digest = hashlib.sha256((code + token + _ebay_endpoint()).encode()).hexdigest()
        return Response({"challengeResponse": digest})

    def post(self, request):
        if not ebay_signature_valid(request):
            return Response(status=412)  # eBay treats anything but success as a failed delivery and retries
        try:
            data = json.loads(request.body or b"{}")
            note = data["notification"]["data"]
        except (ValueError, KeyError, TypeError):
            return Response(status=400)
        user_id, username = str(note.get("userId") or ""), str(note.get("username") or "")
        accounts = ChannelAccount.objects.filter(channel="ebay")
        matches = [a for a in accounts if (user_id and a.settings.get("ebay_user_id") == user_id)
                   or (username and a.settings.get("ebay_username") == username)]
        for a in matches:  # remove the tokens and everything tied to this eBay user, then keep a record that we did
            audit.log(None, a.workspace, "ebay.account_deleted", after={"notification_id": data.get("notification", {}).get("notificationId"), "account": a.pk})
            a.delete()
        if not matches:  # we hold no buyer personal data, so there is nothing to remove; still keep a record
            audit.log(None, None, "ebay.account_deletion_no_data", after={"notification_id": data.get("notification", {}).get("notificationId")})
        return Response(status=200)
