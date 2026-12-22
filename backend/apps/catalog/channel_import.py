"""Brings products from a channel into the master catalog (PR-1) and links them (PR-2).

Matching: by SKU first. A product that only matches by GTIN is doubtful, so it is reported for the user to
confirm instead of being linked on a guess."""
from django.db import transaction
from django.utils import timezone

from apps.listings.models import Listing, ListingStatus, ListingVariant
from apps.stock.models import StockLevel, StockMovement

from .models import ImportJob, Product, Variant
from .services import set_tags


def import_channel_products(account, products, job: ImportJob):
    ws = account.workspace
    results, created_products = [], {}
    job.status = ImportJob.Status.RUNNING
    job.total = sum(len(p["variants"]) for p in products)
    job.save(update_fields=["status", "total"])
    for p in products:
        for v in p["variants"]:
            sku = (v.get("sku") or "").strip()
            result = {"row": job.processed + 2, "sku": sku, "status": "", "errors": []}
            try:
                if not sku:
                    result.update(status="error", errors=["This item has no SKU on the channel, so it cannot be matched."])
                else:
                    with transaction.atomic():
                        result["status"] = _import_variant(account, ws, p, v, sku, created_products)
            except Exception as exc:  # noqa: BLE001 - reported per item
                result.update(status="error", errors=[str(exc)])
            if result["status"] == "error":
                job.failed += 1
            else:
                job.succeeded += 1
            job.processed += 1
            results.append(result)
    job.results = results
    job.status = ImportJob.Status.DONE
    job.finished_at = timezone.now()
    job.save()
    return job


def _import_variant(account, ws, p, v, sku, created_products):
    variant = Variant.objects.filter(workspace=ws, sku=sku).select_related("product").first()
    outcome = "linked"
    if variant is None:
        gtin = (v.get("gtin") or "").strip()
        if gtin and Variant.objects.filter(workspace=ws, gtin=gtin).exists():
            return "needs_confirmation"  # same barcode, different SKU: do not guess
        product = created_products.get(p["external_id"])
        if product is None:
            existing = Listing.objects.filter(channel_account=account, external_id=p["external_id"]).first()
            product = existing.product if existing else Product.objects.create(
                workspace=ws, title=p["title"][:500], description=p.get("description", ""),
                brand=(p.get("brand") or "")[:200], images=[i for i in p.get("images", []) if i],
            )
            if not existing and p.get("tags"):
                set_tags(product, p["tags"])
            created_products[p["external_id"]] = product
        variant = Variant.objects.create(
            workspace=ws, product=product, sku=sku, gtin=(v.get("gtin") or "")[:20],
            options=v.get("options") or {}, weight=v.get("weight") or None,
        )
        if v.get("quantity") is not None and not StockLevel.objects.filter(variant=variant).exists():
            StockLevel.objects.create(workspace=ws, variant=variant, on_hand=max(int(v["quantity"]), 0))
            StockMovement.objects.create(workspace=ws, variant=variant, change=max(int(v["quantity"]), 0),
                                         reason="import", source=account.channel)
        outcome = "created"
    listing, _ = Listing.objects.get_or_create(
        channel_account=account, external_id=p["external_id"],
        defaults={"workspace": ws, "product": variant.product, "status": ListingStatus.LIVE},
    )
    ListingVariant.objects.update_or_create(
        listing=listing, variant=variant,
        defaults={"channel_sku": sku, "external_id": v.get("external_id", ""),
                  "inventory_item_id": v.get("inventory_item_id", ""), "price": v.get("price") or None,
                  "quantity_sent": v.get("quantity")},
    )
    return outcome
