from decimal import ROUND_HALF_UP, Decimal

from django.db import transaction

from apps.listings.models import ListingStatus
from apps.workspaces.models import Role

from .models import Adjustment, PriceChange, PriceRule, PriceSource, RepricerSetting, Rounding

CENT = Decimal("0.01")
OVERRIDE_ROLES = {Role.OWNER, Role.ADMIN}


class PriceBelowMinimum(ValueError):
    def __init__(self, price, minimum):
        super().__init__(f"{price} is below the minimum price of {minimum}.")
        self.price, self.minimum = price, minimum


def money(value):
    return Decimal(value).quantize(CENT, rounding=ROUND_HALF_UP)


def apply_rounding(price, rounding):
    if rounding == Rounding.WHOLE:
        return money(price.quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    if rounding in (Rounding.NINETY_NINE, Rounding.NINETY_FIVE):
        ending = Decimal("0.99") if rounding == Rounding.NINETY_NINE else Decimal("0.95")
        whole = price.quantize(Decimal("1"), rounding="ROUND_FLOOR")
        # the nearest price that ends in .99 (or .95): just above or just below
        return money(min((whole + ending, whole - 1 + ending), key=lambda c: abs(c - price)))
    return money(price)


def rule_price(rule, base):
    """PC-1: the channel price for a master price."""
    base = Decimal(base)
    if rule.adjustment == Adjustment.FIXED:
        price = base + rule.adjustment_value
    elif rule.adjustment == Adjustment.PERCENT:
        price = base * (1 + rule.adjustment_value / 100)
    else:
        price = base
    return apply_rounding(max(price, CENT), rule.rounding)


def minimum_price(rule, variant):
    """PC-2: the higher of the explicit minimum and the price that covers cost, fees and target margin."""
    if rule is None:
        return None
    candidates = []
    if rule.minimum is not None:
        candidates.append(rule.minimum)
    if variant.cost is not None:
        keep = 1 - (rule.fee_percent + rule.target_margin) / 100
        if keep > 0 and (rule.fee_percent or rule.target_margin or rule.fixed_fee):
            candidates.append(money((variant.cost + rule.fixed_fee) / keep))
    return max(candidates) if candidates else None


def rule_for(account, variant):
    """A rule for this exact variant wins over the channel's default rule."""
    return (PriceRule.objects.filter(channel_account=account, variant=variant).first()
            or PriceRule.objects.filter(channel_account=account, variant__isnull=True).first())


def check_minimum(account, variant, price, can_override=False):
    """PC-3. Returns the source to log: 'override' when an Owner or Admin went below the minimum on purpose."""
    minimum = minimum_price(rule_for(account, variant), variant)
    if minimum is not None and Decimal(price) < minimum:
        if not can_override:
            raise PriceBelowMinimum(money(price), minimum)
        return PriceSource.OVERRIDE
    return None


def can_override(membership):
    return bool(membership) and membership.role in OVERRIDE_ROLES


def set_price(lv, new_price, *, user=None, reason="", source=PriceSource.MANUAL, override=False, push=None):
    """Changes one channel price: checks the minimum, logs the change and sends it to live listings.
    Returns the PriceChange, or None when the price is already that."""
    new_price = money(new_price)
    account, variant = lv.listing.channel_account, lv.variant
    if source == PriceSource.REPRICER:
        override = False  # the repricer never goes below the minimum, whatever else is set
    below = check_minimum(account, variant, new_price, can_override=override)
    if below:
        source = below
    old_price = money(lv.price) if lv.price is not None else None
    if old_price == new_price:
        return None
    with transaction.atomic():
        change = PriceChange.objects.create(
            workspace=lv.listing.workspace, channel_account=account, variant=variant, listing_variant=lv,
            old_price=old_price, new_price=new_price, source=source, reason=reason[:300], user=user)
        type(lv).objects.filter(pk=lv.pk).update(price=new_price)
        lv.price = new_price
        if push is None:
            push = lv.listing.status in (ListingStatus.LIVE, ListingStatus.IN_REVIEW) and bool(lv.external_id)
        if push:
            from sync.engine import enqueue
            enqueue(account, "update_price", f"price:{lv.pk}:{change.pk}", {"listing_variant_id": lv.pk})
    return change


def repricer_paused(workspace):
    return RepricerSetting.objects.filter(workspace=workspace, paused=True).exists()
