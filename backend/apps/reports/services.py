"""Sales and profit (RP-1 to RP-5). Profit = sale price - product cost - channel fees - shipping - refunds, all in the
workspace currency. Fees are estimates from the channel's fee percentage until the real figure is entered (RP-3)."""
from collections import defaultdict
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from django.utils import timezone

from apps.orders.models import Order, OrderStatus
from apps.pricing.models import PriceRule
from apps.stock.models import StockLevel

from .models import FxRate

ZERO = Decimal("0")
CENT = Decimal("0.01")
MAX_DAYS = 366


def parse_range(params, tz_name):
    """start/end as YYYY-MM-DD (inclusive). Default: the last 30 days. Raises ValueError with a readable message."""
    tz = ZoneInfo(tz_name or "UTC")
    today = timezone.now().astimezone(tz).date()
    try:
        end = date.fromisoformat(params["end"]) if params.get("end") else today
        start = date.fromisoformat(params["start"]) if params.get("start") else end - timedelta(days=29)
    except ValueError:
        raise ValueError("Dates must look like 2026-12-31.")
    if start > end:
        raise ValueError("The start date is after the end date.")
    if (end - start).days >= MAX_DAYS:
        raise ValueError(f"Choose at most {MAX_DAYS} days.")
    return start, end, tz


def rates_for(workspace):
    rates = {r.currency: r.rate for r in FxRate.objects.filter(workspace=workspace)}
    rates[workspace.currency] = Decimal("1")
    return rates


def _blank():
    return {"orders": set(), "units": 0, "revenue": ZERO, "cost": ZERO, "fees": ZERO, "shipping": ZERO, "refunds": ZERO,
            "fees_estimated": False, "unknown_cost_units": 0}


def collect(workspace, start, end, tz, channel=None, group_by="channel"):
    """Returns (groups, warnings). One entry per group_by value (channel | sku | date | order)."""
    lo = datetime.combine(start, time.min, tzinfo=tz)
    hi = datetime.combine(end + timedelta(days=1), time.min, tzinfo=tz)
    orders = Order.objects.filter(workspace=workspace, ordered_at__gte=lo, ordered_at__lt=hi).exclude(status=OrderStatus.CANCELLED)
    if channel:
        orders = orders.filter(channel_account__channel=channel)
    orders = orders.select_related("channel_account").prefetch_related("lines__variant").iterator(chunk_size=500)  # never all at once
    rates = rates_for(workspace)
    fee_rules = {r.channel_account_id: r for r in PriceRule.objects.filter(workspace=workspace, variant__isnull=True)}
    groups, missing = defaultdict(_blank), set()
    for order in orders:
        rate = rates.get(order.currency)
        if rate is None:
            missing.add(order.currency)
            continue
        lines = list(order.lines.all())
        gross = sum((l.price * l.quantity for l in lines), ZERO)
        if not lines or gross <= 0:
            continue
        line_fees = sum((l.fees for l in lines), ZERO)
        if order.fees_total is not None:
            fees, estimated = order.fees_total, False
        elif line_fees > 0:
            fees, estimated = line_fees, False
        else:
            rule = fee_rules.get(order.channel_account_id)
            fees = (gross * rule.fee_percent / 100 + rule.fixed_fee) if rule else ZERO
            estimated = True
        refund = order.refund_amount or (gross if order.status == OrderStatus.REFUNDED else ZERO)
        local_day = order.ordered_at.astimezone(tz).date().isoformat()
        for l in lines:
            share = (l.price * l.quantity) / gross
            key = {"channel": order.channel_account.channel, "sku": l.sku or "(no SKU)", "date": local_day,
                   "order": f"{local_day} · {order.channel_account.channel} · {order.number or order.channel_order_id}"}[group_by]
            g = groups[key]
            g["orders"].add(order.pk)
            g["units"] += l.quantity
            g["revenue"] += l.price * l.quantity * rate
            if l.variant is not None and l.variant.cost is not None:
                g["cost"] += l.variant.cost * l.quantity * rate
            else:
                g["unknown_cost_units"] += l.quantity
            g["fees"] += fees * share * rate
            g["shipping"] += order.shipping_cost * share * rate
            g["refunds"] += min(refund, gross) * share * rate
            g["fees_estimated"] = g["fees_estimated"] or estimated
    warnings = []
    if missing:
        warnings.append(f"Orders in {', '.join(sorted(missing))} are left out because no exchange rate to {workspace.currency} is set.")
    return groups, warnings


def finish(groups, with_costs=True):
    rows = []
    for key, g in sorted(groups.items()):
        row = {"key": key, "orders": len(g["orders"]), "units": g["units"], "revenue": g["revenue"].quantize(CENT)}
        if with_costs:
            profit = g["revenue"] - g["cost"] - g["fees"] - g["shipping"] - g["refunds"]
            row.update({k: g[k].quantize(CENT) for k in ("cost", "fees", "shipping", "refunds")})
            row.update({"profit": profit.quantize(CENT), "fees_estimated": g["fees_estimated"], "unknown_cost_units": g["unknown_cost_units"]})
        rows.append(row)
    return rows


def totals(rows, with_costs=True):
    out = {"orders": sum(r["orders"] for r in rows), "units": sum(r["units"] for r in rows), "revenue": sum((r["revenue"] for r in rows), ZERO)}
    if with_costs:
        for k in ("cost", "fees", "shipping", "refunds", "profit"):
            out[k] = sum((r[k] for r in rows), ZERO)
        out["fees_estimated"] = any(r["fees_estimated"] for r in rows)
    return out


def product_report(workspace, start, end, tz, slow_days=60, limit=200):
    """RP-4: loss-making, slow-moving and out-of-stock products."""
    groups, warnings = collect(workspace, start, end, tz, group_by="sku")
    rows = finish(groups)
    loss = sorted(({**r, "sku": r["key"]} for r in rows if r["profit"] < 0), key=lambda r: r["profit"])[:limit]
    since = timezone.now() - timedelta(days=slow_days)
    from apps.orders.models import OrderLine
    sold = set(OrderLine.objects.filter(order__workspace=workspace, order__ordered_at__gte=since).exclude(order__status=OrderStatus.CANCELLED)
               .values_list("sku", flat=True))
    stock = StockLevel.objects.filter(workspace=workspace).select_related("variant__product")
    out_of_stock, slow = [], []
    for s in stock:
        v = s.variant
        item = {"sku": v.sku, "title": v.product.title, "on_hand": s.on_hand, "available": s.available}
        if s.available <= 0:
            out_of_stock.append(item)
        elif v.sku not in sold:
            slow.append(item)
    return {"loss_making": loss, "slow_moving": sorted(slow, key=lambda i: -i["on_hand"])[:limit], "out_of_stock": out_of_stock[:limit],
            "slow_days": slow_days, "warnings": warnings}
