"""Photo check: does each image meet the channel's picture rules? Review only, nothing is changed.

The rules below are the published picture guidelines as we understand them. Channels change them, so they live in
one table (RULES) that is easy to update, and every result says which rule it came from."""
import io

import requests
from PIL import Image, UnidentifiedImageError

from connectors.http import ChannelRequestError, assert_public_https_url

MAX_IMAGES_CHECKED = 12
MAX_BYTES = 12 * 1024 * 1024
TIMEOUT = (4, 10)

# min_side: shortest allowed longest-side in pixels. good_side: where the channel's zoom works. max_count: pictures per listing.
RULES = {
    "amazon": {"min_side": 500, "good_side": 1000, "max_side": 10000, "max_count": 9, "formats": {"JPEG", "PNG", "GIF", "TIFF"},
               "max_bytes": 10 * 1024 * 1024, "white_main": True},
    "ebay": {"min_side": 500, "good_side": 1600, "max_side": 9000, "max_count": 24, "formats": {"JPEG", "PNG", "GIF", "BMP", "TIFF", "WEBP"},
             "max_bytes": 12 * 1024 * 1024, "white_main": False},
    "bestbuy": {"min_side": 500, "good_side": 1000, "max_side": 5000, "max_count": 10, "formats": {"JPEG", "PNG"},
                "max_bytes": 10 * 1024 * 1024, "white_main": False},
    "shopify": {"min_side": 500, "good_side": 2048, "max_side": 5760, "max_count": 250, "formats": {"JPEG", "PNG", "GIF", "WEBP"},
                "max_bytes": 20 * 1024 * 1024, "white_main": False},
    "woocommerce": {"min_side": 500, "good_side": 1000, "max_side": 10000, "max_count": 100, "formats": {"JPEG", "PNG", "GIF", "WEBP"},
                    "max_bytes": 12 * 1024 * 1024, "white_main": False},
}


def fetch(url):
    """Downloads one image with a size cap. Public https only, no redirects, so it cannot be pointed at our own network."""
    assert_public_https_url(url)
    try:
        r = requests.get(url, stream=True, timeout=TIMEOUT, allow_redirects=False, headers={"User-Agent": "listing-photo-check"})
    except requests.RequestException:
        raise ChannelRequestError("We could not download this picture.")
    if r.status_code != 200:
        raise ChannelRequestError(f"The picture address answered with an error ({r.status_code}).")
    data = b""
    for chunk in r.iter_content(64 * 1024):
        data += chunk
        if len(data) > MAX_BYTES:
            raise ChannelRequestError("This picture is larger than 12 MB.")
    return data


def _is_white_background(img):
    """Amazon's main picture must have a pure white background: look at the border pixels."""
    rgb = img.convert("RGB")
    w, h = rgb.size
    points = [(x, y) for x in range(0, w, max(w // 20, 1)) for y in (0, h - 1)] + [(x, y) for y in range(0, h, max(h // 20, 1)) for x in (0, w - 1)]
    white = sum(1 for p in points if min(rgb.getpixel(p)) >= 250)
    return white / len(points) >= 0.9


def check_one(url, rule, is_main, loader=None):
    out = {"url": url, "ok": True, "problems": [], "tips": [], "width": None, "height": None, "format": None, "bytes": None}

    def bad(msg):
        out["ok"] = False
        out["problems"].append(msg)

    try:
        data = (loader or fetch)(url)
    except ChannelRequestError as exc:
        bad(str(exc))
        return out
    out["bytes"] = len(data)
    try:
        img = Image.open(io.BytesIO(data))
        img.load()
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError):
        bad("This is not a picture we can read.")
        return out
    out["width"], out["height"], out["format"] = img.width, img.height, img.format
    side = max(img.width, img.height)
    if img.format not in rule["formats"]:
        bad(f"{img.format} is not accepted. Use {', '.join(sorted(rule['formats']))}.")
    if side < rule["min_side"]:
        bad(f"Too small: {img.width}×{img.height}. The longest side must be at least {rule['min_side']} px.")
    elif side < rule["good_side"]:
        out["tips"].append(f"Zoom works best from {rule['good_side']} px on the longest side; this one is {side} px.")
    if side > rule["max_side"]:
        bad(f"Too large: the longest side is {side} px; the limit is {rule['max_side']}.")
    if len(data) > rule["max_bytes"]:
        bad(f"The file is {len(data) // (1024 * 1024)} MB; the limit is {rule['max_bytes'] // (1024 * 1024)} MB.")
    if rule["white_main"] and is_main and not _is_white_background(img):
        bad("The main picture needs a pure white background.")
    return out


def check_images(channel, urls, loader=None):
    rule = RULES.get(channel) or RULES["woocommerce"]
    urls = [u for u in (urls or []) if isinstance(u, str) and u.strip()]
    result = {"channel": channel, "count": len(urls), "max_count": rule["max_count"], "images": [], "problems": [], "ok": True}
    if not urls:
        result["problems"].append("There are no pictures yet. Add at least one.")
    if len(urls) > rule["max_count"]:
        result["problems"].append(f"{len(urls)} pictures; this channel allows {rule['max_count']}.")
    if len(urls) > MAX_IMAGES_CHECKED:
        result["problems"].append(f"Only the first {MAX_IMAGES_CHECKED} were checked.")
    for i, url in enumerate(urls[:MAX_IMAGES_CHECKED]):
        result["images"].append(check_one(url, rule, i == 0, loader))
    result["ok"] = not result["problems"] and all(i["ok"] for i in result["images"])
    return result
