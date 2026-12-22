import pytest

from apps.channels.models import ChannelAccount, ConnectionStatus
from apps.workspaces.models import Workspace
from sync import engine
from sync.models import SyncJob
from sync.tasks import run_sync_job


@pytest.fixture
def account(db):
    ws = Workspace.objects.create(name="w")
    return ChannelAccount.objects.create(workspace=ws, channel="shopify", status=ConnectionStatus.CONNECTED)


class OkConnector:
    calls = []

    def __init__(self, account): ...

    def update_stock(self, **kw):
        OkConnector.calls.append(kw)


class FailConnector(OkConnector):
    def update_stock(self, **kw):
        raise RuntimeError("channel down")


def patch(monkeypatch, cls):
    monkeypatch.setattr("sync.tasks.get_connector", lambda channel: cls)


@pytest.mark.django_db(transaction=True)
def test_same_key_creates_one_job_and_runs_once(account, monkeypatch):
    patch(monkeypatch, OkConnector)
    OkConnector.calls.clear()
    j1, c1 = engine.enqueue(account, "update_stock", "stock:1:5", {"quantity": 5})
    j2, c2 = engine.enqueue(account, "update_stock", "stock:1:5", {"quantity": 5})
    assert c1 and not c2 and j1.pk == j2.pk
    assert SyncJob.objects.count() == 1 and len(OkConnector.calls) == 1
    assert SyncJob.objects.get().status == "done"
    run_sync_job.apply(args=[j1.pk])  # repeated delivery does nothing
    assert len(OkConnector.calls) == 1


@pytest.mark.django_db
def test_disconnected_channel_is_skipped(account, monkeypatch):
    patch(monkeypatch, OkConnector)
    OkConnector.calls.clear()
    account.status = ConnectionStatus.DISCONNECTED
    account.save()
    job = SyncJob.objects.create(channel_account=account, type="update_stock", idempotency_key="k", payload={})
    run_sync_job.apply(args=[job.pk])
    job.refresh_from_db()
    assert job.status == "skipped" and not OkConnector.calls


@pytest.mark.django_db
def test_failure_retries_then_fails(account, monkeypatch):
    patch(monkeypatch, FailConnector)
    job = SyncJob.objects.create(channel_account=account, type="update_stock", idempotency_key="k2", payload={})
    with pytest.raises(RuntimeError):  # called directly, Celery re-raises instead of rescheduling
        run_sync_job.run(job.pk)
    job.refresh_from_db()
    assert job.status == "retrying" and job.attempts == 1 and "channel down" in job.last_error
    job.attempts = 6
    job.save()
    run_sync_job.run(job.pk)
    job.refresh_from_db()
    assert job.status == "failed"
