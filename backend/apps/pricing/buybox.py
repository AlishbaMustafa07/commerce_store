"""Buy Box monitor (Amazon): is each of our offers winning the Buy Box, and when did we lose it?"""
import logging
from decimal import Decimal

from django.utils import timezone

from apps.notifications.services import notify
from connectors import get_connector
from connectors.http import ChannelAuthError, ChannelError, RateLimited

from .models import BuyBoxState

log = logging.getLogger(__name__)
PER_RUN = 40  # items per account per round: the pricing service allows only a few requests a second


def summarise(offers):
    """(state, my_landed, box_landed, lowest_landed) from the connector's offer list."""
    if not offers:
        return None
    mine = next((o for o in offers if o["mine"]), None)
    box = next((o for o in offers if o["buy_box"]), None)
    lowest = min(Decimal(o["landed"]) for o in offers)
    state = BuyBoxState.State.NONE if box is None else (BuyBoxState.State.WON if box["mine"] else BuyBoxState.State.LOST)
    return state, (Decimal(mine["landed"]) if mine else None), (Decimal(box["landed"]) if box else None), lowest


def record(lv, offers, now=None):
    """Saves the latest state for one offer and raises an alert when it has just been lost."""
    s = summarise(offers)
    if s is None:
        return None
    state, mine, box, lowest = s
    now = now or timezone.now()
    row = BuyBoxState.objects.filter(listing_variant=lv).first()
    was_won = row is not None and row.state == BuyBoxState.State.WON
    lost_since = None if state == BuyBoxState.State.WON else (row.lost_since if row and row.lost_since else now)
    row, _ = BuyBoxState.objects.update_or_create(
        listing_variant=lv, defaults={"workspace": lv.listing.workspace, "state": state, "my_price": mine, "box_price": box,
                                      "lowest_price": lowest, "offers": len(offers), "checked_at": now, "lost_since": lost_since})
    if was_won and state == BuyBoxState.State.LOST:
        gap = f" The winning price is {box}, yours is {mine}." if box is not None and mine is not None else ""
        notify(lv.listing.workspace, "buybox_lost", f"You lost the Buy Box on {lv.channel_sku or lv.variant.sku}.{gap}", dedupe_key=f"buybox:{lv.pk}")
    return row


def check_account(account, limit=PER_RUN):
    """Checks the items that have waited longest. Returns how many were checked."""
    from apps.listings.models import ListingStatus, ListingVariant
    lvs = (ListingVariant.objects.filter(listing__channel_account=account, listing__status=ListingStatus.LIVE)
           .select_related("variant", "listing__workspace").order_by("buybox__checked_at", "pk")[:limit])  # never-checked items come first
    connector = get_connector(account.channel)(account)
    done = 0
    for lv in lvs:
        try:
            record(lv, connector.competitive_offers(lv.pk))
            done += 1
        except RateLimited:
            break
        except ChannelAuthError:
            break
        except (ChannelError, ValueError):
            log.exception("Buy Box check failed for listing variant %s", lv.pk)
    return done
