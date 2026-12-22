"""Checks a listing before it is sent to a channel, so the seller sees every problem at once (LI-6)."""
from .models import Listing

REQUIRED_SETTINGS = {
    "fulfillment_policy_id": "Choose a shipping (fulfillment) policy in the eBay settings.",
    "payment_policy_id": "Choose a payment policy in the eBay settings.",
    "return_policy_id": "Choose a return policy in the eBay settings.",
    "merchant_location_key": "Choose or create an item location in the eBay settings.",
}


def ebay_problems(listing) -> list:
    c, cfg = listing.content or {}, listing.channel_account.settings or {}
    out = []
    title = (c.get("title") or "").strip()
    if not title:
        out.append("The title is empty.")
    elif len(title) > 80:
        out.append(f"The title is {len(title)} characters; eBay allows 80.")
    if not c.get("category_id"):
        out.append("Choose an eBay category.")
    if not [i for i in (c.get("images") or listing.product.images or []) if i]:
        out.append("Add at least one image.")
    out += [msg for key, msg in REQUIRED_SETTINGS.items() if not cfg.get(key)]
    lvs = list(listing.variants.select_related("variant"))
    if not lvs:
        out.append("Choose which variants to sell on eBay.")
    for lv in lvs:
        price = lv.price or listing.price
        sku = lv.channel_sku or lv.variant.sku
        if not price or price <= 0:
            out.append(f"{sku}: set a price above zero.")
    names = {tuple(sorted((lv.variant.options or {}).keys())) for lv in lvs}
    if len(names) > 1:
        out.append("All variants must use the same options (for example Colour and Size).")
    single = len(lvs) == 1 and not (lvs[0].variant.options or {})
    if lvs:
        ext = f"sku:{lvs[0].channel_sku or lvs[0].variant.sku}" if single else f"grp{listing.pk}a{listing.channel_account_id}"
        if Listing.objects.filter(channel_account=listing.channel_account, external_id=ext).exclude(pk=listing.pk).exists():
            out.append("This item is already linked to another listing on this eBay account.")
    return out


def amazon_problems(listing) -> list:
    c = listing.content or {}
    out = []
    title = (c.get("title") or "").strip()
    if not title:
        out.append("The title is empty.")
    elif len(title) > 200:
        out.append(f"The title is {len(title)} characters; Amazon allows 200 in most categories.")
    if not c.get("product_type"):
        out.append("Choose an Amazon product type.")
    if not (c.get("brand") or listing.product.brand):
        out.append("Add the brand.")
    if not [i for i in (c.get("images") or listing.product.images or []) if i]:
        out.append("Add at least one image (a public https address).")
    lvs = list(listing.variants.select_related("variant"))
    if not lvs:
        out.append("Choose which variants to sell on Amazon.")
    for lv in lvs:
        sku = lv.channel_sku or lv.variant.sku
        if len(sku) > 40:
            out.append(f"{sku}: Amazon SKUs can be at most 40 characters.")
        if not (lv.price or listing.price) or (lv.price or listing.price) <= 0:
            out.append(f"{sku}: set a price above zero.")
    if lvs:
        ext = f"sku:{lvs[0].channel_sku or lvs[0].variant.sku}" if len(lvs) == 1 else f"amz{listing.pk}a{listing.channel_account_id}"
        if Listing.objects.filter(channel_account=listing.channel_account, external_id=ext).exclude(pk=listing.pk).exists():
            out.append("This item is already linked to another listing on this Amazon account.")
    return out


def bestbuy_problems(listing) -> list:
    from connectors.bestbuy.connector import product_reference
    c = listing.content or {}
    out = []
    lvs = list(listing.variants.select_related("variant"))
    if not lvs:
        out.append("Choose which variants to sell on Best Buy.")
    for lv in lvs:
        sku = lv.channel_sku or lv.variant.sku
        price = lv.price or listing.price
        if not price or price <= 0:
            out.append(f"{sku}: set a price above zero.")
        if not product_reference(lv.variant, c)[0]:
            out.append(f"{sku}: add a UPC/EAN barcode, or enter the Best Buy product ID.")
    if c.get("product_id") and len(lvs) > 1:
        out.append("One Best Buy product ID fits one variant. Use barcodes when selling several variants.")
    if lvs:
        ext = f"sku:{lvs[0].channel_sku or lvs[0].variant.sku}" if len(lvs) == 1 else f"bby{listing.pk}a{listing.channel_account_id}"
        if Listing.objects.filter(channel_account=listing.channel_account, external_id=ext).exclude(pk=listing.pk).exists():
            out.append("This item is already linked to another listing on this Best Buy account.")
    return out


def local_problems(listing) -> list:
    return {"amazon": amazon_problems, "bestbuy": bestbuy_problems}.get(listing.channel_account.channel, ebay_problems)(listing)
