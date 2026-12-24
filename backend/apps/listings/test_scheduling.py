from datetime import timedelta

import pytest
from django.utils import timezone

from apps.catalog.models import Product, Variant
from apps.listings.models import Listing, ListingStatus, ListingVariant
from apps.notifications.models import Notification
from apps.stock.models import StockLevel
from sync.models import SyncJob
from sync.tasks import publish_scheduled

pytestmark = pytest.mark.django_db


@pytest.fixture
def listing(auth_client, make_account):
    api, ws = auth_client("o@x.com")
    acct = make_account(ws, "amazon")
    p = Product.objects.create(workspace=ws, title="Mug", brand="B", images=["https://x/y.jpg"])
    v = Variant.objects.create(workspace=ws, product=p, sku="MUG-1", price=10)
    l = Listing.objects.create(workspace=ws, product=p, channel_account=acct, status=ListingStatus.DRAFT,
                               content={"title": "Mug", "product_type": "HOME", "brand": "B", "images": ["https://x/y.jpg"]})
    ListingVariant.objects.create(listing=l, variant=v, channel_sku="MUG-1", price=10)
    return api, ws, l, v


def test_cannot_schedule_in_the_past_or_for_a_live_listing(listing):
    api, ws, l, _ = listing
    past = (timezone.now() - timedelta(hours=1)).isoformat()
    assert api.patch(f"/api/v1/listings/{l.pk}/", {"publish_at": past}, format="json").status_code == 400
    soon = (timezone.now() + timedelta(hours=2)).isoformat()
    r = api.patch(f"/api/v1/listings/{l.pk}/", {"publish_at": soon}, format="json")
    assert r.status_code == 200 and r.json()["publish_at"]
    Listing.objects.filter(pk=l.pk).update(status=ListingStatus.LIVE)
    assert api.patch(f"/api/v1/listings/{l.pk}/", {"publish_at": soon}, format="json").status_code == 400


def test_due_listing_is_published_once(listing):
    _, _, l, _ = listing
    Listing.objects.filter(pk=l.pk).update(publish_at=timezone.now() - timedelta(minutes=1))
    publish_scheduled()
    publish_scheduled()
    l.refresh_from_db()
    assert l.publish_at is None and l.status in (ListingStatus.PUBLISHING, ListingStatus.LIVE, ListingStatus.IN_REVIEW, ListingStatus.ERROR)
    assert SyncJob.objects.filter(type="publish", payload__listing_id=l.pk).count() == 1


def test_future_listing_waits_and_an_incomplete_one_raises_an_alert(listing):
    _, ws, l, _ = listing
    Listing.objects.filter(pk=l.pk).update(publish_at=timezone.now() + timedelta(hours=1))
    publish_scheduled()
    assert not SyncJob.objects.filter(type="publish").exists()
    Listing.objects.filter(pk=l.pk).update(publish_at=timezone.now() - timedelta(minutes=1), content={"title": ""})
    publish_scheduled()
    l.refresh_from_db()
    assert l.status == ListingStatus.ERROR and Notification.objects.filter(workspace=ws, kind="scheduled_failed").exists()


def test_auto_relist_needs_stock_and_waits_between_attempts(listing):
    _, ws, l, v = listing
    Listing.objects.filter(pk=l.pk).update(status=ListingStatus.ENDED, auto_relist=True)
    StockLevel.objects.create(workspace=ws, variant=v, on_hand=0)
    publish_scheduled()
    assert not SyncJob.objects.filter(type="publish").exists()  # nothing to sell
    StockLevel.objects.filter(variant=v).update(on_hand=5)
    publish_scheduled()
    assert SyncJob.objects.filter(type="publish", payload__listing_id=l.pk).count() == 1
    Listing.objects.filter(pk=l.pk).update(status=ListingStatus.ENDED)  # the channel ended it again straight away
    publish_scheduled()
    assert SyncJob.objects.filter(type="publish", payload__listing_id=l.pk).count() == 1  # not within the hour
