from datetime import timedelta
from decimal import Decimal as D

import pytest
from django.utils import timezone

from apps.catalog.models import Product, Variant
from apps.orders.models import Order, OrderLine, OrderStatus
from apps.pricing.models import PriceRule
from apps.stock.models import StockLevel


@pytest.fixture
def shop(auth_client, make_account):
    c, ws = auth_client()
    return c, ws, make_account(ws, "ebay"), make_account(ws, "amazon", marketplace="US")


def variant(ws, sku, cost="4.00", on_hand=None):
    p = Product.objects.create(workspace=ws, title=f"Item {sku}")
    v = Variant.objects.create(workspace=ws, product=p, sku=sku, cost=cost)
    if on_hand is not None:
        StockLevel.objects.create(workspace=ws, variant=v, on_hand=on_hand)
    return v


def order(ws, account, n, lines, status=OrderStatus.SHIPPED, currency="USD", days_ago=1, **kw):
    o = Order.objects.create(workspace=ws, channel_account=account, channel_order_id=f"O{n}", status=status, currency=currency,
                             ordered_at=timezone.now() - timedelta(days=days_ago), **kw)
    for sku, qty, price in lines:
        OrderLine.objects.create(order=o, variant=Variant.objects.filter(workspace=ws, sku=sku).first(), sku=sku, quantity=qty, price=price)
    return o


@pytest.mark.django_db
def test_profit_is_sale_minus_cost_fees_shipping_and_refunds(shop):
    c, ws, ebay, amazon = shop
    variant(ws, "A", cost="4.00")
    PriceRule.objects.create(workspace=ws, channel_account=ebay, fee_percent=D("10"), fixed_fee=D("0.30"))
    order(ws, ebay, 1, [("A", 2, "10.00")], shipping_cost=D("3.00"), refund_amount=D("5.00"))
    r = c.get("/api/v1/reports/profit/").data
    row = r["rows"][0]
    # revenue 20, cost 8, fees 20*10%+0.30=2.30 (estimated), shipping 3, refund 5 -> 1.70
    assert (row["key"], row["revenue"], row["cost"], row["fees"], row["shipping"], row["refunds"], row["profit"]) == \
        ("ebay", D("20.00"), D("8.00"), D("2.30"), D("3.00"), D("5.00"), D("1.70"))
    assert row["fees_estimated"] is True and r["totals"]["profit"] == D("1.70") and r["currency"] == "USD"


@pytest.mark.django_db
def test_entered_fees_replace_the_estimate_and_are_no_longer_marked_estimated(shop):
    c, ws, ebay, amazon = shop
    variant(ws, "A")
    PriceRule.objects.create(workspace=ws, channel_account=ebay, fee_percent=D("10"))
    o = order(ws, ebay, 1, [("A", 1, "10.00")])
    assert c.get("/api/v1/reports/profit/").data["rows"][0]["fees_estimated"] is True
    assert c.post(f"/api/v1/orders/{o.pk}/costs/", {"fees_total": "1.75", "shipping_cost": "2"}, format="json").status_code == 200
    row = c.get("/api/v1/reports/profit/").data["rows"][0]
    assert (row["fees"], row["fees_estimated"], row["profit"]) == (D("1.75"), False, D("2.25"))
    assert c.post(f"/api/v1/orders/{o.pk}/costs/", {"fees_total": "-1"}, format="json").status_code == 400


@pytest.mark.django_db
def test_refunded_orders_lose_their_sale_and_cancelled_ones_are_left_out(shop):
    c, ws, ebay, amazon = shop
    variant(ws, "A", cost="4.00")
    order(ws, ebay, 1, [("A", 1, "10.00")], status=OrderStatus.REFUNDED)
    order(ws, ebay, 2, [("A", 5, "10.00")], status=OrderStatus.CANCELLED)
    row = c.get("/api/v1/reports/profit/").data["rows"][0]
    assert (row["orders"], row["revenue"], row["refunds"], row["profit"]) == (1, D("10.00"), D("10.00"), D("-4.00"))


