"""Load check. Run on purpose:  python -m pytest loadtests/load_check.py -s -q
Seeds a big workspace in a throwaway test database, then times the screens a seller waits for. The numbers show
the application's own cost on this machine. Real capacity needs PostgreSQL, Redis and the real server (see LAUNCH.md)."""
import time
from datetime import timedelta
from decimal import Decimal as D

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from apps.catalog.models import Product, Variant
from apps.listings.models import Listing, ListingStatus
from apps.orders.models import Order, OrderLine
from apps.orders.services import ingest_order
from apps.stock.models import StockLevel

SKUS = 50_000
ORDERS = 5_000


def timed(label, fn, limit):
    start = time.perf_counter()
    result = fn()
    took = time.perf_counter() - start
    print(f"{label:<52}{took * 1000:9.0f} ms   (limit {limit * 1000:.0f} ms)")
    assert took <= limit, f"{label} took {took:.2f}s, limit {limit}s"
    return result


@pytest.fixture
def big(auth_client, make_account, settings):
    from apps.billing.models import Plan
    Plan.objects.filter(code="trial").update(max_skus=10**6)
    c, ws = auth_client()
    account = make_account(ws, "amazon", marketplace="US")
    products = Product.objects.bulk_create([Product(workspace=ws, title=f"Product {i}", brand=f"Brand {i % 50}") for i in range(SKUS)], batch_size=5000)
    variants = Variant.objects.bulk_create([Variant(workspace=ws, product=p, sku=f"SKU-{i:06d}", cost=D("4.00"), price=D("10.00")) for i, p in enumerate(products)], batch_size=5000)
    StockLevel.objects.bulk_create([StockLevel(workspace=ws, variant=v, on_hand=1000) for v in variants], batch_size=5000)
    return c, ws, account, variants


@pytest.mark.django_db
def test_screens_stay_fast_with_50000_skus(big):
    c, ws, account, variants = big
    print()
    r = timed("product list (page 1 of 50,000 SKUs)", lambda: c.get("/api/v1/products/"), 1.0)
    assert r.data["count"] == SKUS
    timed("product list, last page", lambda: c.get("/api/v1/products/?page=1000"), 1.5)
    timed("product search by SKU", lambda: c.get("/api/v1/products/?q=SKU-049999"), 1.5)
    timed("stock list (page 1)", lambda: c.get("/api/v1/stock/"), 1.0)
    with CaptureQueriesContext(connection) as q:
        c.get("/api/v1/products/")
    print(f"{'queries for one product page':<52}{len(q):9d}")
    assert len(q) < 15  # no query per row
    r = timed("CSV export, first 1 MB", lambda: next(iter(c.get("/api/v1/products/export/").streaming_content)), 2.0)


@pytest.mark.django_db
def test_order_intake_and_reports_at_volume(big):
    c, ws, account, variants = big
    print()
    start = time.perf_counter()
    for i in range(1000):
        ingest_order(account, {"external_id": f"L{i}", "number": f"L{i}", "status": "new", "ordered_at": timezone.now() - timedelta(hours=i % 500),
                               "currency": "USD", "total": "20.00", "lines": [{"sku": variants[i].sku, "quantity": 2, "price": "10.00", "tax": "0"}]})
    took = time.perf_counter() - start
    print(f"{'ingest 1,000 orders (stock reduced for each)':<52}{took * 1000:9.0f} ms   ({1000 / took:.0f} orders/s)")
    assert Order.objects.count() == 1000 and StockLevel.objects.get(variant=variants[0]).on_hand == 998
    assert timed("re-delivering the same 200 orders (no duplicates)", lambda: [ingest_order(account, {
        "external_id": f"L{i}", "number": f"L{i}", "status": "new", "ordered_at": timezone.now(), "currency": "USD", "total": "20.00",
        "lines": [{"sku": variants[i].sku, "quantity": 2, "price": "10.00"}]}) for i in range(200)], 20) and Order.objects.count() == 1000
    Order.objects.bulk_create([Order(workspace=ws, channel_account=account, channel_order_id=f"B{i}", ordered_at=timezone.now() - timedelta(days=i % 300),
                                     status="shipped", total=D("10")) for i in range(ORDERS)], batch_size=2000)
    orders = list(Order.objects.filter(channel_order_id__startswith="B"))
    OrderLine.objects.bulk_create([OrderLine(order=o, variant=variants[i % 500], sku=variants[i % 500].sku, quantity=1, price=D("10")) for i, o in enumerate(orders)], batch_size=2000)
    timed(f"profit report by channel, {ORDERS + 1000:,} orders", lambda: c.get("/api/v1/reports/profit/?start=2026-01-01&end=2026-12-31"), 15)
    timed("profit report by SKU, same orders", lambda: c.get("/api/v1/reports/profit/?group_by=sku&start=2026-01-01&end=2026-12-31"), 20)
    timed("order list (page 1)", lambda: c.get("/api/v1/orders/"), 1.5)


@pytest.mark.django_db
def test_bulk_job_of_1000_listings_and_a_price_rule_over_1000_variants(big):
    c, ws, account, variants = big
    print()
    from apps.catalog.models import ImportJob
    from apps.listings.models import ListingVariant
    products = [v.product_id for v in variants[:1000]]
    Listing.objects.bulk_create([Listing(workspace=ws, product_id=p, channel_account=account, status=ListingStatus.DRAFT) for p in products])
    listings = list(Listing.objects.filter(workspace=ws))
    ListingVariant.objects.bulk_create([ListingVariant(listing=l, variant=variants[i], channel_sku=variants[i].sku, price=D("9.00")) for i, l in enumerate(listings)])
    ids = [l.pk for l in listings]
    r = timed("bulk end on 1,000 listings (job complete)", lambda: c.post("/api/v1/listings/bulk/", {"action": "end", "ids": ids}, format="json"), 30)
    job = ImportJob.objects.get(pk=r.data["job_id"])
    assert job.status == "done" and len(job.results) == 1000
    from apps.pricing.models import PriceRule
    rule = PriceRule.objects.create(workspace=ws, channel_account=account, adjustment="percent", adjustment_value=D("10"), rounding="99")
    r = timed("price rule over 1,000 variants (job complete)", lambda: c.post(f"/api/v1/price-rules/{rule.pk}/apply/"), 60)
    job = ImportJob.objects.get(pk=r.data["job_id"])
    assert (job.succeeded, job.failed) == (1000, 0)
