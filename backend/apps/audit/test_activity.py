import pytest
from django.contrib.auth import get_user_model

from apps.audit import services as audit
from apps.workspaces.models import Role

pytestmark = pytest.mark.django_db
U = get_user_model()


def test_team_sees_workspace_activity_with_plain_labels_and_filters(auth_client):
    api, ws = auth_client("a@x.com")
    user = U.objects.get(email="a@x.com")
    audit.log(user, ws, "listing.update", before={"title": "A", "x": 1}, after={"title": "B", "x": 1})
    audit.log(user, ws, "price_rule.create")
    r = api.get("/api/v1/activity/").json()
    assert r["count"] == 2
    row = next(i for i in r["results"] if i["action"] == "listing.update")
    assert row["summary"] == "Edited a listing" and row["changed"] == ["title"] and row["user_email"] == "a@x.com"
    assert api.get("/api/v1/activity/?action=price_rule").json()["count"] == 1
    assert api.get("/api/v1/activity/?user=%d" % user.pk).json()["count"] == 2
    assert api.get("/api/v1/activity/?start=2999-01-01").json()["count"] == 0
    assert api.get("/api/v1/activity/?start=nonsense").status_code == 400


def test_only_managers_and_up_can_read_and_other_workspaces_are_hidden(auth_client):
    _, ws = auth_client("o@x.com")
    audit.log(U.objects.get(email="o@x.com"), ws, "listing.create")
    viewer, _ = auth_client("v@x.com", Role.VIEWER, ws)
    assert viewer.get("/api/v1/activity/").status_code == 403
    manager, _ = auth_client("m@x.com", Role.MANAGER, ws)
    assert manager.get("/api/v1/activity/").json()["count"] == 1
    stranger, _ = auth_client("s@x.com")
    assert stranger.get("/api/v1/activity/").json()["count"] == 0
