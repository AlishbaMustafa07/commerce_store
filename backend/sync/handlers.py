"""What happens before a channel call (fresh arguments) and after it (saving what came back)."""
import logging

from django.utils import timezone

log = logging.getLogger(__name__)


def prepare(job):
    """Returns the arguments for the connector call, or None when there is nothing left to do."""
    from apps.listings.models import ListingVariant
    from apps.stock.services import current_channel_quantity

    p = dict(job.payload)
    if job.type == "update_stock":
        lv = ListingVariant.objects.select_related("listing__channel_account").filter(pk=p.get("listing_variant_id")).first()
        if lv is None:
            return None
        # Read the count now, not when the job was queued, so the newest number is always the one sent.
        qty = current_channel_quantity(lv)
        if job.channel_account.channel in ("ebay", "amazon"):
            if lv.inventory_item_id == "FBA":
                return None  # Amazon holds and counts FBA stock itself
            if lv.quantity_sent == qty:
                return None  # a newer job already sent this number: do not spend one of eBay's daily revisions
        if job.channel_account.channel == "ebay":
            from . import ebay
            if ebay.used_today(job.channel_account, lv.listing_id) >= ebay.DAILY_LIMIT:
                from connectors.http import RateLimited
                raise RateLimited("eBay's daily limit of changes to this listing is reached.", retry_after=ebay.seconds_to_reset())
        return {"listing_variant_id": lv.pk, "quantity": qty,
                **({"idempotency_key": job.idempotency_key} if job.channel_account.channel == "shopify" else {})}
    if job.type == "update_price":
        lv = ListingVariant.objects.filter(pk=p.get("listing_variant_id")).first()
        if lv is None or lv.price is None:
            return None
        return {"listing_variant_id": lv.pk, "price": lv.price}  # the newest price, not the one queued
    if job.type in ("publish", "end_listing", "check_listing", "accept_order"):
        if job.type == "accept_order":
            return {"external_order_id": p["external_order_id"], "line_ids": p["line_ids"]}
        return {"listing_id": p["listing_id"]}
    if job.type == "import_orders":
        return {"since": p.get("since") or job.channel_account.settings.get("orders_cursor")}
    if job.type == "import_products":
        return {}
    if job.type == "send_tracking":
        return {k: p[k] for k in ("external_order_id", "carrier", "tracking")}
    return p


def finish(job, result):
    account = job.channel_account
    if job.type == "update_stock":
        from apps.listings.models import ListingVariant
        from apps.stock.services import current_channel_quantity
        lv = ListingVariant.objects.select_related("listing__channel_account").get(pk=job.payload["listing_variant_id"])
        ListingVariant.objects.filter(pk=lv.pk).update(quantity_sent=current_channel_quantity(lv))
        if account.channel == "ebay":
            from . import ebay
            ebay.record(account, lv.listing_id)
        _remember_import(account, result)
    elif job.type == "publish":
        _finish_publish(job, result)
    elif job.type == "check_listing":
        from apps.listings.models import Listing, ListingStatus
        if result["state"] == "live":
            from apps.stock.services import current_channel_quantity
            from .engine import enqueue
            Listing.objects.filter(pk=job.payload["listing_id"], status=ListingStatus.IN_REVIEW).update(status=ListingStatus.LIVE, errors=[])
            for lv in Listing.objects.get(pk=job.payload["listing_id"]).variants.select_related("listing__channel_account"):
                if lv.quantity_sent != current_channel_quantity(lv):
                    enqueue(account, "update_stock", f"stock-after-review:{lv.pk}:{job.pk}", {"listing_variant_id": lv.pk})
        elif result["state"] == "error":
            Listing.objects.filter(pk=job.payload["listing_id"], status=ListingStatus.IN_REVIEW).update(status=ListingStatus.ERROR, errors=result["errors"])
    elif job.type == "end_listing":
        from apps.listings.models import Listing, ListingStatus
        Listing.objects.filter(pk=job.payload["listing_id"]).update(status=ListingStatus.ENDED)
    elif job.type == "import_orders":
        from apps.notifications.services import notify
        from apps.orders.services import ingest_order
        failed = 0
        for order in result["orders"]:
            try:
                saved, _ = ingest_order(account, order)
                if order.get("needs_acceptance") and saved.status != "oversold":
                    from .engine import enqueue  # accept what we can fill; an oversold order is left for the seller to decide
                    enqueue(account, "accept_order", f"accept:{account.pk}:{order['external_id']}",
                            {"external_order_id": order["external_id"], "line_ids": order["line_ids"]})
            except Exception:  # noqa: BLE001 - one bad order must not block the rest
                failed += 1
                log.exception("Could not import order %s from %s", order.get("external_id"), account.pk)
        account.settings["orders_cursor"] = result["cursor"]
        account.save(update_fields=["settings"])
        if failed:
            notify(account.workspace, "order_import_failed", f"{failed} order(s) from {account.name or account.channel} could not be imported.",
                   dedupe_key=f"orders-failed:{account.pk}")
    elif job.type == "import_products":
        from apps.catalog.channel_import import import_channel_products
        from apps.catalog.models import ImportJob
        import_channel_products(account, result, ImportJob.objects.get(pk=job.payload["import_job_id"]))
    elif job.type == "send_tracking":
        from apps.orders.models import Order, OrderStatus, Shipment
        shipment = Shipment.objects.get(pk=job.payload["shipment_id"])
        shipment.sent_at = timezone.now()
        shipment.save(update_fields=["sent_at"])
        Order.objects.filter(pk=shipment.order_id, status__in=[OrderStatus.NEW, OrderStatus.ACCEPTED, OrderStatus.OVERSOLD]).update(status=OrderStatus.SHIPPED)


