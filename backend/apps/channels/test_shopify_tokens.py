import json
from datetime import datetime, timedelta, timezone

import pytest
import responses

from apps.channels.models import ChannelAccount
from connectors.shopify.connector import Connector

TOKEN_URL = "https://demo.myshopify.com/admin/oauth/access_token"
GQL = "https://demo.myshopify.com/admin/api/2026-10/graphql.json"


@pytest.fixture
def account(auth_client):
    _, workspace = auth_client()
    a = ChannelAccount.objects.create(workspace=workspace, channel="shopify", external_key="demo.myshopify.com", name="demo")
    return a


@responses.activate
def test_connecting_asks_for_an_expiring_token_and_keeps_the_refresh_token(account, settings):
    settings.SHOPIFY_API_KEY, settings.SHOPIFY_API_SECRET = "k", "s"
    responses.post(TOKEN_URL, json={"access_token": "a1", "refresh_token": "r1", "expires_in": 3600, "scope": "read_products"})
    Connector(account).finish_connect("demo.myshopify.com", "code")
    assert json.loads(responses.calls[0].request.body)["expiring"] == 1
    c = account.get_credentials()
    assert c["access_token"] == "a1" and c["refresh_token"] == "r1" and c["expires_at"]


@responses.activate
def test_an_expired_token_is_renewed_before_the_call(account, settings):
    settings.SHOPIFY_API_KEY, settings.SHOPIFY_API_SECRET = "k", "s"
    past = (datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat()
    account.set_credentials({"shop": "demo.myshopify.com", "access_token": "old", "refresh_token": "r1", "expires_at": past, "scope": "x"})
    account.save()
    responses.post(TOKEN_URL, json={"access_token": "new", "refresh_token": "r2", "expires_in": 3600})
    responses.post(GQL, json={"data": {"locations": {"nodes": []}}})
    assert Connector(account).list_locations() == []
    assert json.loads(responses.calls[0].request.body)["grant_type"] == "refresh_token"
    assert responses.calls[1].request.headers["X-Shopify-Access-Token"] == "new"
    account.refresh_from_db()
    assert account.get_credentials()["refresh_token"] == "r2"  # the new refresh token replaces the old one


@responses.activate
def test_a_token_that_does_not_expire_is_left_alone(account):
    account.set_credentials({"shop": "demo.myshopify.com", "access_token": "forever", "scope": "x"})
    account.save()
    responses.post(GQL, json={"data": {"locations": {"nodes": []}}})
    Connector(account).list_locations()
    assert len(responses.calls) == 1 and responses.calls[0].request.headers["X-Shopify-Access-Token"] == "forever"
