import pytest

from apps.catalog.models import Product, Variant
from apps.stock.models import StockLevel
from apps.stock.services import InsufficientStock, adjust_stock, channel_quantity


def test_channel_quantity_never_negative():
    assert channel_quantity(3, buffer=5) == 0


def test_channel_quantity_buffer_and_max():
    assert channel_quantity(20, buffer=2, max_shown=10) == 10
    assert channel_quantity(20, buffer=2) == 18


@pytest.fixture
def variant(auth_client):
    c, ws = auth_client()
    p = Product.objects.create(workspace=ws, title="P")
    return Variant.objects.create(workspace=ws, product=p, sku="S1")


@pytest.mark.django_db
def test_adjust_writes_history_and_blocks_negative(variant):
    adjust_stock(variant, 5, "restock", push=False)
    with pytest.raises(InsufficientStock):
        adjust_stock(variant, -6, "sale", allow_negative=False, push=False)
    assert StockLevel.objects.get(variant=variant).on_hand == 5
    assert variant.movements.count() == 1


@pytest.mark.django_db
def test_manual_adjust_api(auth_client):
    c, ws = auth_client()
    p = Product.objects.create(workspace=ws, title="P")
    v = Variant.objects.create(workspace=ws, product=p, sku="S1")
    r = c.post("/api/v1/stock/adjust/", {"variant": v.pk, "change": 10, "reason": "count"}, format="json")
    assert r.status_code == 200 and r.data["available"] == 10
    assert c.post("/api/v1/stock/adjust/", {"variant": v.pk, "change": -11}, format="json").status_code == 400
    assert c.get("/api/v1/stock/").data["results"][0]["sku"] == "S1"
    assert c.get("/api/v1/stock/movements/").data["results"][0]["source"] == "manual"