@pytest.mark.django_db
def test_group_by_sku_and_date_and_channel_filter(shop):
    c, ws, ebay, amazon = shop
    variant(ws, "A")
    variant(ws, "B")
    order(ws, ebay, 1, [("A", 1, "10.00"), ("B", 1, "30.00")], days_ago=1)
    order(ws, amazon, 2, [("A", 2, "10.00")], days_ago=3)
    by_sku = {r["key"]: r for r in c.get("/api/v1/reports/sales/?group_by=sku").data["rows"]}
    assert (by_sku["A"]["units"], by_sku["A"]["revenue"], by_sku["B"]["revenue"]) == (3, D("30.00"), D("30.00"))
    assert "profit" not in by_sku["A"]
    assert len(c.get("/api/v1/reports/sales/?group_by=date").data["rows"]) == 2
    only = c.get("/api/v1/reports/sales/?channel=amazon").data["rows"]
    assert [r["key"] for r in only] == ["amazon"] and only[0]["units"] == 2


@pytest.mark.django_db
def test_other_currencies_use_the_seller_rate_and_missing_rates_are_reported(shop):
    c, ws, ebay, amazon = shop
    variant(ws, "A", cost="0")
    order(ws, ebay, 1, [("A", 1, "10.00")], currency="EUR")
    order(ws, ebay, 2, [("A", 1, "10.00")], currency="GBP")
    r = c.get("/api/v1/reports/sales/").data
    assert r["totals"]["revenue"] == 0 and any("EUR" in w and "GBP" in w for w in r["warnings"])
    assert c.post("/api/v1/fx-rates/", {"currency": "eur", "rate": "1.10"}, format="json").status_code == 201
    assert c.post("/api/v1/fx-rates/", {"currency": "EUR", "rate": "1.20"}, format="json").status_code == 201  # replaces
    assert c.post("/api/v1/fx-rates/", {"currency": "USD", "rate": "1"}, format="json").status_code == 400
    assert c.post("/api/v1/fx-rates/", {"currency": "EUR", "rate": "0"}, format="json").status_code == 400
    r = c.get("/api/v1/reports/sales/").data
    assert r["totals"]["revenue"] == D("12.00") and "GBP" in r["warnings"][0] and "EUR" not in r["warnings"][0]


@pytest.mark.django_db
def test_products_report_lists_losses_slow_movers_and_out_of_stock(shop):
    c, ws, ebay, amazon = shop
    variant(ws, "LOSS", cost="20.00", on_hand=5)
    variant(ws, "GOOD", cost="1.00", on_hand=5)
    variant(ws, "SLOW", cost="1.00", on_hand=9)
    variant(ws, "GONE", cost="1.00", on_hand=0)
    order(ws, ebay, 1, [("LOSS", 1, "10.00"), ("GOOD", 1, "10.00")])
    r = c.get("/api/v1/reports/products/").data
    assert [i["sku"] for i in r["loss_making"]] == ["LOSS"]
    assert [i["sku"] for i in r["slow_moving"]] == ["SLOW"] and [i["sku"] for i in r["out_of_stock"]] == ["GONE"]


@pytest.mark.django_db
def test_report_input_checks_and_isolation(shop, auth_client):
    c, ws, ebay, amazon = shop
    variant(ws, "A")
    order(ws, ebay, 1, [("A", 1, "10.00")])
    assert c.get("/api/v1/reports/profit/?start=nope").status_code == 400
    assert c.get("/api/v1/reports/profit/?start=2026-02-01&end=2026-01-01").status_code == 400
    assert c.get("/api/v1/reports/profit/?start=2020-01-01&end=2026-01-01").status_code == 400
    assert c.get("/api/v1/reports/profit/?group_by=evil").status_code == 400
    other, _ = auth_client("x@example.com")
    assert other.get("/api/v1/reports/sales/").data["rows"] == []
