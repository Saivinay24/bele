"""HTTP layer: the farmer's yes is bound to what the server is waiting for, buyers never see identity or debt,
errors have one shape. Fixed ranges and voice off, so no model or network is touched."""
import logging

import pytest
from fastapi.testclient import TestClient

from bele.adapters.simulated import PriceBook
from bele.api.app import create_app
from bele.domain.decision import PriceRange
from bele.forecast.service import FixedRanges
from bele.wiring import DEMO_PRICES

FLAT = FixedRanges({("maize", "Davangere"): [PriceRange(28, 1400, 1550, 1700, 0.81), PriceRange(56, 1380, 1560, 1750, 0.83)]})
CANARY_NAME = "Kanakappa-Canary-Trader"
CANARY_PHONE = "9900011122"
CANARY_DUES = 47321


@pytest.fixture()
def client(tmp_path):
    app = create_app(f"sqlite:///{tmp_path / 'api.db'}", price_book=PriceBook(DEMO_PRICES, {"maize": "test"}),
                     ranges=FLAT, voice_enabled=False)
    with TestClient(app) as c:
        yield c


def listing(farmer_id="F-" + CANARY_PHONE):
    return {"farmer_id": farmer_id, "utterance": f"call me on {CANARY_PHONE}",
            "lot": {"crop": "maize", "quantity_qtl": 20, "home_mandi": "Davangere", "village_cluster": "Mayakonda"},
            "dues": {"trader_id": "T01", "trader_name": CANARY_NAME, "principal_rupees": CANARY_DUES,
                     "rate_pa": 0.24, "days_outstanding": 120}}


def to_options(c, cid):
    c.post(f"/api/cases/{cid}/reply", json={"intent": "yes"}).raise_for_status()
    c.post("/api/demo/advance", json={"minutes": 400}).raise_for_status()
    return c.get(f"/api/cases/{cid}").json()


def test_full_sell_flow_over_http(client):
    v = client.post("/api/cases", json=listing()).json()
    assert v["state"] == "draft" and v["pending"]["kind"] == "consent"
    v = to_options(client, v["case_id"])
    assert v["state"] == "awaiting_farmer" and v["pending"]["kind"] == "choose"
    cid = v["case_id"]
    client.post(f"/api/cases/{cid}/reply", json={"intent": "choose_option", "option": 1}).raise_for_status()
    client.post("/api/demo/advance", json={"minutes": 720}).raise_for_status()
    v = client.get(f"/api/cases/{cid}").json()
    assert v["pending"]["kind"] == "payout"
    s = v["settlement"]
    assert sum(p["paise"] for p in s["payouts"]) == s["gross_paise"]
    assert v["pending"]["to_farmer_paise"] == s["farmer_paise"]
    v = client.post(f"/api/cases/{cid}/reply", json={"intent": "yes"}).json()
    assert v["state"] == "paid"


def test_yes_with_nothing_pending_is_refused_with_one_error_shape(client):
    v = client.post("/api/cases", json=listing()).json()
    client.post(f"/api/cases/{v['case_id']}/reply", json={"intent": "yes"}).raise_for_status()
    r = client.post(f"/api/cases/{v['case_id']}/reply", json={"intent": "yes"})  # bidding: nothing to say yes to
    assert r.status_code == 400 and set(r.json()["error"]) == {"code", "message"}


def test_unknown_case_is_404_everywhere(client):
    for r in (client.get("/api/cases/LNOPE"), client.post("/api/cases/LNOPE/reply", json={"intent": "yes"}),
              client.post("/api/cases/LNOPE/relist")):
        assert r.status_code == 404 and r.json()["error"]["code"] == "NOT_FOUND"


def test_buyers_and_logs_never_see_identity_or_debt(client, caplog):
    caplog.set_level(logging.INFO, logger="bele")
    v = client.post("/api/cases", json=listing()).json()
    cid = v["case_id"]
    client.post(f"/api/cases/{cid}/reply", json={"intent": "yes"}).raise_for_status()
    seen = [client.get("/api/buyer/lots").text]
    lots = client.get("/api/buyer/lots").json()
    assert [lot["lot_id"] for lot in lots] == [cid]
    seen.append(client.post(f"/api/buyer/lots/{cid}/bids", json={
        "buyer_name": "Test Buyer", "mandi": "Davangere", "price_per_qtl": 1600, "quantity_qtl": 20,
        "payment_delay_days": 2}).text)
    seen.append(caplog.text)
    for text in seen:
        for canary in (CANARY_NAME, CANARY_PHONE, str(CANARY_DUES), "Mayakonda"):
            assert canary not in text, f"{canary} leaked"


def test_loan_needs_cafe_cosign_and_payout_shows_the_split(client):
    v = client.post("/api/cases", json=listing()).json()
    v = to_options(client, v["case_id"])
    cid = v["case_id"]
    v = client.post(f"/api/cases/{cid}/reply", json={"intent": "store"}).json()
    assert v["state"] == "awaiting_farmer"  # farmer's yes alone does not pledge the crop
    v = client.post(f"/api/cases/{cid}/operator/cosign", json={}).json()
    assert v["pending"]["kind"] == "loan_payout"
    p = v["pending"]
    assert p["to_farmer_paise"] + p["to_trader_paise"] == p["amount_paise"] and p["to_trader_paise"] > 0
    v = client.post(f"/api/cases/{cid}/reply", json={"intent": "yes"}).json()
    assert v["state"] == "stored"


def test_cosign_without_a_loan_on_offer_is_refused(client):
    v = client.post("/api/cases", json=listing()).json()
    r = client.post(f"/api/cases/{v['case_id']}/operator/cosign", json={})
    assert r.status_code == 400


def test_bid_validation(client):
    v = client.post("/api/cases", json=listing()).json()
    client.post(f"/api/cases/{v['case_id']}/reply", json={"intent": "yes"}).raise_for_status()
    r = client.post(f"/api/buyer/lots/{v['case_id']}/bids", json={
        "buyer_name": "X", "mandi": "Davangere", "price_per_qtl": -5, "quantity_qtl": 20, "payment_delay_days": 2})
    assert r.status_code == 422
