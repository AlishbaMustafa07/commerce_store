import pytest

from apps.channels.models import ConnectionStatus
from apps.notifications.models import Notification
from apps.stock.services import adjust_stock
from connectors.http import ChannelAuthError, ChannelRequestError
from sync import engine
from sync.models import SyncJob
from sync.tasks import run_sync_job


class Generic:
    """Connector with a custom method, to test the engine without any channel logic."""
    calls = []
    boom = None

    def __init__(self, account): ...

    def custom(self, **kw):
        if Generic.boom:
            raise Generic.boom
        Generic.calls.append(kw)


@pytest.fixture
def account(auth_client, make_account):
    _, ws = auth_client()
    return make_account(ws, "shopify")


@pytest.fixture(autouse=True)
def generic(monkeypatch):
    Generic.calls, Generic.boom = [], None
    monkeypatch.setattr("sync.tasks.get_connector", lambda channel: Generic)


@pytest.mark.django_db(transaction=True)
def test_same_key_creates_one_job_and_runs_once(account):
    j1, c1 = engine.enqueue(account, "custom", "k:1", {"x": 1})
    j2, c2 = engine.enqueue(account, "custom", "k:1", {"x": 1})
    assert c1 and not c2 and j1.pk == j2.pk
    assert SyncJob.objects.count() == 1 and Generic.calls == [{"x": 1}]
    assert SyncJob.objects.get().status == "done"
    run_sync_job.apply(args=[j1.pk])  # repeated delivery does nothing
    assert len(Generic.calls) == 1


@pytest.mark.django_db
def test_stock_jobs_use_the_priority_queue(account, monkeypatch):
    seen = []
    monkeypatch.setattr("sync.tasks.run_sync_job.apply_async", lambda args, queue: seen.append(queue))
    engine.enqueue(account, "update_stock", "a", {"listing_variant_id": 1})
    engine.enqueue(account, "import_products", "b")
    assert seen == ["stock", "content"]


@pytest.mark.django_db
def test_disconnected_channel_is_skipped(account):
    account.status = ConnectionStatus.DISCONNECTED
    account.save()
    job = SyncJob.objects.create(channel_account=account, type="custom", idempotency_key="k")
    run_sync_job.apply(args=[job.pk])
    job.refresh_from_db()
    assert job.status == "skipped" and not Generic.calls


@pytest.mark.django_db
def test_failure_retries_then_fails_and_alerts_once(account):
    Generic.boom = RuntimeError("channel down")
    job = SyncJob.objects.create(channel_account=account, type="custom", idempotency_key="k2")
    with pytest.raises(RuntimeError):  # called directly, Celery re-raises instead of rescheduling
        run_sync_job.run(job.pk)
    job.refresh_from_db()
    assert job.status == "retrying" and job.attempts == 1 and "channel down" in job.last_error
    assert Notification.objects.count() == 0  # no alert while retries remain
    job.attempts = 6
    job.save()
    run_sync_job.run(job.pk)
    job.refresh_from_db()
    assert job.status == "failed"
    assert Notification.objects.get().kind == "sync_failed"


@pytest.mark.django_db
def test_request_errors_are_not_retried(account):
    Generic.boom = ChannelRequestError("bad data")
    job = SyncJob.objects.create(channel_account=account, type="custom", idempotency_key="k3")
    run_sync_job.run(job.pk)
    job.refresh_from_db()
    assert job.status == "failed" and job.attempts == 1


@pytest.mark.django_db
def test_lost_access_marks_account_and_alerts_owner(account):
    Generic.boom = ChannelAuthError("The channel rejected our access. Please reconnect.")
    job = SyncJob.objects.create(channel_account=account, type="custom", idempotency_key="k4")
    run_sync_job.run(job.pk)
    account.refresh_from_db()
    assert account.status == ConnectionStatus.NEEDS_ATTENTION
    n = Notification.objects.get()
    assert n.kind == "reconnect_needed"
    # a second failure joins the same alert (NO-2)
    job2 = SyncJob.objects.create(channel_account=account, type="custom", idempotency_key="k5")
    account.status = ConnectionStatus.CONNECTED
    account.save()
    run_sync_job.run(job2.pk)
    assert Notification.objects.count() == 1 and Notification.objects.get().count == 2


@pytest.mark.django_db
def test_stock_job_sends_the_newest_count(auth_client, make_account, link, fake):
    c, ws = auth_client()
    a = make_account(ws, "woocommerce", buffer=2)
    lv = link(ws, a, "S1", on_hand=10)
    job = SyncJob.objects.create(channel_account=a, type="update_stock", idempotency_key="s1",
                                 payload={"listing_variant_id": lv.pk})
    adjust_stock(lv.variant, -4, "sale", push=False)  # the count changes after the job was queued
    run_sync_job.run(job.pk)
    assert fake.calls == [(a.pk, "update_stock", {"listing_variant_id": lv.pk, "quantity": 4})]  # 6 minus buffer 2
    lv.refresh_from_db()
    assert lv.quantity_sent == 4
    a.refresh_from_db()
    assert a.last_sync is not None
