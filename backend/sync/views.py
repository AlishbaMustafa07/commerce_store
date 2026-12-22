"""Webhook receivers. Every request is checked with the channel's signature before anything happens."""
import hashlib
import json

from django.conf import settings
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
