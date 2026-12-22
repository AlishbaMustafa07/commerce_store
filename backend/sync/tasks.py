from celery import shared_task
from django.db import transaction

from connectors import get_connector


@shared_task(bind=True, autoretry_for=(Exception,), retry_backoff=True, retry_backoff_max=900, max_retries=6)
def update_stock_task(self, account_id: int, listing_variant_id: int, quantity: int):
    """High-priority queue. Retries with increasing waits."""
    from apps.channels.models import ChannelAccount

    account = ChannelAccount.objects.get(pk=account_id)
    get_connector(account.channel)(account).update_stock(listing_variant_id, quantity)


def enqueue_stock_update(account_id, listing_variant_id, quantity):
    # Jobs start only after the transaction commits.
    transaction.on_commit(lambda: update_stock_task.delay(account_id, listing_variant_id, quantity))


@shared_task
def check_orders(): ...
@shared_task
def renew_tokens(): ...
@shared_task
def compare_stock(): ...
@shared_task
def publish_scheduled(): ...
