"""The things you can do to one listing. Used by the single-listing buttons and by bulk actions, so both behave the same."""
import secrets

from rest_framework.exceptions import ValidationError

from apps.channels.models import ConnectionStatus
from sync.engine import enqueue

from .models import ListingStatus
from .validation import local_problems


def _ready_account(listing):
    if listing.channel_account.status != ConnectionStatus.CONNECTED:
        raise ValidationError("Reconnect this channel first.")


def start_publish(listing):
    """Publish a draft or errored listing, or relist an ended one. The work runs in the background."""
    _ready_account(listing)
    if listing.status in (ListingStatus.PUBLISHING, ListingStatus.LIVE):
        raise ValidationError("This listing is already live or being published.")
    problems = local_problems(listing)
    if problems:
        raise ValidationError({"problems": problems})
    listing.status, listing.errors = ListingStatus.PUBLISHING, []
    listing.save(update_fields=["status", "errors"])
    enqueue(listing.channel_account, "publish", f"publish:{listing.pk}:{secrets.token_hex(4)}", {"listing_id": listing.pk})


def start_relist(listing):
    if listing.status != ListingStatus.ENDED:
        raise ValidationError("Only an ended listing can be relisted.")
    start_publish(listing)


def start_end(listing):
    _ready_account(listing)
    if listing.status != ListingStatus.LIVE:
        raise ValidationError("Only a live listing can be ended.")
    enqueue(listing.channel_account, "end_listing", f"end:{listing.pk}:{secrets.token_hex(4)}", {"listing_id": listing.pk})


def push_update(listing):
    """Send the current prices and stock counts of a live listing to the channel again."""
    _ready_account(listing)
    if listing.status not in (ListingStatus.LIVE, ListingStatus.IN_REVIEW):
        raise ValidationError("Only a live listing can be updated.")
    sent = 0
    token = secrets.token_hex(4)
    for lv in listing.variants.all():
        if not lv.external_id:
            continue
        if lv.price is not None:
            enqueue(listing.channel_account, "update_price", f"bulk-price:{lv.pk}:{token}", {"listing_variant_id": lv.pk})
        enqueue(listing.channel_account, "update_stock", f"bulk-stock:{lv.pk}:{token}", {"listing_variant_id": lv.pk})
        sent += 1
    if not sent:
        raise ValidationError("None of this listing's variants are on the channel yet.")
    return f"Price and stock sent for {sent} variant(s)"


ACTIONS = {"publish": start_publish, "relist": start_relist, "end": start_end, "update": push_update}
