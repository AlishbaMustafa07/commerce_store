from datetime import timedelta

import pytest
from django.utils import timezone

from apps.catalog.models import Product
from apps.listings.models import Approval, Listing
from apps.notifications.models import Notification
from apps.workspaces.models import Role


@pytest.fixture
def team(auth_client, make_account):
    owner, ws = auth_client()
    writer, _ = auth_client("w@example.com", Role.WRITER, ws)
    client, _ = auth_client("client@example.com", Role.CLIENT_APPROVER, ws)
    viewer, _ = auth_client("v@example.com", Role.VIEWER, ws)
    a = make_account(ws, "ebay")
    p = Product.objects.create(workspace=ws, title="Mug")
    listing = Listing.objects.create(workspace=ws, product=p, channel_account=a, content={"title": "Old title", "description": "Old"})
    return owner, writer, client, viewer, ws, listing


@pytest.mark.django_db
def test_writer_proposes_approver_sees_live_beside_proposed_and_approves(team):
    owner, writer, client, viewer, ws, listing = team
    r = writer.post("/api/v1/approvals/", {"listing": listing.pk, "proposed": {"title": "New title"}, "note": "Better keywords"}, format="json")
    assert r.status_code == 201, r.data
    seen = client.get(f"/api/v1/approvals/{r.data['id']}/").data
    assert seen["live"]["title"] == "Old title" and seen["proposed"]["title"] == "New title" and seen["status"] == "pending"
    listing.refresh_from_db()
    assert listing.content["title"] == "Old title"  # nothing changes before the decision
    assert writer.post(f"/api/v1/approvals/{r.data['id']}/approve/").status_code == 403  # a Writer cannot approve
    assert client.post(f"/api/v1/approvals/{r.data['id']}/approve/", {"comment": "ok"}, format="json").status_code == 200
    listing.refresh_from_db()
    assert listing.content == {"title": "New title", "description": "Old"}
    assert client.post(f"/api/v1/approvals/{r.data['id']}/approve/").status_code == 400  # decided already


@pytest.mark.django_db
def test_reject_needs_a_reason_and_leaves_the_listing_alone(team):
    owner, writer, client, viewer, ws, listing = team
    aid = writer.post("/api/v1/approvals/", {"listing": listing.pk, "proposed": {"title": "Bad"}}, format="json").data["id"]
    assert client.post(f"/api/v1/approvals/{aid}/reject/", {}, format="json").status_code == 400
    assert client.post(f"/api/v1/approvals/{aid}/reject/", {"comment": "Wrong brand"}, format="json").data["status"] == "rejected"
    listing.refresh_from_db()
    assert listing.content["title"] == "Old title"
    assert writer.post("/api/v1/approvals/", {"listing": listing.pk, "proposed": {"title": "Better"}}, format="json").status_code == 201


@pytest.mark.django_db
def test_one_open_request_per_listing_and_roles_and_validation(team, auth_client, make_account):
    owner, writer, client, viewer, ws, listing = team
    assert writer.post("/api/v1/approvals/", {"listing": listing.pk, "proposed": {"title": "A"}}, format="json").status_code == 201
    assert writer.post("/api/v1/approvals/", {"listing": listing.pk, "proposed": {"title": "B"}}, format="json").status_code == 400
    assert client.post("/api/v1/approvals/", {"listing": listing.pk, "proposed": {"title": "C"}}, format="json").status_code == 403
    assert viewer.post("/api/v1/approvals/", {"listing": listing.pk, "proposed": {"title": "C"}}, format="json").status_code == 403
    assert owner.post("/api/v1/approvals/", {"listing": listing.pk, "proposed": {"evil": "x"}}, format="json").status_code == 400
    other, _ = auth_client("x@example.com")
    assert other.post("/api/v1/approvals/", {"listing": listing.pk, "proposed": {"title": "Z"}}, format="json").status_code == 400
    assert other.get("/api/v1/approvals/").data["results"] == []


@pytest.mark.django_db
def test_history_records_who_changed_approved_and_published(team):
    owner, writer, client, viewer, ws, listing = team
    aid = writer.post("/api/v1/approvals/", {"listing": listing.pk, "proposed": {"title": "New title"}}, format="json").data["id"]
    client.post(f"/api/v1/approvals/{aid}/approve/")
    owner.patch(f"/api/v1/listings/{listing.pk}/", {"content": {"title": "Owner edit"}}, format="json")
    rows = owner.get(f"/api/v1/listings/{listing.pk}/history/").data
    by_action = {r["action"]: r for r in rows}
    assert by_action["approval.request"]["user"] == "w@example.com"
    assert by_action["approval.approved"]["user"] == "client@example.com" and by_action["approval.approved"]["after"]["title"] == "New title"
    assert by_action["listing.update"]["user"] == "a@example.com" and by_action["listing.update"]["before"]["title"] == "New title"


@pytest.mark.django_db
def test_alert_when_an_approval_waits_more_than_48_hours(team):
    from sync.tasks import check_stale_approvals
    owner, writer, client, viewer, ws, listing = team
    aid = writer.post("/api/v1/approvals/", {"listing": listing.pk, "proposed": {"title": "New"}}, format="json").data["id"]
    check_stale_approvals()
    assert not Notification.objects.filter(kind="approval_waiting").exists()
    Approval.objects.filter(pk=aid).update(requested_at=timezone.now() - timedelta(hours=49))
    check_stale_approvals()
    check_stale_approvals()
    n = Notification.objects.get(kind="approval_waiting")
    assert n.count == 2 and "Old title" in n.message  # repeated alerts are grouped into one
    assert owner.get("/api/v1/agency/clients/").data["clients"][0]["level"] == "attention"
