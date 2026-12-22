import io
import random
from decimal import Decimal as D

import pytest
import responses

from apps.catalog.models import ImportJob, Product, Variant
from apps.listings.models import Listing, ListingStatus, ListingVariant
from apps.pricing.models import PriceChange, PriceRule, PriceSource
from apps.pricing.repricer import decide
from apps.pricing.services import PriceBelowMinimum, minimum_price, rule_price, set_price
from apps.pricing.tasks import reprice_account
from apps.workspaces.models import Role

NA = "https://sellingpartnerapi-na.amazon.com"


def offer(landed, seller="S", mine=False, buy_box=False):
    return {"seller_id": seller, "landed": D(landed), "mine": mine, "buy_box": buy_box}


@pytest.fixture
def amz(auth_client, make_account):
    c, ws = auth_client()
    a = make_account(ws, "amazon", marketplace="US")
    return c, ws, a


def make_lv(ws, account, sku="A1", price="20.00", cost=None, status=ListingStatus.LIVE, master=None):
    product = Product.objects.create(workspace=ws, title=f"Mug {sku}")
    v = Variant.objects.create(workspace=ws, product=product, sku=sku, cost=cost, price=master)
    listing = Listing.objects.create(workspace=ws, product=product, channel_account=account, status=status, external_id=sku)
    return ListingVariant.objects.create(listing=listing, variant=v, channel_sku=sku, external_id=sku, price=price)


# ---------- rules (PC-1, PC-2) ----------
def test_rule_price_adjustment_and_rounding():
    r = PriceRule(adjustment="percent", adjustment_value=D("10"), rounding="99")
    assert rule_price(r, "20.00") == D("21.99")  # 22.00 rounds to the nearest .99
    assert rule_price(PriceRule(adjustment="fixed", adjustment_value=D("-2.50")), "20") == D("17.50")
    assert rule_price(PriceRule(adjustment="none", rounding="whole"), "19.60") == D("20.00")
    assert rule_price(PriceRule(adjustment="none", rounding="95"), "19.60") == D("19.95")
    assert rule_price(PriceRule(adjustment="fixed", adjustment_value=D("-500")), "20") == D("0.01")  # never zero or below


def test_minimum_price_from_cost_fees_and_margin():
    v = Variant(cost=D("10.00"))
    # 15% fee + 10% margin leaves 75% of the price: (10 + 1) / 0.75
    r = PriceRule(fee_percent=D("15"), target_margin=D("10"), fixed_fee=D("1"))
    assert minimum_price(r, v) == D("14.67")
    assert minimum_price(PriceRule(minimum=D("20"), fee_percent=D("15"), target_margin=D("10"), fixed_fee=D("1")), v) == D("20")
    assert minimum_price(PriceRule(), v) is None


# ---------- repricer decision (PC-4 to PC-6) ----------
def test_undercuts_lowest_rival_by_one_step():
    new, _ = decide(current=D("20"), minimum=D("10"), maximum=D("30"), step=D("0.05"),
                    offers=[offer("20", "ME", mine=True), offer("18.00"), offer("19.00")])
    assert new == D("17.95")


def test_raises_a_small_step_while_holding_buy_box_but_not_above_rival():
    offers = [offer("20", "ME", mine=True, buy_box=True), offer("20.30")]
    assert decide(current=D("20"), minimum=D("10"), maximum=D("30"), step=D("0.50"), offers=offers)[0] == D("20.30")
    assert decide(current=D("20"), minimum=D("10"), maximum=D("30"), step=D("0.10"), offers=offers)[0] == D("20.10")


def test_never_above_maximum_or_below_minimum():
    offers = [offer("20", "ME", mine=True), offer("5.00")]
    assert decide(current=D("20"), minimum=D("12"), maximum=None, step=D("0.01"), offers=offers)[0] == D("12.00")
    assert decide(current=D("29.99"), minimum=D("10"), maximum=D("30"), step=D("1"),
                  offers=[offer("29.99", "ME", mine=True, buy_box=True)])[0] == D("30.00")


