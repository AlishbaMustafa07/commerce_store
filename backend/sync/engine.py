from django.db import IntegrityError, transaction

from .models import SyncJob

STOCK_TYPES = {"update_stock"}  # these use the higher-priority queue


def enqueue(account, job_type, key, payload=None):
    """Creates one SyncJob per key and starts it after the surrounding transaction commits.
    Calling it again with the same key returns the existing job and starts nothing."""
    try:
        with transaction.atomic():
            job, created = SyncJob.objects.get_or_create(
                idempotency_key=key,
                defaults={"channel_account": account, "type": job_type, "payload": payload or {}},
            )
    except IntegrityError:
        job, created = SyncJob.objects.get(idempotency_key=key), False
    if created:
        from .tasks import run_sync_job
        queue = "stock" if job_type in STOCK_TYPES else "content"
        transaction.on_commit(lambda: run_sync_job.apply_async(args=[job.pk], queue=queue))
    return job, created
