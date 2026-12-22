import logging
from decimal import Decimal

from django.db import transaction

from apps.catalog.models import Variant
from apps.notifications.services import notify
from apps.stock.models import StockLevel
from apps.stock.services import InsufficientStock, adjust_stock, push_stock

from .models import Order, OrderLine, OrderStatus

log = logging.getLogger(__name__)

# What connectors report -> what we store. Only these four exist on the channel side.
INCOMING = {"new": OrderStatus.NEW, "shipped": OrderStatus.SHIPPED, "cancelled": OrderStatus.CANCELLED, "refunded": OrderStatus.REFUNDED}


def _dec(value):
    return Decimal(str(value or 0))


def ingest_order(account, data):
    """Saves an order from a channel exactly once (OR-2) and keeps stock in step (ST-2, ST-3).

    data: external_id, number, status (new|shipped|cancelled|refunded), ordered_at, currency, total,
          lines[{sku, quantity, price, tax, external_id}]
    Safe to call again with the same order: it only applies what changed."""
    incoming = data["status"]
    pushes = {}
    oversold = False
    with transaction.atomic():
        order, created = Order.objects.select_for_update().get_or_create(
            channel_account=account,
            channel_order_id=str(data["external_id"]),
            defaults={
                "workspace": account.workspace, "number": str(data.get("number") or ""),
                "ordered_at": data.get("ordered_at"), "ship_by": data.get("ship_by"), "currency": data.get("currency") or "USD",
                "total": _dec(data.get("total")), "status": OrderStatus.NEW,
            },
        )
        if created:
            for ld in data["lines"]:
                sku = (ld.get("sku") or "").strip()
                variant = Variant.objects.filter(workspace=account.workspace, sku=sku).first() if sku else None
                line = OrderLine.objects.create(
                    order=order, variant=variant, sku=sku, quantity=ld["quantity"], price=_dec(ld.get("price")),
                    tax=_dec(ld.get("tax")), external_id=str(ld.get("external_id") or ""),
                )
                # A variant with no stock count is not tracked here, so a sale cannot oversell it.
                if incoming == "cancelled" or variant is None or not StockLevel.objects.filter(variant=variant).exists():
                    continue
                try:
                    mv = adjust_stock(variant, -line.quantity, "sale", source=account.channel, order=order,
                                      allow_negative=False, push=False)
                except InsufficientStock:
                    oversold = True
                    continue
                line.stock_applied = True
                line.save(update_fields=["stock_applied"])
                pushes[variant.pk] = (variant, mv)
            order.status = OrderStatus.OVERSOLD if oversold else INCOMING[incoming]
            order.save(update_fields=["status"])
        else:
            if incoming == "cancelled" and order.status != OrderStatus.CANCELLED:
                for line in order.lines.select_related("variant").filter(stock_applied=True, restored=False):
                    mv = adjust_stock(line.variant, line.quantity, "cancellation", source=account.channel,
                                      order=order, push=False)
                    line.restored = True
                    line.save(update_fields=["restored"])
                    pushes[line.variant_id] = (line.variant, mv)
                order.status = OrderStatus.CANCELLED
                order.save(update_fields=["status"])
            elif incoming == "refunded" and order.status not in (OrderStatus.REFUNDED, OrderStatus.CANCELLED):
                # Returned goods go back on the shelf only after the user confirms (ST-2).
                order.status = OrderStatus.REFUNDED
                order.save(update_fields=["status"])
            elif incoming == "shipped" and order.status in (OrderStatus.NEW, OrderStatus.ACCEPTED, OrderStatus.OVERSOLD):
                order.status = OrderStatus.SHIPPED
                order.save(update_fields=["status"])
        for variant, mv in pushes.values():
            push_stock(variant, mv, exclude_account_id=account.pk)
    if oversold:
        notify(account.workspace, "oversold",
               f"Order {order.number or order.channel_order_id} on {account.channel} was sold without enough stock.",
               dedupe_key=f"oversold:{order.pk}")
    return order, created