def test_ignored_sellers_and_amazon_are_not_competitors():
    offers = [offer("20", "ME", mine=True), offer("10", "BAD"), offer("12", "ATVPDKIKX0DER"), offer("19")]
    assert decide(current=D("20"), minimum=D("5"), maximum=None, step=D("1"), offers=offers, ignore_sellers=["BAD"], ignore_amazon=True)[0] == D("18")
    assert decide(current=D("20"), minimum=D("5"), maximum=None, step=D("1"), offers=offers)[0] == D("9")  # all rivals count


def test_without_a_minimum_nothing_changes():
    new, reason = decide(current=D("20"), minimum=None, maximum=None, step=D("1"), offers=[offer("5")])
    assert new is None and "minimum" in reason.lower()


def test_repricer_never_goes_below_minimum_whatever_the_market_does():
    rnd = random.Random(7)
    for _ in range(500):
        minimum = D(rnd.randint(100, 3000)) / 100
        current = minimum + D(rnd.randint(0, 2000)) / 100
        offers = [offer(D(rnd.randint(1, 4000)) / 100, f"S{i}") for i in range(rnd.randint(0, 4))]
        offers.append(offer(current, "ME", mine=True, buy_box=rnd.random() < 0.5))
        new, _ = decide(current=current, minimum=minimum, maximum=minimum + 50, step=D(rnd.randint(1, 200)) / 100, offers=offers)
        assert new is None or new >= minimum


# ---------- setting prices (PC-3, PC-7) ----------
@pytest.mark.django_db
def test_set_price_logs_and_blocks_below_minimum(amz):
    _, ws, a = amz
    lv = make_lv(ws, a)
    PriceRule.objects.create(workspace=ws, channel_account=a, minimum=D("15"))
    change = set_price(lv, "18.50", reason="test")
    assert (change.old_price, change.new_price, change.source) == (D("20.00"), D("18.50"), "manual")
    with pytest.raises(PriceBelowMinimum):
        set_price(lv, "14.99")
    lv.refresh_from_db()
    assert lv.price == D("18.50") and PriceChange.objects.count() == 1
    assert set_price(lv, "18.50") is None  # same price: nothing logged


@pytest.mark.django_db
def test_override_is_logged_and_the_repricer_cannot_use_it(amz):
    _, ws, a = amz
    lv = make_lv(ws, a)
    PriceRule.objects.create(workspace=ws, channel_account=a, minimum=D("15"))
    assert set_price(lv, "10", override=True).source == PriceSource.OVERRIDE
    with pytest.raises(PriceBelowMinimum):
        set_price(lv, "9", override=True, source=PriceSource.REPRICER)


@pytest.mark.django_db
def test_listing_edit_respects_minimum_and_only_owner_or_admin_can_override(auth_client, make_account):
    owner, ws = auth_client("o@example.com")
    manager, _ = auth_client("m@example.com", Role.MANAGER, ws)
    a = make_account(ws, "amazon", marketplace="US")
    product = Product.objects.create(workspace=ws, title="Mug")
    v = Variant.objects.create(workspace=ws, product=product, sku="M1")
    PriceRule.objects.create(workspace=ws, channel_account=a, variant=v, minimum=D("15"))
    body = {"product": product.pk, "channel_account": a.pk, "content": {"title": "Mug"}, "variants": [{"variant": v.pk, "price": "10.00"}]}
    r = manager.post("/api/v1/listings/", {**body, "override_minimum": True}, format="json")
    assert r.status_code == 400 and "minimum" in str(r.data).lower()
    r = owner.post("/api/v1/listings/", body, format="json")
    assert r.status_code == 400
    r = owner.post("/api/v1/listings/", {**body, "override_minimum": True}, format="json")
    assert r.status_code == 201, r.data
    assert PriceChange.objects.get().source == "override"


