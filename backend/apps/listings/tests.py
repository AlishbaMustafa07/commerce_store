from decimal import Decimal as D

import pytest

from apps.catalog.models import ImportJob, Product, Variant
from apps.listings.models import Listing, ListingStatus, ListingVariant
from apps.pricing.models import PriceRule
from apps.workspaces.models import Role


@pytest.fixture
def sent(monkeypatch):
    """Records what would be sent to the channels instead of calling them."""
    calls = []
    monkeypatch.setattr("apps.listings.actions.enqueue", lambda account, kind, key, payload=None: calls.append((account.channel, kind, payload)))
    return calls


@pytest.fixture
def shop(auth_client, make_account):
    c, ws = auth_client()
    return c, ws, make_account(ws, "ebay"), make_account(ws, "amazon", marketplace="US")


def amazon_listing(ws, account, title="Mug", status=ListingStatus.DRAFT, price="10.00", product_type="MUG", sku=None):
    product = Product.objects.create(workspace=ws, title=title, brand="Acme", images=["https://img.example.com/1.jpg"])
    v = Variant.objects.create(workspace=ws, product=product, sku=sku or f"S{product.pk}")
    listing = Listing.objects.create(workspace=ws, product=product, channel_account=account, status=status,
                                     content={"title": title, "product_type": product_type, "brand": "Acme"})
    ListingVariant.objects.create(listing=listing, variant=v, channel_sku=v.sku, external_id=v.sku if status == ListingStatus.LIVE else "", price=price)
    return listing


def job_of(response):
    return ImportJob.objects.get(pk=response.data["job_id"])


@pytest.mark.django_db
def test_bulk_publish_reports_every_listing(shop, sent):
    c, ws, ebay, amazon = shop
    good = amazon_listing(ws, amazon, "Good")
    bad = amazon_listing(ws, amazon, "No price", price=None)
    live = amazon_listing(ws, amazon, "Already live", status=ListingStatus.LIVE)
    r = c.post("/api/v1/listings/bulk/", {"action": "publish", "ids": [good.pk, bad.pk, live.pk, 999999]}, format="json")
    assert r.status_code == 202
    job = job_of(r)
    assert (job.status, job.total, job.succeeded, job.failed) == ("done", 4, 1, 3)
    by = {x["item"].split()[0]: x for x in job.results}
    assert by[f"#{good.pk}"]["status"] == "ok"
    assert "price" in by[f"#{bad.pk}"]["message"].lower()
    assert "already live" in by[f"#{live.pk}"]["message"]
    assert by["#999999"]["message"] == "Listing not found."
    assert [k for _, k, _ in sent] == ["publish"]
    good.refresh_from_db()
    assert good.status == ListingStatus.PUBLISHING


@pytest.mark.django_db
def test_bulk_job_of_1000_items_gives_a_result_for_each(shop, sent):
    c, ws, ebay, amazon = shop
    products = Product.objects.bulk_create([Product(workspace=ws, title=f"P{i}") for i in range(1000)])
    Listing.objects.bulk_create([Listing(workspace=ws, product=p, channel_account=amazon) for p in products])
    ids = list(Listing.objects.filter(workspace=ws).values_list("pk", flat=True))
    job = job_of(c.post("/api/v1/listings/bulk/", {"action": "end", "ids": ids}, format="json"))
    assert (job.status, job.total, job.processed, job.failed) == ("done", 1000, 1000, 1000)
    assert len(job.results) == 1000 and all(x["status"] == "error" and "live" in x["message"] for x in job.results)
    assert c.get(f"/api/v1/jobs/{job.pk}/").status_code == 200


@pytest.mark.django_db
def test_bulk_input_checks_and_roles(shop, sent, auth_client):
    c, ws, ebay, amazon = shop
    viewer, _ = auth_client("v@example.com", Role.VIEWER, ws)
    assert c.post("/api/v1/listings/bulk/", {"action": "explode", "ids": [1]}, format="json").status_code == 400
    assert c.post("/api/v1/listings/bulk/", {"action": "end", "ids": []}, format="json").status_code == 400
    assert c.post("/api/v1/listings/bulk/", {"action": "end", "ids": list(range(1001))}, format="json").status_code == 400
    assert c.post("/api/v1/listings/bulk/", {"action": "end", "ids": ["1"]}, format="json").status_code == 400
    assert viewer.post("/api/v1/listings/bulk/", {"action": "end", "ids": [1]}, format="json").status_code == 403


@pytest.mark.django_db
def test_bulk_cannot_touch_another_workspace(shop, sent, auth_client, make_account):
    c, ws, ebay, amazon = shop
    other, ows = auth_client("x@example.com")
    theirs = amazon_listing(ows, make_account(ows, "amazon", marketplace="US"), status=ListingStatus.LIVE)
    job = job_of(other.post("/api/v1/listings/bulk/", {"action": "end", "ids": [theirs.pk]}, format="json"))
    assert job.succeeded == 1
    job = job_of(c.post("/api/v1/listings/bulk/", {"action": "end", "ids": [theirs.pk]}, format="json"))
    assert job.results[0]["message"] == "Listing not found." and sent == [("amazon", "end_listing", {"listing_id": theirs.pk})]


@pytest.mark.django_db
def test_bulk_update_resends_price_and_stock(shop, sent):
    c, ws, ebay, amazon = shop
    live = amazon_listing(ws, amazon, status=ListingStatus.LIVE)
    job = job_of(c.post("/api/v1/listings/bulk/", {"action": "update", "ids": [live.pk]}, format="json"))
    assert job.succeeded == 1 and "1 variant" in job.results[0]["message"]
    assert [k for _, k, _ in sent] == ["update_price", "update_stock"]


