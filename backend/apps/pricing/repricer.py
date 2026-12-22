"""PC-4 to PC-6: the repricing decision. A plain function so it can be tested without any channel."""
from decimal import Decimal

from .services import CENT, money

# Amazon's own seller ID on amazon.com. Sellers can list other IDs themselves in "ignore sellers".
AMAZON_SELLER_IDS = {"ATVPDKIKX0DER"}
MIN_CHANGE = Decimal("0.01")


def decide(*, current, minimum, maximum, step, offers, my_shipping=Decimal("0"), ignore_sellers=(), ignore_amazon=False):
    """offers: [{seller_id, landed (price + shipping), mine, buy_box}].
    Returns (new_price or None, reason). Never returns a price below `minimum`, and returns None without one."""
    if minimum is None:
        return None, "No minimum price is set, so the repricer does not change this price."
    current, step = Decimal(current), max(Decimal(step), CENT)
    ignored = set(ignore_sellers) | (AMAZON_SELLER_IDS if ignore_amazon else set())
    mine = next((o for o in offers if o.get("mine")), None)
    rivals = [o for o in offers if not o.get("mine") and o.get("seller_id") not in ignored]
    lowest = min((Decimal(o["landed"]) for o in rivals), default=None)
    holding = bool(mine and mine.get("buy_box"))

    if lowest is None:
        target, reason = (current + step, "No competing offers: raising a small step.")
    elif holding:
        # PC-5: raise in small steps, but not above the best rival, so the Buy Box is kept.
        target, reason = min(current + step, lowest - my_shipping), "Holding the Buy Box: raising a small step."
    else:
        target, reason = lowest - my_shipping - step, f"Lowest competing price is {money(lowest)}: going one step under."

    if maximum is not None:
        target = min(target, maximum)
    target = money(max(target, minimum))  # the floor is applied last, so nothing can get under it
    if abs(target - current) < MIN_CHANGE:
        return None, "Price is already right."
    if target < current and holding:
        return None, "Holding the Buy Box: no need to lower the price."
    return target, reason
