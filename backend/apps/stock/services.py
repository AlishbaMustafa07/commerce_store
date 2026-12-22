from django.db import transaction

from .models import StockLevel, StockMovement


class InsufficientStock(Exception):
    pass


def channel_quantity(available: int, buffer: int = 0, max_shown: int | None = None) -> int:
    """ST-4: channel quantity = available minus its buffer, never below zero, capped at max shown."""
    qty = max(available - (buffer or 0), 0)
    return min(qty, max_shown) if max_shown is not None else qty


def current_channel_quantity(listing_variant) -> int:
    """The number to show on a channel right now (read at send time, so the latest count always wins)."""
    level = StockLevel.objects.filter(variant_id=listing_variant.variant_id).first()
    cfg = listing_variant.listing.channel_account.settings or {}
    return channel_quantity(level.available if level else 0, cfg.get("buffer", 0), cfg.get("max_shown"))


def adjust_stock(variant, change: int, reason: str, source: str = "", user=None, order=None,
                 allow_negative: bool = True, push: bool = True, exclude_account_id=None):
    """Locks the stock row inside a transaction, changes the count and writes the history.
    Returns the StockMovement. With allow_negative=False it raises InsufficientStock instead of overselling."""
    with transaction.atomic():
        level, _ = StockLevel.objects.select_for_update().get_or_create(
            variant=variant, defaults={"workspace": variant.workspace}
        )
        if not allow_negative and level.on_hand - level.reserved + change < 0:
            raise InsufficientStock(variant.sku)
        level.on_hand += change
        level.save(update_fields=["on_hand"])
        movement = StockMovement.objects.create(
            workspace=variant.workspace, variant=variant, change=change, reason=reason,
            source=source, user=user, order=order,
        )
    if push:
        push_stock(variant, movement, exclude_account_id)
    return movement


def push_stock(variant, movement, exclude_account_id=None):
    """ST-3: send the new count to every linked, connected channel (one job per channel)."""
    from apps.channels.models import ConnectionStatus
    from apps.listings.models import ListingStatus, ListingVariant
    from sync.engine import enqueue

    qs = ListingVariant.objects.filter(
        variant=variant,
        listing__status=ListingStatus.LIVE,
        listing__channel_account__status=ConnectionStatus.CONNECTED,
    ).select_related("listing__channel_account")
    if exclude_account_id:
        qs = qs.exclude(listing__channel_account_id=exclude_account_id)
    for lv in qs:
        enqueue(lv.listing.channel_account, "update_stock", f"stock:{lv.pk}:{movement.pk}", {"listing_variant_id": lv.pk})
