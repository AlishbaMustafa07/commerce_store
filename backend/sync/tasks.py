import time

from celery import shared_task
from django.utils import timezone

from connectors import IMPLEMENTED, get_connector
from connectors.http import ChannelAuthError, ChannelError, RateLimited

MAX_RETRIES = 6


@shared_task(bind=True, max_retries=MAX_RETRIES + 1)
def run_sync_job(self, job_id):
    from apps.channels.models import ConnectionStatus
    from apps.notifications.services import notify
    from . import handlers
    from .models import SyncJob

    job = SyncJob.objects.select_related("channel_account__workspace").get(pk=job_id)
    if job.status in (SyncJob.Status.DONE, SyncJob.Status.SKIPPED, SyncJob.Status.FAILED):
        return  # repeated delivery
    account = job.channel_account
    if account.status == ConnectionStatus.DISCONNECTED:  # AC-6: a disconnected channel stops syncing
        job.status = SyncJob.Status.SKIPPED
        job.save(update_fields=["status", "updated_at"])
        return
    try:
        kwargs = handlers.prepare(job)
    except RateLimited as exc:  # wait without using up this job's retries
        handlers.limit_reached(job)
        job.status = SyncJob.Status.RETRYING
        job.save(update_fields=["status", "updated_at"])
        run_sync_job.apply_async(args=[job.pk], countdown=min(exc.retry_after, 3600), queue="stock")
        return
    if kwargs is None:
        job.status = SyncJob.Status.SKIPPED
        job.save(update_fields=["status", "updated_at"])
        return
    job.status = SyncJob.Status.RUNNING
    job.attempts += 1
    job.save(update_fields=["status", "attempts", "updated_at"])
    try:
        result = getattr(get_connector(account.channel)(account), job.type)(**kwargs)
    except ChannelAuthError as exc:  # AC-5: the owner is told a reconnect is needed
        account.status = ConnectionStatus.NEEDS_ATTENTION
        account.last_error = str(exc)
        account.save(update_fields=["status", "last_error"])
        _give_up(job, str(exc), handlers, alert=False)  # the reconnect alert below is enough
        notify(account.workspace, "reconnect_needed",
               f"{account.name or account.channel} needs to be reconnected. {exc}", dedupe_key=f"reconnect:{account.pk}")
        return
    except Exception as exc:  # noqa: BLE001
        job.last_error = f"{type(exc).__name__}: {exc}"[:2000]
        message = str(exc)
        if not getattr(exc, "retryable", True) or job.attempts > MAX_RETRIES:
            account.last_error = message[:500]
            account.save(update_fields=["last_error"])
            _give_up(job, message, handlers)
            return
        job.status = SyncJob.Status.RETRYING
        job.save(update_fields=["status", "last_error", "updated_at"])
        wait = exc.retry_after if isinstance(exc, RateLimited) else min(30 * 2 ** (job.attempts - 1), 1800)
        raise self.retry(exc=exc, countdown=wait)  # increasing waits
    handlers.finish(job, result)
    job.status = SyncJob.Status.DONE
    job.last_error = ""
    job.save(update_fields=["status", "last_error", "updated_at"])
    account.last_sync = timezone.now()
    account.last_error = ""
    if account.status == ConnectionStatus.NEEDS_ATTENTION:
        account.status = ConnectionStatus.CONNECTED
    account.save(update_fields=["last_sync", "last_error", "status"])


def _give_up(job, message, handlers, alert=True):
    from .models import SyncJob
    job.status = SyncJob.Status.FAILED
    job.last_error = job.last_error or message[:2000]
    job.save(update_fields=["status", "last_error", "updated_at"])
    handlers.failed(job, message, alert)


