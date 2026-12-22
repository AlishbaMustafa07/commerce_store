from celery import shared_task

from .importer import run_import


@shared_task
def import_csv_task(job_id):
    run_import(job_id)
