import logging
from datetime import timedelta
from decimal import Decimal

from celery import shared_task
from django.utils import timezone

from connectors import get_connector
from connectors.http import ChannelAuthError, ChannelError, RateLimited

log = logging.getLogger(__name__)
COOLDOWN = timedelta(minutes=9)  # the same SKU is not repriced more often than this


@shared_task
def apply_rule_task(job_id, rule_id):
    from .jobs import run_apply_rule
    run_apply_rule(job_id, rule_id)


@shared_task
def price_import_task(job_id, csv_text):
    from .jobs import run_price_import
    run_price_import(job_id, csv_text)


def reprice_account(account):
    """Returns {"changed": n, "checked": n}. One bad item never stops the rest; a rate limit stops the account for now."""
    from apps.listings.models import ListingStatus, ListingVariant
    from .models import PriceChange, PriceSource
    from .repricer import decide
    from .services import minimum_price, repricer_paused, rule_for, set_price

    stats = {"changed": 0, "checked": 0}
    if repricer_paused(account.workspace):
        return stats
    connector = get_connector(account.channel)(account)
    lvs = ListingVariant.objects.filter(listing__channel_account=account, listing__status=ListingStatus.LIVE,
                                        price__isnull=False).select_related("variant", "listing__channel_account", "listing__workspace")
    for lv in lvs:
        rule = rule_for(account, lv.variant)
        if rule is None or not rule.repricer_enabled:
            continue
        if PriceChange.objects.filter(listing_variant=lv, source=PriceSource.REPRICER, created_at__gte=timezone.now() - COOLDOWN).exists():
            continue
        stats["checked"] += 1
        try:
            offers = connector.competitive_offers(lv.pk)
            mine = next((o for o in offers if o["mine"]), None)
            new, reason = decide(
                current=lv.price, minimum=minimum_price(rule, lv.variant), maximum=rule.maximum, step=rule.repricer_step,
                offers=offers, my_shipping=Decimal(mine["shipping"]) if mine else Decimal("0"),
                ignore_sellers=rule.ignore_sellers, ignore_amazon=rule.ignore_amazon)
            if new is not None and set_price(lv, new, source=PriceSource.REPRICER, reason=reason):
                stats["changed"] += 1
        except RateLimited:
            log.warning("Amazon asked to slow down for account %s; repricing resumes next round", account.pk)
            break
        except ChannelAuthError:
            break  # the usual sync jobs tell the owner to reconnect
        except (ChannelError, ValueError):
            log.exception("Could not reprice listing variant %s", lv.pk)
    return stats


@shared_task
def reprice_amazon():
    from apps.channels.models import ChannelAccount, ConnectionStatus
    for account in ChannelAccount.objects.filter(channel="amazon", status=ConnectionStatus.CONNECTED).select_related("workspace"):
        reprice_account(account)


@shared_task
def check_buybox():
    from apps.channels.models import ChannelAccount, ConnectionStatus
    from .buybox import check_account
    for account in ChannelAccount.objects.filter(channel="amazon", status=ConnectionStatus.CONNECTED).select_related("workspace"):
        check_account(account)
