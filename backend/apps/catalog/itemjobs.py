"""Long jobs that do many small things (bulk publish, price rules, transfers). Each item gets its own result,
so one failure never stops the rest, and jobs/{id} shows what happened to every item."""
import logging

from django.utils import timezone

from .models import ImportJob

log = logging.getLogger(__name__)


def new_job(workspace, user, kind):
    return ImportJob.objects.create(workspace=workspace, created_by=user, kind=kind)


def describe(exc):
    detail = getattr(exc, "detail", None)
    if detail is not None:
        if isinstance(detail, dict):
            return "; ".join(f"{k}: {' '.join(map(str, v)) if isinstance(v, list) else v}" for k, v in detail.items())
        if isinstance(detail, list):
            return " ".join(map(str, detail))
        return str(detail)
    return str(exc) or type(exc).__name__


def run_items(job_id, build):
    """build(job) returns [(label, fn)]. fn() does one item and may return a short message; an exception marks only
    that item as failed. A repeated task never runs the job twice."""
    job = ImportJob.objects.select_related("workspace", "created_by").get(pk=job_id)
    if job.status != ImportJob.Status.PENDING:
        return job
    job.status = ImportJob.Status.RUNNING
    job.save(update_fields=["status"])
    try:
        items = build(job)
        job.total = len(items)
        results = []
        for label, fn in items:
            try:
                message = fn()
                job.succeeded += 1
                results.append({"item": label, "status": "ok", "message": message or ""})
            except Exception as exc:  # noqa: BLE001 - reported for this item only
                job.failed += 1
                results.append({"item": label, "status": "error", "message": describe(exc)})
                if not hasattr(exc, "detail") and not isinstance(exc, (ValueError, LookupError)):
                    log.exception("Item %s of job %s failed", label, job.pk)
            job.processed += 1
            if job.processed % 50 == 0:
                job.results = results
                job.save(update_fields=["processed", "succeeded", "failed", "results"])
        job.results = results
        job.status = ImportJob.Status.DONE
    except Exception as exc:  # noqa: BLE001
        log.exception("Job %s failed", job.pk)
        job.status = ImportJob.Status.FAILED
        job.error = describe(exc)
    job.file_content = ""
    job.finished_at = timezone.now()
    job.save()
    return job
