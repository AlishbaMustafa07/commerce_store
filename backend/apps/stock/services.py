from django.db import transaction

from .models import StockLevel, StockMovement


def channel_quantity(available: int, buffer: int = 0, max_shown: int | None = None) -> int:
    """ST-4: channel quantity = available minus its buffer, never below zero."""
    qty = max(available - buffer, 0)
    return min(qty, max_shown) if max_shown is not None else qty


def adjust_stock(variant, change: int, reason: str, source: str = ""):
    """Lock the stock row inside a transaction (select_for_update) and log the movement."""
    with transaction.atomic():
        level, _ = StockLevel.objects.select_for_update().get_or_create(
            variant=variant, defaults={"workspace": variant.workspace}
        )
        level.on_hand += change
        level.save(update_fields=["on_hand"])
        StockMovement.objects.create(
            workspace=variant.workspace, variant=variant, change=change, reason=reason, source=source
        )
        return level
