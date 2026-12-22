from celery import shared_task

from . import services


@shared_task
def run_billing():
    return services.run_billing()


@shared_task
def purge_expired():
    return services.purge_expired()
