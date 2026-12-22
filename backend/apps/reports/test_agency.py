from datetime import timedelta

import pytest
from django.utils import timezone

from apps.catalog.models import Product
from apps.channels.models import ConnectionStatus
from apps.orders.models import Order, OrderStatus
from apps.workspaces.models import Membership, Role, Workspace


def healthy(ws, make_account):
    make_account(ws, "ebay")
    Product.objects.create(workspace=ws, title="x")


@pytest.mark.django_db
def test_clients_are_ranked_critical_attention_setup_healthy(auth_client, make_account, make_user):
    me, home = auth_client()
    user = Membership.objects.filter(role=Role.OWNER, workspace=home).first().user
    healthy(home, make_account)
    home.name = "Healthy Co"
    home.save()
    clients = {}
    for name in ("Critical Co", "Attention Co", "Setup Co"):
        w = Workspace.objects.create(name=name)
        Membership.objects.create(user=user, workspace=w, role=Role.ADMIN)
        clients[name] = w
    crit = clients["Critical Co"]
    healthy(crit, make_account)
    acct = crit.channel_accounts.first()
    acct.status = ConnectionStatus.NEEDS_ATTENTION
    acct.save()
    att = clients["Attention Co"]
    healthy(att, make_account)
    Order.objects.create(workspace=att, channel_account=att.channel_accounts.first(), channel_order_id="O1", status=OrderStatus.NEW,
                         ship_by=timezone.now() - timedelta(hours=3))
    r = me.get("/api/v1/agency/clients/").data
    assert [c["name"] for c in r["clients"]] == ["Critical Co", "Attention Co", "Setup Co", "Healthy Co"]
    assert [c["level"] for c in r["clients"]] == ["critical", "attention", "setup", "healthy"]
    assert r["summary"] == {"critical": 1, "attention": 1, "setup": 1, "healthy": 1}
    assert "reconnected" in r["clients"][0]["reasons"][0] and "ship-by" in r["clients"][1]["reasons"][0]


@pytest.mark.django_db
def test_one_client_never_sees_another_clients_workspace(auth_client, make_account):
    me, home = auth_client("a@example.com")
    other, theirs = auth_client("b@example.com")
    theirs.name = "Secret Client"
    theirs.save()
    names = [c["name"] for c in me.get("/api/v1/agency/clients/").data["clients"]]
    assert "Secret Client" not in names
    me.credentials(HTTP_X_WORKSPACE=str(theirs.pk))
    assert me.get("/api/v1/orders/").status_code == 403
