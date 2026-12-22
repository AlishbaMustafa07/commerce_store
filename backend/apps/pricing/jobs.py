import csv
import io
from decimal import Decimal, InvalidOperation

from django.db import transaction

from apps.catalog.itemjobs import run_items
from apps.catalog.models import Variant
from apps.channels.models import ChannelAccount
from apps.listings.models import ListingVariant

from .models import PriceRule, PriceSource
from .services import rule_price, set_price


def _rule_items(rule, user, workspace):
    lvs = ListingVariant.objects.filter(listing__channel_account=rule.channel_account).select_related(
        "variant", "listing__channel_account", "listing__workspace")
    if rule.variant_id:
        lvs = lvs.filter(variant_id=rule.variant_id)
    else:  # the channel default does not touch variants that have a rule of their own
        lvs = lvs.exclude(variant_id__in=PriceRule.objects.filter(channel_account=rule.channel_account, variant__isnull=False).values("variant_id"))
    items = []
    for lv in lvs:
        def one(lv=lv):
            base = lv.variant.price
            if base is None:
                raise ValueError("This variant has no master price.")
            new = rule_price(rule, base)
            change = set_price(lv, new, user=user, source=PriceSource.RULE, reason=f"Price rule applied to master price {base}")
            return f"{change.old_price} → {change.new_price}" if change else "Already at this price"
        items.append((lv.variant.sku, one))
    return items


def run_apply_rule(job_id, rule_id):
    return run_items(job_id, lambda job: _rule_items(PriceRule.objects.select_related("channel_account").get(pk=rule_id), job.created_by, job.workspace))


def _num(raw, field):
    raw = (raw or "").strip()
    if raw == "":
        return None
    try:
        d = Decimal(raw)
    except InvalidOperation:
        raise ValueError(f"{field}: '{raw}' is not a number")
    if not d.is_finite() or d < 0 or d >= Decimal(10) ** 10:
        raise ValueError(f"{field}: out of range")
    return d


def run_price_import(job_id, csv_text):
    """PC-8: columns sku, cost, price, minimum, maximum and optionally channel (a channel ID; empty = every channel the
    SKU is listed on)."""
    def build(job):
        rows = list(csv.DictReader(io.StringIO(csv_text)))
        if not rows or "sku" not in {(c or "").strip().lower() for c in rows[0]}:
            raise ValueError("The file needs a header row with a 'sku' column.")
        items = []
        for n, row in enumerate(rows, start=2):
            r = {(k or "").strip().lower(): v for k, v in row.items() if isinstance(v, str)}
            items.append((f"row {n}: {r.get('sku', '').strip()}", lambda r=r: _import_row(job, r)))
        return items
    return run_items(job_id, build)


@transaction.atomic
def _import_row(job, r):
    ws = job.workspace
    sku = r.get("sku", "").strip()
    variant = Variant.objects.filter(workspace=ws, sku=sku).first()
    if variant is None:
        raise ValueError(f"No product with SKU '{sku}'.")
    cost, price, lo, hi = (_num(r.get(k), k) for k in ("cost", "price", "minimum", "maximum"))
    if lo is not None and hi is not None and lo > hi:
        raise ValueError("minimum is higher than maximum")
    if lo is None and hi is None and cost is None and price is None:
        raise ValueError("Nothing to change in this row.")
    if cost is not None:
        variant.cost = cost
    if price is not None:
        variant.price = price
    variant.save(update_fields=["cost", "price"])
    if lo is None and hi is None:
        return "Saved"
    channel = (r.get("channel") or r.get("channel_account") or "").strip()
    accounts = ChannelAccount.objects.filter(workspace=ws)
    if channel:
        if not channel.isdigit():
            raise ValueError("channel must be a channel ID.")
        accounts = accounts.filter(pk=int(channel))
    else:
        accounts = accounts.filter(pk__in=ListingVariant.objects.filter(variant=variant).values("listing__channel_account"))
    accounts = list(accounts)
    if not accounts:
        raise ValueError("This SKU is not listed on any channel yet, so there is nowhere to set minimum and maximum.")
    for acct in accounts:
        rule, _ = PriceRule.objects.get_or_create(workspace=ws, channel_account=acct, variant=variant)
        if lo is not None:
            rule.minimum = lo
        if hi is not None:
            rule.maximum = hi
        rule.save()
    return f"Saved, limits set on {len(accounts)} channel(s)"