# ---------- API ----------
@pytest.mark.django_db
def test_price_rule_validation(amz, auth_client, make_account):
    c, ws, a = amz
    base = {"channel_account": a.pk}
    assert c.post("/api/v1/price-rules/", {**base, "minimum": "20", "maximum": "10"}, format="json").status_code == 400
    assert c.post("/api/v1/price-rules/", {**base, "repricer_enabled": True}, format="json").status_code == 400  # no minimum
    shopify = make_account(ws, "shopify")
    assert c.post("/api/v1/price-rules/", {"channel_account": shopify.pk, "minimum": "5", "repricer_enabled": True}, format="json").status_code == 400
    r = c.post("/api/v1/price-rules/", {**base, "minimum": "5", "repricer_enabled": True, "repricer_step": "0.05"}, format="json")
    assert r.status_code == 201 and r.data["effective_minimum"] == "5.00"
    assert c.post("/api/v1/price-rules/", {**base, "minimum": "6"}, format="json").status_code == 400  # one default rule per channel
    other, _ = auth_client("x@example.com")
    assert other.get("/api/v1/price-rules/").data["results"] == []


@pytest.mark.django_db
def test_other_workspace_cannot_use_my_channel(amz, auth_client):
    c, ws, a = amz
    other, _ = auth_client("x@example.com")
    assert other.post("/api/v1/price-rules/", {"channel_account": a.pk, "minimum": "5"}, format="json").status_code == 400


@pytest.mark.django_db
def test_apply_rule_job_reports_each_item(amz):
    c, ws, a = amz
    ok = make_lv(ws, a, "A1", price="1.00", master="20.00")
    make_lv(ws, a, "A2", price="1.00", master=None)  # no master price → reported, others continue
    low = make_lv(ws, a, "A3", price="30.00", master="10.00")
    PriceRule.objects.create(workspace=ws, channel_account=a, variant=low.variant, minimum=D("12"))
    rule = PriceRule.objects.create(workspace=ws, channel_account=a, adjustment="percent", adjustment_value=D("10"), rounding="99")
    job_id = c.post(f"/api/v1/price-rules/{rule.pk}/apply/").data["job_id"]
    job = ImportJob.objects.get(pk=job_id)
    assert (job.status, job.total, job.succeeded, job.failed) == ("done", 2, 1, 1)  # A3 has its own rule, so the default skips it
    by = {r["item"]: r for r in job.results}
    assert by["A1"]["status"] == "ok" and by["A2"]["status"] == "error" and "master price" in by["A2"]["message"]
    ok.refresh_from_db()
    assert ok.price == D("21.99")
    assert c.get(f"/api/v1/jobs/{job_id}/").status_code == 200


@pytest.mark.django_db
@responses.activate
def test_price_change_on_a_live_listing_is_sent_to_the_channel(amz):
    _, ws, a = amz
    lv = make_lv(ws, a, "A1")
    responses.add(responses.PATCH, f"{NA}/listings/2021-08-01/items/A1SELLER/A1", json={"status": "ACCEPTED"})
    set_price(lv, "17.25", reason="x")
    sent = [c for c in responses.calls if c.request.method == "PATCH"]
    assert len(sent) == 1 and b"17.25" in sent[0].request.body


@pytest.mark.django_db
def test_price_csv_import_sets_cost_price_and_limits_per_row(amz):
    c, ws, a = amz
    lv = make_lv(ws, a, "A1")
    csv_text = "sku,cost,price,minimum,maximum\nA1,8.50,25,12,40\nNOPE,1,1,1,1\nA1,x,,,\n"
    f = io.BytesIO(csv_text.encode())
    f.name = "prices.csv"
    job = ImportJob.objects.get(pk=c.post("/api/v1/prices/import/", {"file": f}, format="multipart").data["job_id"])
    assert (job.status, job.succeeded, job.failed) == ("done", 1, 2)
    lv.variant.refresh_from_db()
    assert (lv.variant.cost, lv.variant.price) == (D("8.50"), D("25.00"))
    rule = PriceRule.objects.get(channel_account=a, variant=lv.variant)
    assert (rule.minimum, rule.maximum) == (D("12"), D("40"))
    assert "NOPE" in job.results[1]["message"] and "not a number" in job.results[2]["message"]


