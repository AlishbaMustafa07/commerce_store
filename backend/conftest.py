import pytest
from django.core.cache import cache
from rest_framework.test import APIClient


@pytest.fixture(autouse=True)
def _clear_cache():
    cache.clear()


@pytest.fixture(autouse=True)
def _fast_hashing_and_inline_commit_hooks(settings, monkeypatch):
    """Tests run inside a transaction that never commits, so run on_commit callbacks immediately."""
    settings.PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
    monkeypatch.setattr("django.db.transaction.on_commit", lambda func, using=None, robust=False: func())


@pytest.fixture
def api():
    return APIClient()


@pytest.fixture
def make_user(db):
    from apps.accounts.views import create_user_with_workspace

    def _make(email="a@example.com", password="Str0ng-pass-123"):
        return create_user_with_workspace(email, password, verified=True)
    return _make


@pytest.fixture
def auth_client(make_user):
    """Returns a function: (email, role, workspace) -> (client, workspace).
    With a workspace given, the user joins it with that role; otherwise they own their own."""
    from apps.workspaces.models import Membership

    def _client(email="a@example.com", role=None, workspace=None):
        user = make_user(email)
        own = Membership.objects.get(user=user).workspace
        if workspace is not None:
            Membership.objects.create(user=user, workspace=workspace, role=role)
            ws = workspace
        else:
            ws = own
            if role:
                Membership.objects.filter(user=user, workspace=ws).update(role=role)
        c = APIClient()
        c.force_authenticate(user)
        c.credentials(HTTP_X_WORKSPACE=str(ws.pk))
        return c, ws
    return _client
