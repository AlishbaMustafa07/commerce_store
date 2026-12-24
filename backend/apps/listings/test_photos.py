import io

import pytest
from PIL import Image

from apps.listings import photos
from apps.listings.models import Listing
from apps.catalog.models import Product
from connectors.http import ChannelRequestError

pytestmark = pytest.mark.django_db


def png(w, h, color=(255, 255, 255), fmt="PNG"):
    b = io.BytesIO()
    Image.new("RGB", (w, h), color).save(b, fmt)
    return b.getvalue()


def loader(mapping):
    def _load(url):
        if url not in mapping:
            raise ChannelRequestError("We could not download this picture.")
        return mapping[url]
    return _load


def test_amazon_rules_size_format_and_white_main_picture():
    imgs = {"https://x/ok.png": png(1200, 1200), "https://x/small.png": png(300, 300), "https://x/dark.png": png(1200, 1200, (30, 30, 30)),
            "https://x/webp.webp": png(1200, 1200, fmt="WEBP"), "https://x/junk": b"not an image"}
    ld = loader(imgs)
    r = photos.check_images("amazon", ["https://x/ok.png", "https://x/small.png"], ld)
    assert r["images"][0]["ok"] and not r["images"][1]["ok"] and "Too small" in r["images"][1]["problems"][0] and not r["ok"]
    assert not photos.check_images("amazon", ["https://x/dark.png"], ld)["images"][0]["ok"]  # main picture must be white
    assert photos.check_images("amazon", ["https://x/ok.png", "https://x/dark.png"], ld)["images"][1]["ok"]  # others may be anything
    assert "not accepted" in photos.check_images("amazon", ["https://x/webp.webp"], ld)["images"][0]["problems"][0]
    assert "not a picture" in photos.check_images("ebay", ["https://x/junk"], ld)["images"][0]["problems"][0]
    assert "could not download" in photos.check_images("ebay", ["https://x/missing"], ld)["images"][0]["problems"][0]


def test_counts_and_empty_and_tips():
    r = photos.check_images("amazon", [], loader({}))
    assert not r["ok"] and "no pictures" in r["problems"][0]
    r = photos.check_images("amazon", ["https://x/a.png"] * 10, loader({"https://x/a.png": png(700, 700)}))
    assert any("allows 9" in p for p in r["problems"]) and r["images"][0]["tips"]


def test_private_addresses_are_refused_before_any_download():
    with pytest.raises(ChannelRequestError):
        photos.fetch("http://127.0.0.1/a.png")
    with pytest.raises(ChannelRequestError):
        photos.fetch("https://localhost/a.png")


def test_endpoint_checks_the_listing_pictures(auth_client, make_account, monkeypatch):
    api, ws = auth_client("o@x.com")
    acct = make_account(ws, "ebay")
    p = Product.objects.create(workspace=ws, title="T", images=["https://x/ok.png"])
    l = Listing.objects.create(workspace=ws, product=p, channel_account=acct)
    monkeypatch.setattr(photos, "fetch", loader({"https://x/ok.png": png(1700, 1700)}))
    r = api.get(f"/api/v1/listings/{l.pk}/photos/").json()
    assert r["channel"] == "ebay" and r["ok"] and r["images"][0]["width"] == 1700
