import pytest
from cryptography.fernet import Fernet
from django.core.cache import cache
from rest_framework.test import APIClient


@pytest.fixture(autouse=True)
def _clear_cache():
    cache.clear()


@pytest.fixture(autouse=True)
def _test_settings(settings, monkeypatch):
    """Tests run inside a transaction that never commits, so on_commit callbacks run immediately."""
    settings.PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
    settings.CREDENTIALS_KEY = Fernet.generate_key().decode()
    settings.BACKEND_URL = "https://api.example.com"
    settings.FRONTEND_URL = "https://app.example.com"
    settings.SHOPIFY_API_KEY = "shopify-key"
    settings.SHOPIFY_API_SECRET = "shopify-secret"
    settings.SHOPIFY_API_VERSION = "2026-10"
    settings.EBAY_CLIENT_ID, settings.EBAY_CLIENT_SECRET, settings.EBAY_RUNAME = "ebay-id", "ebay-secret", "Test-RuName"
    settings.EBAY_ENV = "production"
    settings.AMAZON_APP_ID, settings.AMAZON_CLIENT_ID, settings.AMAZON_CLIENT_SECRET = "amzn1.sellerapps.app.test", "amz-id", "amz-secret"
    settings.AMAZON_ENV, settings.AMAZON_APP_BETA = "production", False
    settings.EBAY_VERIFICATION_TOKEN = "v" * 40
    monkeypatch.setattr("django.db.transaction.on_commit", lambda func, using=None, robust=False: func())
    # No real DNS lookups in tests (the check itself is tested directly in connectors/tests.py).
    monkeypatch.setattr("connectors.woocommerce.connector.assert_public_https_url", lambda url: None)
    monkeypatch.setattr("apps.channels.views.assert_public_https_url", lambda url: None)
    monkeypatch.setattr("connectors.bestbuy.connector.assert_public_https_url", lambda url: None)


@pytest.fixture
def api():
    return APIClient()


@pytest.fixture
def make_user(db):
    from apps.accounts.views import create_user_with_workspace

    def _make(email="a@example.com", password="Str0ng-pass-123"):
        return create_user_with_workspace(email, password, verified=True)
    return _make


@pytest.fixture
def auth_client(make_user):
    """Returns a function: (email, role, workspace) -> (client, workspace).
    With a workspace given, the user joins it with that role; otherwise they own their own."""
    from apps.workspaces.models import Membership

    def _client(email="a@example.com", role=None, workspace=None):
        user = make_user(email)
        own = Membership.objects.get(user=user).workspace
        if workspace is not None:
            Membership.objects.create(user=user, workspace=workspace, role=role)
            ws = workspace
        else:
            ws = own
            if role:
                Membership.objects.filter(user=user, workspace=ws).update(role=role)
        c = APIClient()
        c.force_authenticate(user)
        c.credentials(HTTP_X_WORKSPACE=str(ws.pk))
        return c, ws
    return _client


@pytest.fixture
def make_account(db):
    """make_account(ws, channel="woocommerce", **settings) -> a connected channel account with credentials."""
    from apps.channels.models import ChannelAccount, ConnectionStatus

    def _make(ws, channel="woocommerce", key=None, **cfg):
        creds = {
            "woocommerce": {"store_url": "https://shop.example.com", "consumer_key": "ck", "consumer_secret": "cs", "webhook_secret": "whsec"},
            "shopify": {"shop": "demo.myshopify.com", "access_token": "tok", "scope": ""},
            "bestbuy": {"base_url": "https://marketplace.example.com", "api_key": "bb-key", "shop_id": 2001},
            "amazon": {"refresh_token": "Atzr|rt", "access_token": "amz-at", "expires_at": 4102444800, "selling_partner_id": "A1SELLER"},
            "ebay": {"access_token": "at", "refresh_token": "rt", "expires_at": 4102444800, "refresh_expires_at": 4102444800},
        }[channel]
        a = ChannelAccount.objects.create(
            workspace=ws, channel=channel, name=f"{channel} store", status=ConnectionStatus.CONNECTED,
            external_key=key or f"{channel}-{ChannelAccount.objects.count()}", settings=cfg,
        )
        a.set_credentials(creds)
        a.save()
        return a
    return _make


@pytest.fixture
def link(db):
    """link(ws, account, sku, on_hand=10, product_ext="p1", variant_ext="") -> ListingVariant (stock tracked)."""
    from apps.catalog.models import Product, Variant
    from apps.listings.models import Listing, ListingStatus, ListingVariant
    from apps.stock.models import StockLevel

    def _link(ws, account, sku, on_hand=10, product_ext="p1", variant_ext="", variant=None):
        if variant is None:
            product = Product.objects.create(workspace=ws, title=f"Product {sku}")
            variant = Variant.objects.create(workspace=ws, product=product, sku=sku)
            if on_hand is not None:
                StockLevel.objects.create(workspace=ws, variant=variant, on_hand=on_hand)
        listing, _ = Listing.objects.get_or_create(
            channel_account=account, external_id=product_ext,
            defaults={"workspace": ws, "product": variant.product, "status": ListingStatus.LIVE})
        return ListingVariant.objects.create(listing=listing, variant=variant, channel_sku=sku, external_id=variant_ext,
                                             inventory_item_id=f"inv-{sku}")
    return _link


class FakeConnector:
    """Stands in for a real connector in the sync engine. Records what it was asked to do."""
    calls = []
    orders = []
    products = []
    fail_with = None

    def __init__(self, account):
        self.account = account

    def _do(self, name, **kw):
        if FakeConnector.fail_with:
            raise FakeConnector.fail_with
        FakeConnector.calls.append((self.account.pk, name, kw))

    def update_stock(self, **kw):
        self._do("update_stock", **kw)

    def update_price(self, **kw):
        self._do("update_price", **kw)

    def send_tracking(self, **kw):
        self._do("send_tracking", **kw)

    def import_orders(self, since=None):
        self._do("import_orders", since=since)
        return {"orders": list(FakeConnector.orders), "cursor": "2026-12-22T10:00:00+00:00"}

    def import_products(self):
        self._do("import_products")
        return list(FakeConnector.products)


@pytest.fixture
def fake(monkeypatch):
    FakeConnector.calls, FakeConnector.orders, FakeConnector.products, FakeConnector.fail_with = [], [], [], None
    monkeypatch.setattr("sync.tasks.get_connector", lambda channel: FakeConnector)
    return FakeConnector
