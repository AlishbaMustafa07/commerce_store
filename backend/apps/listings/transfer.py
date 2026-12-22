"""LI-7: copy listings from one channel to another. The content is mapped to the target's rules and options
(LI-4); what cannot be mapped (categories, product types) is reported, never guessed."""
from decimal import Decimal

from django.db import transaction
from rest_framework.exceptions import ValidationError

from apps.pricing.services import money, rule_price

from .models import Listing, ListingStatus, ListingVariant
from .validation import local_problems

TARGETS = ("ebay", "amazon", "bestbuy")
TITLE_MAX = {"ebay": 80, "amazon": 200, "bestbuy": 150}
# Option names sellers type in different ways, and the name each channel uses (LI-4).
SYNONYMS = {"colour": "color", "color": "color", "size": "size", "material": "material", "style": "style", "pattern": "pattern"}
EBAY_ASPECT = {"color": "Color", "size": "Size", "material": "Material", "style": "Style", "pattern": "Pattern"}


class _Rollback(Exception):
    pass


def map_options(channel, option_names):
    """Returns (mapping for the listing, flags). Only names that differ from the channel's own are written down."""
    mapping, flags = {}, []
    for name in sorted(option_names):
        canon = SYNONYMS.get(name.strip().lower())
        if channel == "ebay":
            mapping[name] = EBAY_ASPECT.get(canon, name)
        elif channel == "amazon":
            if canon:
                mapping[name] = canon
            else:
                flags.append(f"Check which Amazon attribute the option '{name}' belongs to.")
    return mapping, flags


def _clip(text, limit):
    if len(text) <= limit:
        return text, False
    return (text[:limit].rsplit(" ", 1)[0] or text[:limit]).rstrip(" ,;:-"), True


def map_content(product, source, target):
    """What the new listing will say, and what needs the seller's attention."""
    c = dict((source.content if source else {}) or {})
    channel, flags = target.channel, []
    title, clipped = _clip((c.get("title") or product.title or "").strip(), TITLE_MAX[channel])
    if clipped:
        flags.append(f"The title was shortened to {TITLE_MAX[channel]} characters for {channel}.")
    description = c.get("description") if c.get("description") is not None else product.description
    bullets = c.get("bullets") or product.bullets or []
    content = {"title": title, "description": description or "", "images": c.get("images") or product.images or []}
    if channel == "ebay":
        if bullets:
            content["description"] = (content["description"] + "\n\n" + "\n".join(f"• {b}" for b in bullets)).strip()
            flags.append("Bullet points were added to the end of the description (eBay has no bullet field).")
        content["condition"] = c.get("condition") or "NEW"
    else:
        content["bullets"] = list(bullets)[:5]
        content["brand"] = c.get("brand") or product.brand
    names = {n for v in product.variants.all() for n in (v.options or {})}
    key = "option_aspects" if channel == "ebay" else "option_attributes"
    if channel in ("ebay", "amazon") and names:
        mapping, option_flags = map_options(channel, names)
        content[key] = mapping
        flags += option_flags
    flags.append({"ebay": "Choose an eBay category.", "amazon": "Choose an Amazon product type.", "bestbuy": "Check the Best Buy product ID or barcodes."}[channel]
                 if not (channel == "ebay" and c.get("category_id")) else "")
    return content, [f for f in flags if f]


def variant_prices(product, source, target):
    """Price per variant on the target: the target's own rule applied to the master price, otherwise the source price."""
    from apps.pricing.services import rule_for
    src = {lv.variant_id: lv.price for lv in source.variants.all()} if source else {}
    out = {}
    for v in product.variants.all():
        rule = rule_for(target, v)
        if rule is not None and v.price is not None:
            out[v.pk] = rule_price(rule, v.price)
        else:
            price = src.get(v.pk) if src.get(v.pk) is not None else v.price
            out[v.pk] = money(price) if price is not None else None
    return out


def _create(product, source, target, workspace):
    content, flags = map_content(product, source, target)
    listing = Listing.objects.create(workspace=workspace, product=product, channel_account=target, content=content)
    prices = variant_prices(product, source, target)
    for v in product.variants.all():
        ListingVariant.objects.create(listing=listing, variant=v, channel_sku=v.sku, price=prices[v.pk])
    return listing, flags


def check_target(target):
    if target.channel not in TARGETS:
        raise ValidationError({"target_account": "Copying listings works for eBay, Amazon and Best Buy so far."})


def preview_item(product, source, target, workspace):
    """What would be created, without creating anything."""
    if Listing.objects.filter(product=product, channel_account=target).exists():
        return {"product": product.pk, "title": product.title, "status": "skip", "problems": ["This product already has a listing on the target channel."], "flags": []}
    try:
        with transaction.atomic():
            listing, flags = _create(product, source, target, workspace)
            problems = local_problems(listing)
            result = {"product": product.pk, "title": listing.content["title"], "status": "ready" if not problems else "needs_work",
                      "content": listing.content, "flags": flags, "problems": problems,
                      "variants": [{"sku": lv.channel_sku, "price": str(lv.price) if lv.price is not None else None, "options": lv.variant.options}
                                   for lv in listing.variants.select_related("variant")]}
            raise _Rollback
    except _Rollback:
        return result


def transfer_item(product, source, target, workspace, publish):
    """Creates the draft listing; optionally publishes it. Returns a short message; raises when this item failed."""
    from .actions import start_publish
    if Listing.objects.filter(product=product, channel_account=target).exists():
        raise ValidationError("This product already has a listing on the target channel.")
    with transaction.atomic():
        listing, flags = _create(product, source, target, workspace)
    note = f" ({len(flags)} thing(s) to check)" if flags else ""
    if not publish:
        return f"Created as a draft{note}"
    try:
        start_publish(listing)
    except ValidationError as exc:
        problems = exc.detail.get("problems") if isinstance(exc.detail, dict) else None
        raise ValueError("Created as a draft but not published: " + " ".join(map(str, problems or exc.detail)))
    return f"Created and sent to be published{note}"