@shared_task
def check_orders():
    """Scheduled safety net next to webhooks: ask every connected store for new or changed orders."""
    from apps.channels.models import ChannelAccount, ConnectionStatus
    from .engine import enqueue

    bucket = int(time.time() // 120)
    for a in ChannelAccount.objects.filter(status=ConnectionStatus.CONNECTED, channel__in=IMPLEMENTED):
        enqueue(a, "import_orders", f"orders:{a.pk}:{bucket}")


@shared_task
def renew_tokens():
    """eBay access tokens last two hours and are renewed when used. This renews quiet accounts too, and warns the
    seller before the 18-month refresh token runs out (it cannot be renewed; they must approve access again)."""
    import time
    from apps.channels.models import ChannelAccount, ConnectionStatus
    from apps.notifications.services import notify

    for a in ChannelAccount.objects.filter(channel="ebay", status=ConnectionStatus.CONNECTED).select_related("workspace"):
        try:
            get_connector("ebay")(a).access_token()
            left = a.get_credentials().get("refresh_expires_at", 0) - time.time()
            if 0 < left < 30 * 86400:
                notify(a.workspace, "reconnect_soon", f"{a.name or 'Your eBay account'} needs to be reconnected within {int(left // 86400)} days.",
                       dedupe_key=f"ebay-reconnect-soon:{a.pk}")
        except ChannelAuthError as exc:
            a.status, a.last_error = ConnectionStatus.NEEDS_ATTENTION, str(exc)
            a.save(update_fields=["status", "last_error"])
            notify(a.workspace, "reconnect_needed", f"{a.name or a.channel} needs to be reconnected. {exc}", dedupe_key=f"reconnect:{a.pk}")
        except ChannelError:
            continue  # eBay is busy; the next run tries again
@shared_task
def check_amazon_listings():
    """Amazon reviews new listings after accepting them. Ask every few minutes whether they are buyable yet."""
    from apps.channels.models import ConnectionStatus
    from apps.listings.models import Listing, ListingStatus
    from .engine import enqueue

    bucket = int(time.time() // 300)
    for listing in Listing.objects.filter(status=ListingStatus.IN_REVIEW, channel_account__channel__in=["amazon", "bestbuy"],
                                          channel_account__status=ConnectionStatus.CONNECTED).select_related("channel_account"):
        enqueue(listing.channel_account, "check_listing", f"check:{listing.pk}:{bucket}", {"listing_id": listing.pk})


@shared_task
def check_bestbuy_imports():
    """Best Buy checks price and stock changes after accepting them. Tell the seller if it refused any."""
    from datetime import timedelta
    from django.utils.dateparse import parse_datetime
    from apps.channels.models import ChannelAccount, ConnectionStatus
    from apps.notifications.services import notify

    for a in ChannelAccount.objects.filter(channel="bestbuy", status=ConnectionStatus.CONNECTED).select_related("workspace"):
        keep = []
        for item in a.settings.get("pending_imports") or []:
            try:
                result = get_connector("bestbuy")(a).import_result(item["id"])
            except ChannelError:
                result = {"state": "pending"}
            old = (parse_datetime(item["at"]) or timezone.now()) < timezone.now() - timedelta(days=2)
            if result["state"] == "pending" and not old:
                keep.append(item)
            elif result["state"] == "error":
                notify(a.workspace, "sync_failed", f"Best Buy refused an update to {a.name or 'your offers'}: {'; '.join(result['errors'])[:300]}",
                       dedupe_key=f"bestbuy-import:{a.pk}:{item['id']}")
        if keep != (a.settings.get("pending_imports") or []):
            fresh = ChannelAccount.objects.get(pk=a.pk)
            fresh.settings["pending_imports"] = [i for i in keep] + [i for i in fresh.settings.get("pending_imports", []) if i not in (a.settings.get("pending_imports") or [])]
            fresh.save(update_fields=["settings"])


@shared_task
def compare_stock(): ...
RELIST_EVERY = 3600  # seconds: a listing the channel keeps ending is not put back more than once an hour


@shared_task
def publish_scheduled():
    """Publishes listings whose time has come, and relists ended ones that asked for it while there is stock."""
    from datetime import timedelta
    from rest_framework.exceptions import ValidationError
    from apps.channels.models import ConnectionStatus
    from apps.listings import actions
    from apps.listings.models import Listing, ListingStatus
    from apps.notifications.services import notify
    from apps.stock.models import StockLevel

    now = timezone.now()
    startable = (ListingStatus.DRAFT, ListingStatus.ERROR, ListingStatus.ENDED)

    def title(l):
        return (l.content or {}).get("title") or l.product.title

    for l in Listing.objects.filter(publish_at__lte=now, status__in=startable).select_related("channel_account", "product", "workspace"):
        Listing.objects.filter(pk=l.pk).update(publish_at=None)  # claim it first so two workers never publish it twice
        try:
            actions.start_publish(l)
        except ValidationError as exc:
            Listing.objects.filter(pk=l.pk).update(status=ListingStatus.ERROR, errors=[str(exc.detail)])
            notify(l.workspace, "scheduled_failed", f"'{title(l)}' could not go live at its scheduled time: {exc.detail}", dedupe_key=f"scheduled:{l.pk}")
    # A scheduled time that passed while the listing was already live is simply forgotten.
    Listing.objects.filter(publish_at__lte=now).exclude(status__in=startable).update(publish_at=None)

    cutoff = now - timedelta(seconds=RELIST_EVERY)
    ended = Listing.objects.filter(auto_relist=True, status=ListingStatus.ENDED, channel_account__status=ConnectionStatus.CONNECTED)
    for l in ended.select_related("channel_account", "product", "workspace"):
        if l.last_auto_relist and l.last_auto_relist > cutoff:
            continue
        ids = list(l.variants.values_list("variant_id", flat=True))
        if not any(s.available > 0 for s in StockLevel.objects.filter(variant_id__in=ids)):
            continue  # nothing to sell
        Listing.objects.filter(pk=l.pk).update(last_auto_relist=now)
        try:
            actions.start_publish(l)
        except ValidationError as exc:
            notify(l.workspace, "relist_failed", f"'{title(l)}' ended and could not be relisted: {exc.detail}", dedupe_key=f"relist:{l.pk}")


@shared_task
def check_stale_approvals():
    """AG-5: tell the workspace when a change has waited for approval longer than 48 hours."""
    from datetime import timedelta
    from django.conf import settings
    from apps.listings.models import Approval
    from apps.notifications.services import notify

    cutoff = timezone.now() - timedelta(hours=settings.APPROVAL_ALERT_HOURS)
    for a in Approval.objects.filter(status=Approval.Status.PENDING, requested_at__lte=cutoff).select_related("workspace", "listing__product"):
        title = (a.listing.content or {}).get("title") or a.listing.product.title
        notify(a.workspace, "approval_waiting", f"A change to '{title}' has been waiting for approval for more than {settings.APPROVAL_ALERT_HOURS} hours.",
               dedupe_key=f"approval-stale:{a.pk}")
