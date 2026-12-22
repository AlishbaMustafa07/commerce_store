import pytest
from django.core import mail

from apps.workspaces.models import Membership, Role


@pytest.mark.django_db
def test_user_cannot_see_other_workspace(auth_client):
    c1, ws1 = auth_client("a@example.com")
    c2, ws2 = auth_client("b@example.com")
    ids = [w["id"] for w in c1.get("/api/v1/workspaces/").data["results"]]
    assert ws1.pk in ids and ws2.pk not in ids
    # header pointing at someone else's workspace is refused
    c1.credentials(HTTP_X_WORKSPACE=str(ws2.pk))
    assert c1.get("/api/v1/products/").status_code == 403


@pytest.mark.django_db
def test_viewer_and_writer_cannot_edit_products(auth_client):
    c, ws = auth_client("v@example.com", role=Role.VIEWER)
    assert c.get("/api/v1/products/").status_code == 200
    assert c.post("/api/v1/products/", {"title": "x"}, format="json").status_code == 403
    c, ws = auth_client("w@example.com", role=Role.WRITER)
    assert c.post("/api/v1/products/", {"title": "x"}, format="json").status_code == 403


@pytest.mark.django_db
def test_invite_flow_and_email_must_match(auth_client):
    owner, ws = auth_client("o@example.com")
    r = owner.post(f"/api/v1/workspaces/{ws.pk}/invites/", {"email": "Guest@example.com", "role": "manager"}, format="json")
    assert r.status_code == 201
    token = mail.outbox[-1].body.split("token=")[1].strip()
    other, _ = auth_client("other@example.com")
    assert other.post("/api/v1/workspaces/invites/accept/", {"token": token}, format="json").status_code == 400
    guest, _ = auth_client("guest@example.com")
    assert guest.post("/api/v1/workspaces/invites/accept/", {"token": token}, format="json").status_code == 200
    assert Membership.objects.get(workspace=ws, user__email="guest@example.com").role == Role.MANAGER
    # token is single use
    assert guest.post("/api/v1/workspaces/invites/accept/", {"token": token}, format="json").status_code == 400


@pytest.mark.django_db
def test_admin_cannot_promote_to_owner_and_last_owner_is_protected(auth_client):
    owner, ws = auth_client("o@example.com")
    admin, _ = auth_client("ad@example.com", role=Role.ADMIN, workspace=ws)
    admin_id = Membership.objects.get(workspace=ws, user__email="ad@example.com").user_id
    owner_id = Membership.objects.get(workspace=ws, user__email="o@example.com").user_id
    assert admin.patch(f"/api/v1/workspaces/{ws.pk}/members/{admin_id}/", {"role": "owner"}, format="json").status_code == 403
    assert admin.delete(f"/api/v1/workspaces/{ws.pk}/members/{owner_id}/").status_code == 403
    assert owner.patch(f"/api/v1/workspaces/{ws.pk}/members/{owner_id}/", {"role": "viewer"}, format="json").status_code == 400
    assert owner.patch(f"/api/v1/workspaces/{ws.pk}/members/{admin_id}/", {"role": "manager"}, format="json").status_code == 200


@pytest.mark.django_db
def test_only_managers_can_invite(auth_client):
    owner, ws = auth_client("o@example.com")
    mgr, _ = auth_client("m@example.com", role=Role.MANAGER, workspace=ws)
    assert mgr.post(f"/api/v1/workspaces/{ws.pk}/invites/", {"email": "n@example.com", "role": "viewer"}, format="json").status_code == 403
