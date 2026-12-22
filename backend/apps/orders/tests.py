import pytest

from apps.notifications.models import Notification
from apps.orders.models import Order, OrderStatus
from apps.orders.services import ingest_order
from apps.stock.models import StockLevel


def order(ext="o1", status="new", lines=None, **kw):
    return {"external_id": ext, "number": ext.upper(), "status": status, "ordered_at": None, "currency": "USD", "total": "30.00",
            "lines": lines if lines is not None else [{"external_id": "l1", "sku": "MUG", "quantity": 3, "price": "10.00", "tax": "0"}], **kw}


def stock(variant):
    return StockLevel.objects.get(variant=variant).on_hand


@pytest.fixture
def shops(auth_client, make_account, link, fake):
    """Two connected channels selling the same product (10 in stock)."""
    c, ws = auth_client()
    a = make_account(ws, "woocommerce")
    b = make_account(ws, "shopify", buffer=1, write_location="loc")
    lva = link(ws, a, "MUG", on_hand=10, product_ext="10")
    lvb = link(ws, b, "MUG", variant=lva.variant, product_ext="gid://p", variant_ext="gid://v")
    return a, b, lva, lvb


@pytest.mark.django_db
def test_sale_reduces_stock_and_updates_only_the_other_channel(shops, fake):
    a, b, lva, lvb = shops
    o, created = ingest_order(a, order())
    assert created and o.status == OrderStatus.NEW and stock(lva.variant) == 7
    assert o.lines.get().stock_applied
    assert fake.calls == [(b.pk, "update_stock", {"listing_variant_id": lvb.pk, "quantity": 6, "idempotency_key": fake.calls[0][2]["idempotency_key"]})]  # 7 minus buffer 1
    assert lva.variant.movements.get().reason == "sale"


@pytest.mark.django_db
def test_the_same_order_twice_is_saved_and_counted_once(shops, fake):
    a, b, lva, _ = shops
    ingest_order(a, order())
    o, created = ingest_order(a, order())
    assert not created and Order.objects.count() == 1 and stock(lva.variant) == 7
    assert len(fake.calls) == 1


@pytest.mark.django_db
def test_cancellation_gives_stock_back_once(shops, fake):
    a, b, lva, lvb = shops
    ingest_order(a, order())
    o, _ = ingest_order(a, order(status="cancelled"))
    assert o.status == OrderStatus.CANCELLED and stock(lva.variant) == 10
    ingest_order(a, order(status="cancelled"))
    assert stock(lva.variant) == 10  # not restored twice
    assert [c[2]["quantity"] for c in fake.calls] == [6, 9]


@pytest.mark.django_db
def test_order_that_arrives_already_cancelled_never_touches_stock(shops, fake):
    a, _, lva, _ = shops
    o, _ = ingest_order(a, order(status="cancelled"))
    assert o.status == OrderStatus.CANCELLED and stock(lva.variant) == 10 and not fake.calls


@pytest.mark.django_db
def test_refund_does_not_restock_automatically(shops):
    a, _, lva, _ = shops
    ingest_order(a, order())
    o, _ = ingest_order(a, order(status="refunded"))
    assert o.status == OrderStatus.REFUNDED and stock(lva.variant) == 7


@pytest.mark.django_db
def test_shipped_update_moves_order_forward(shops):
    a, _, _, _ = shops
    ingest_order(a, order())
    o, _ = ingest_order(a, order(status="shipped"))
    assert o.status == OrderStatus.SHIPPED
    o, _ = ingest_order(a, order(status="new"))
    assert o.status == OrderStatus.SHIPPED  # never goes backwards


@pytest.mark.django_db
def test_last_unit_sold_on_two_channels_marks_the_second_oversold(auth_client, make_account, link, fake):
    c, ws = auth_client()
    a, b = make_account(ws, "woocommerce"), make_account(ws, "shopify")
    lva = link(ws, a, "LAST", on_hand=1, product_ext="1")
    link(ws, b, "LAST", variant=lva.variant, product_ext="2", variant_ext="v")
    line = [{"external_id": "l", "sku": "LAST", "quantity": 1, "price": "5", "tax": "0"}]
    first, _ = ingest_order(a, order("w1", lines=line))
    second, _ = ingest_order(b, order("s1", lines=line))
    assert first.status == OrderStatus.NEW and second.status == OrderStatus.OVERSOLD
    assert stock(lva.variant) == 0  # not pushed below zero
    n = Notification.objects.get()
    assert n.kind == "oversold" and "S1" in n.message


@pytest.mark.django_db
def test_untracked_and_unknown_items_are_saved_without_stock_changes(auth_client, make_account, link):
    c, ws = auth_client()
    a = make_account(ws, "woocommerce")
    link(ws, a, "NOCOUNT", on_hand=None)  # variant with no stock count
    o, _ = ingest_order(a, order(lines=[
        {"external_id": "1", "sku": "NOCOUNT", "quantity": 2, "price": "1", "tax": "0"},
        {"external_id": "2", "sku": "NOT-IN-CATALOG", "quantity": 1, "price": "1", "tax": "0"},
        {"external_id": "3", "sku": "", "quantity": 1, "price": "1", "tax": "0"}]))
    assert o.status == OrderStatus.NEW and o.lines.count() == 3
    assert not StockLevel.objects.exists() and o.lines.filter(variant__isnull=True).count() == 2


@pytest.mark.django_db
def test_orders_api_list_filter_and_tracking(auth_client, make_account, link, fake):
    c, ws = auth_client()
    a = make_account(ws, "woocommerce")
    link(ws, a, "MUG", on_hand=10)
    ingest_order(a, order("o1"))
    ingest_order(a, order("o2", status="shipped"))
    data = c.get("/api/v1/orders/").data
    assert data["count"] == 2 and data["results"][0]["channel"] == "woocommerce"
    assert [o["number"] for o in c.get("/api/v1/orders/?status=new").data["results"]] == ["O1"]
    oid = Order.objects.get(channel_order_id="o1").pk
    r = c.post(f"/api/v1/orders/{oid}/tracking/", {"carrier": "UPS", "tracking": "1Z"}, format="json")
    assert r.status_code == 201
    assert (a.pk, "send_tracking", {"external_order_id": "o1", "carrier": "UPS", "tracking": "1Z"}) in fake.calls
    o = Order.objects.get(pk=oid)
    assert o.status == OrderStatus.SHIPPED and o.shipments.get().sent_at is not None


@pytest.mark.django_db
def test_tracking_rules(auth_client, make_account, link, fake):
    c, ws = auth_client()
    a = make_account(ws, "woocommerce")
    link(ws, a, "MUG")
    o, _ = ingest_order(a, order("o1", status="cancelled"))
    assert c.post(f"/api/v1/orders/{o.pk}/tracking/", {"carrier": "UPS", "tracking": "1"}, format="json").status_code == 400
    viewer, _ = auth_client("v@example.com", role="viewer", workspace=ws)
    assert viewer.post(f"/api/v1/orders/{o.pk}/tracking/", {"carrier": "UPS", "tracking": "1"}, format="json").status_code == 403
    other, _ = auth_client("other@example.com")
    assert other.get("/api/v1/orders/").data["count"] == 0