@pytest.mark.django_db
def test_price_log_and_pause_switch(amz):
    c, ws, a = amz
    lv = make_lv(ws, a)
    set_price(lv, "19.00", reason="because")
    log = c.get("/api/v1/price-changes/").data["results"]
    assert log[0]["new_price"] == "19.00" and log[0]["reason"] == "because" and log[0]["sku"] == "A1"
    assert c.get("/api/v1/repricer/pause/").data["paused"] is False
    assert c.post("/api/v1/repricer/pause/", {"paused": True}, format="json").data["paused"] is True
    assert c.post("/api/v1/repricer/pause/", {"paused": "yes"}, format="json").status_code == 400


# ---------- Amazon repricer end to end ----------
def offers_body(*offers):
    return {"payload": {"Offers": [{"SellerId": s, "MyOffer": mine, "IsBuyBoxWinner": bb,
                                    "ListingPrice": {"Amount": p, "CurrencyCode": "USD"}, "Shipping": {"Amount": sh}}
                                   for s, p, sh, mine, bb in offers]}}


@pytest.mark.django_db
@responses.activate
def test_reprice_account_lowers_price_but_not_below_minimum_and_logs(amz):
    _, ws, a = amz
    lv = make_lv(ws, a, "A1", price="20.00")
    PriceRule.objects.create(workspace=ws, channel_account=a, minimum=D("15"), repricer_enabled=True, repricer_step=D("0.10"))
    responses.add(responses.GET, f"{NA}/products/pricing/v0/listings/A1/offers",
                  json=offers_body(("ME", 20.0, 0, True, False), ("RIVAL", 12.0, 0, False, True)))
    responses.add(responses.PATCH, f"{NA}/listings/2021-08-01/items/A1SELLER/A1", json={"status": "ACCEPTED"})
    assert reprice_account(a) == {"changed": 1, "checked": 1}
    lv.refresh_from_db()
    assert lv.price == D("15.00")
    change = PriceChange.objects.get()
    assert change.source == "repricer" and change.reason
    assert reprice_account(a)["checked"] == 0  # cooldown: not touched again straight away


@pytest.mark.django_db
@responses.activate
def test_reprice_respects_pause_and_skips_items_without_a_minimum(amz):
    _, ws, a = amz
    make_lv(ws, a, "A1")
    PriceRule.objects.create(workspace=ws, channel_account=a, minimum=D("15"), repricer_enabled=True)
    from apps.pricing.models import RepricerSetting
    RepricerSetting.objects.create(workspace=ws, paused=True)
    assert reprice_account(a) == {"changed": 0, "checked": 0}
    assert len(responses.calls) == 0  # not even a price lookup


@pytest.mark.django_db
@responses.activate
def test_reprice_stops_on_rate_limit_and_survives_one_bad_item(amz):
    _, ws, a = amz
    make_lv(ws, a, "A1")
    make_lv(ws, a, "A2")
    PriceRule.objects.create(workspace=ws, channel_account=a, minimum=D("15"), repricer_enabled=True)
    responses.add(responses.GET, f"{NA}/products/pricing/v0/listings/A1/offers", status=400, json={"errors": [{"code": "InvalidInput", "message": "bad"}]})
    responses.add(responses.GET, f"{NA}/products/pricing/v0/listings/A2/offers", status=429, headers={"Retry-After": "5"}, json={})
    stats = reprice_account(a)
    assert stats["changed"] == 0 and PriceChange.objects.count() == 0