def _remember_import(account, result):
    """Best Buy checks offers after accepting them. Remember the import so a failure is noticed later."""
    if account.channel != "bestbuy" or not (result or {}).get("import_id"):
        return
    from apps.channels.models import ChannelAccount
    from django.db import transaction
    with transaction.atomic():
        a = ChannelAccount.objects.select_for_update().get(pk=account.pk)
        pending = (a.settings.get("pending_imports") or [])[-49:]
        a.settings["pending_imports"] = pending + [{"id": result["import_id"], "at": timezone.now().isoformat()}]
        a.save(update_fields=["settings"])


def _finish_publish(job, result):
    from apps.listings.models import Listing, ListingStatus, ListingVariant
    listing = Listing.objects.select_related("channel_account").get(pk=job.payload["listing_id"])
    if listing.channel_account.channel in ("amazon", "bestbuy"):  # the channel checks the item after accepting it
        listing.external_id, listing.status, listing.errors = result["external_id"], ListingStatus.IN_REVIEW, []
        if result.get("import_id"):
            listing.content = {**listing.content, "import_id": result["import_id"]}
        listing.save(update_fields=["external_id", "status", "errors", "content"])
        for lv in listing.variants.select_related("variant"):
            sku = result["skus"].get(str(lv.pk))
            if sku:
                ListingVariant.objects.filter(pk=lv.pk).update(channel_sku=sku, external_id=sku, quantity_sent=result["quantities"].get(str(lv.pk)))
        return
    listing.external_id = result["external_id"]
    listing.status, listing.errors = ListingStatus.LIVE, []
    listing.content = {**listing.content, "ebay_listing_id": result["listing_id"], "group_key": result["group_key"]}
    listing.save(update_fields=["external_id", "status", "errors", "content"])
    for lv in listing.variants.select_related("variant"):
        offer = result["offers"].get(str(lv.pk))
        if offer:
            ListingVariant.objects.filter(pk=lv.pk).update(
                external_id=offer, channel_sku=lv.channel_sku or lv.variant.sku, inventory_item_id=lv.channel_sku or lv.variant.sku,
                quantity_sent=result["quantities"].get(str(lv.pk)))


def failed(job, message, alert=True):
    """Called when a job has failed for good. alert=False when the user is already told another way."""
    from apps.notifications.services import notify
    if job.type == "publish":
        from apps.listings.models import Listing, ListingStatus
        Listing.objects.filter(pk=job.payload.get("listing_id")).update(
            status=ListingStatus.ERROR, errors=[m.strip() for m in message.split(" | ") if m.strip()] or [message])
    if job.type == "import_products":
        from apps.catalog.models import ImportJob
        ImportJob.objects.filter(pk=job.payload.get("import_job_id")).update(status="failed", error=message, finished_at=timezone.now())
    if not alert:
        return
    account = job.channel_account
    names = {"update_stock": "A stock update", "update_price": "A price update", "send_tracking": "Sending tracking",
             "import_orders": "Checking for new orders", "import_products": "Importing products",
             "publish": "Publishing a listing", "end_listing": "Ending a listing", "check_listing": "Checking a listing", "accept_order": "Accepting an order"}
    notify(account.workspace, "sync_failed", f"{names.get(job.type, 'A sync')} to {account.name or account.channel} failed: {message}",
           dedupe_key=f"sync-failed:{account.pk}:{job.type}")


def limit_reached(job):
    """eBay's daily revision limit stopped a stock change; the seller hears about it once a day."""
    from django.utils import timezone as tz
    from apps.notifications.services import notify
    account = job.channel_account
    notify(account.workspace, "sync_delayed",
           f"eBay allows a limited number of changes per listing each day. Some stock updates to {account.name or account.channel} will be sent tomorrow.",
           dedupe_key=f"ebay-limit:{account.pk}:{tz.now().date()}")
