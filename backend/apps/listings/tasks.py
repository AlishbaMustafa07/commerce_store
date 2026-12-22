from celery import shared_task

from apps.catalog.itemjobs import run_items

from .actions import ACTIONS
from .models import Listing


def _label(listing, pk):
    return f"#{pk} {(listing.content.get('title') or listing.product.title)[:60]} ({listing.channel_account.channel})" if listing else f"#{pk}"


@shared_task
def bulk_task(job_id, action, ids):
    """LI-8: one result per listing. A listing that fails never stops the others."""
    def build(job):
        found = {l.pk: l for l in Listing.objects.filter(workspace=job.workspace, pk__in=ids)
                 .select_related("channel_account", "product").prefetch_related("variants")}
        items = []
        for pk in ids:
            listing = found.get(pk)

            def one(listing=listing):
                if listing is None:
                    raise ValueError("Listing not found.")
                listing.refresh_from_db()
                message = ACTIONS[action](listing)
                return message or {"publish": "Sent to be published", "relist": "Sent to be relisted", "end": "Sent to be ended"}[action]
            items.append((_label(listing, pk), one))
        return items
    run_items(job_id, build)


@shared_task
def transfer_task(job_id, pairs, target_id, publish):
    """LI-7: create the copies, one result per product."""
    from apps.catalog.models import Product
    from apps.channels.models import ChannelAccount

    from .transfer import transfer_item

    def build(job):
        target = ChannelAccount.objects.get(pk=target_id, workspace=job.workspace)
        items = []
        for product_id, source_id in pairs:
            product = Product.objects.filter(workspace=job.workspace, pk=product_id).prefetch_related("variants").first()
            source = Listing.objects.filter(workspace=job.workspace, pk=source_id).prefetch_related("variants").first() if source_id else None
            label = f"#{product_id} {product.title[:60]}" if product else f"#{product_id}"

            def one(product=product, source=source):
                if product is None:
                    raise ValueError("Product not found.")
                return transfer_item(product, source, target, job.workspace, publish)
            items.append((label, one))
        return items
    run_items(job_id, build)
