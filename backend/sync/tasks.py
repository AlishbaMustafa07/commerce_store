from celery import shared_task

from connectors import get_connector

MAX_RETRIES = 6


@shared_task(bind=True, max_retries=MAX_RETRIES + 1)
def run_sync_job(self, job_id):
    from apps.channels.models import ConnectionStatus
    from .models import SyncJob

    job = SyncJob.objects.select_related("channel_account").get(pk=job_id)
    if job.status in (SyncJob.Status.DONE, SyncJob.Status.SKIPPED, SyncJob.Status.FAILED):
        return  # repeated delivery
    account = job.channel_account
    if account.status == ConnectionStatus.DISCONNECTED:  # AC-6: a disconnected channel stops syncing
        job.status = SyncJob.Status.SKIPPED
        job.save(update_fields=["status", "updated_at"])
        return
    job.status = SyncJob.Status.RUNNING
    job.attempts += 1
    job.save(update_fields=["status", "attempts", "updated_at"])
    try:
        getattr(get_connector(account.channel)(account), job.type)(**job.payload)
    except Exception as exc:  # noqa: BLE001
        job.last_error = f"{type(exc).__name__}: {exc}"[:2000]
        if job.attempts > MAX_RETRIES:
            job.status = SyncJob.Status.FAILED  # after the last retry the user gets an alert (notifications, later)
            job.save(update_fields=["status", "last_error", "updated_at"])
            return
        job.status = SyncJob.Status.RETRYING
        job.save(update_fields=["status", "last_error", "updated_at"])
        raise self.retry(exc=exc, countdown=min(30 * 2 ** (job.attempts - 1), 1800))  # increasing waits
    job.status = SyncJob.Status.DONE
    job.last_error = ""
    job.save(update_fields=["status", "last_error", "updated_at"])


@shared_task
def check_orders(): ...
@shared_task
def renew_tokens(): ...
@shared_task
def compare_stock(): ...
@shared_task
def publish_scheduled(): ...