@pytest.mark.django_db
def test_single_publish_button_still_works(shop, sent):
    c, ws, ebay, amazon = shop
    listing = amazon_listing(ws, amazon)
    assert c.post(f"/api/v1/listings/{listing.pk}/publish/").status_code == 202
    assert c.post(f"/api/v1/listings/{listing.pk}/publish/").status_code == 400  # already being published
    assert c.post(f"/api/v1/listings/{listing.pk}/end/").status_code == 400


# ---------- transfer between channels ----------
def ebay_listing(ws, account):
    product = Product.objects.create(workspace=ws, title="Handmade ceramic coffee mug with a very long descriptive title that goes on", brand="Acme",
                                     bullets=["Dishwasher safe"], images=["https://img.example.com/1.jpg"])
    v1 = Variant.objects.create(workspace=ws, product=product, sku="MUG-B", options={"Colour": "Blue", "Size": "L"}, price=D("20.00"))
    v2 = Variant.objects.create(workspace=ws, product=product, sku="MUG-R", options={"Colour": "Red", "Size": "L", "Material": "Clay"}, price=D("20.00"))
    listing = Listing.objects.create(workspace=ws, product=product, channel_account=account, status=ListingStatus.LIVE,
                                     content={"title": "Handmade ceramic coffee mug", "description": "Nice", "category_id": "123"})
    ListingVariant.objects.create(listing=listing, variant=v1, channel_sku="MUG-B", price="18.00")
    ListingVariant.objects.create(listing=listing, variant=v2, channel_sku="MUG-R", price="18.00")
    return listing


@pytest.mark.django_db
def test_transfer_preview_maps_content_and_creates_nothing(shop):
    c, ws, ebay, amazon = shop
    src = ebay_listing(ws, ebay)
    PriceRule.objects.create(workspace=ws, channel_account=amazon, adjustment="percent", adjustment_value=D("10"), rounding="99")
    r = c.post("/api/v1/listings/transfer/", {"listings": [src.pk], "target_account": amazon.pk, "preview": True}, format="json")
    assert r.status_code == 200, r.data
    item = r.data["items"][0]
    assert item["content"]["option_attributes"] == {"Colour": "color", "Size": "size", "Material": "material"}  # LI-4
    assert item["content"]["bullets"] == ["Dishwasher safe"] and item["content"]["brand"] == "Acme"
    assert {v["price"] for v in item["variants"]} == {"21.99"}  # target channel's rule applied to the master price
    assert any("product type" in f for f in item["flags"]) and any("product type" in p for p in item["problems"])
    assert item["status"] == "needs_work" and r.data["summary"]["needs_work"] == 1
    assert Listing.objects.filter(channel_account=amazon).count() == 0 and ListingVariant.objects.count() == 2


@pytest.mark.django_db
def test_transfer_to_ebay_maps_colour_and_folds_bullets_into_description(shop):
    c, ws, ebay, amazon = shop
    src = amazon_listing(ws, amazon, "Mug " + "x" * 120)
    src.product.variants.update(options={"Colour": "Blue"})
    r = c.post("/api/v1/listings/transfer/", {"listings": [src.pk], "target_account": ebay.pk, "preview": True}, format="json")
    item = r.data["items"][0]
    assert item["content"]["option_aspects"] == {"Colour": "Color"} and len(item["title"]) <= 80
    assert any("shortened" in f for f in item["flags"]) and any("category" in p.lower() for p in item["problems"])


@pytest.mark.django_db
def test_transfer_job_creates_drafts_and_skips_duplicates(shop, sent):
    c, ws, ebay, amazon = shop
    a = ebay_listing(ws, ebay)
    r = c.post("/api/v1/listings/transfer/", {"listings": [a.pk], "target_account": amazon.pk}, format="json")
    job = job_of(r)
    assert (job.status, job.succeeded) == ("done", 1) and "draft" in job.results[0]["message"]
    copy = Listing.objects.get(channel_account=amazon, product=a.product)
    assert copy.status == ListingStatus.DRAFT and copy.variants.count() == 2
    again = job_of(c.post("/api/v1/listings/transfer/", {"listings": [a.pk], "target_account": amazon.pk}, format="json"))
    assert again.failed == 1 and "already has a listing" in again.results[0]["message"]
    assert Listing.objects.filter(channel_account=amazon).count() == 1


@pytest.mark.django_db
def test_transfer_with_publish_reports_what_is_missing(shop, sent):
    c, ws, ebay, amazon = shop
    a = ebay_listing(ws, ebay)
    job = job_of(c.post("/api/v1/listings/transfer/", {"listings": [a.pk], "target_account": amazon.pk, "publish": True}, format="json"))
    assert job.failed == 1 and "not published" in job.results[0]["message"] and "product type" in job.results[0]["message"].lower()
    assert Listing.objects.filter(channel_account=amazon, status=ListingStatus.DRAFT).count() == 1 and sent == []


@pytest.mark.django_db
def test_transfer_input_checks(shop, make_account):
    c, ws, ebay, amazon = shop
    a = ebay_listing(ws, ebay)
    shopify = make_account(ws, "shopify")
    assert c.post("/api/v1/listings/transfer/", {"listings": [a.pk], "target_account": ebay.pk}, format="json").status_code == 400  # same channel
    assert c.post("/api/v1/listings/transfer/", {"listings": [a.pk], "target_account": shopify.pk}, format="json").status_code == 400
    assert c.post("/api/v1/listings/transfer/", {"listings": [a.pk, 99999], "target_account": amazon.pk}, format="json").status_code == 400
    assert c.post("/api/v1/listings/transfer/", {"target_account": amazon.pk}, format="json").status_code == 400
    assert c.post("/api/v1/listings/transfer/", {"listings": list(range(201)), "target_account": amazon.pk, "preview": True}, format="json").status_code == 400
