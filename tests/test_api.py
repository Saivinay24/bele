"""HTTP layer: the farmer's yes is bound to what the server is waiting for, only the right key can act, buyers
never see identity or debt, errors have one shape. Fixed ranges and voice off, so no model or network is touched."""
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


class Bele:
    """A test client that knows the stage keys (operator, demo, demo buyer) and each lot's farmer key."""

    def __init__(self, c: TestClient):
        self.c = c
        s = c.post("/api/demo/session").json()
        self.op = {"authorization": f"Bearer {s['operator_key']}"}
        self.demo = {"authorization": f"Bearer {s['demo_key']}"}
        self.buyer = {"authorization": f"Bearer {s['buyer_key']}"}
        self.farmer: dict[str, dict] = {}

    def create(self, body):
        r = self.c.post("/api/cases", json=body)
        r.raise_for_status()
        v = r.json()
        self.farmer[v["case_id"]] = {"authorization": f"Bearer {v['farmer_key']}"}
        return v

    def reply(self, cid, body, as_=None):
        return self.c.post(f"/api/cases/{cid}/reply", json=body, headers=as_ if as_ is not None else self.farmer[cid])

    def get(self, cid, as_=None):
        return self.c.get(f"/api/cases/{cid}", headers=as_ if as_ is not None else self.farmer[cid])

    def advance(self, minutes):
        self.c.post("/api/demo/advance", json={"minutes": minutes}, headers=self.demo).raise_for_status()


@pytest.fixture()
def b(tmp_path):
    app = create_app(f"sqlite:///{tmp_path / 'api.db'}", price_book=PriceBook(DEMO_PRICES, {"maize": "test"}),
                     ranges=FLAT, voice_enabled=False, demo=True)
    with TestClient(app) as c:
        yield Bele(c)


def listing(farmer_id="F-" + CANARY_PHONE, **lot):
    return {"farmer_id": farmer_id, "utterance": f"call me on {CANARY_PHONE}",
            "lot": {"crop": "maize", "quantity_qtl": 20, "home_mandi": "Davangere", "village_cluster": "Mayakonda", **lot},
            "dues": {"trader_id": "T01", "trader_name": CANARY_NAME, "principal_rupees": CANARY_DUES,
                     "rate_pa": 0.24, "days_outstanding": 120}}


def to_options(b, cid):
    b.reply(cid, {"intent": "yes"}).raise_for_status()
    b.advance(400)
    return b.get(cid).json()


def test_full_sell_flow_over_http(b):
    v = b.create(listing())
    assert v["state"] == "draft" and v["pending"]["kind"] == "consent"
    v = to_options(b, v["case_id"])
    assert v["state"] == "awaiting_farmer" and v["pending"]["kind"] == "choose"
    cid = v["case_id"]
    b.reply(cid, {"intent": "choose_option", "option": 1}).raise_for_status()
    b.advance(720)
    v = b.get(cid).json()
    assert v["pending"]["kind"] == "payout"
    s = v["settlement"]
    assert sum(p["paise"] for p in s["payouts"]) == s["gross_paise"]
    assert v["pending"]["to_farmer_paise"] == s["farmer_paise"]
    v = b.reply(cid, {"intent": "yes"}).json()
    assert v["state"] == "paid"


def test_yes_with_nothing_pending_is_refused_with_one_error_shape(b):
    v = b.create(listing())
    b.reply(v["case_id"], {"intent": "yes"}).raise_for_status()
    r = b.reply(v["case_id"], {"intent": "yes"})  # bidding: nothing to say yes to
    assert r.status_code == 400 and set(r.json()["error"]) == {"code", "message"}


def test_validation_errors_use_the_same_shape(b):
    r = b.c.post("/api/cases", json=listing(quantity_qtl=-1))
    assert r.status_code == 422 and r.json()["error"]["code"] == "INVALID_INPUT" and "detail" not in r.json()


def test_unknown_case_is_404_everywhere(b):
    for r in (b.c.get("/api/cases/LNOPE", headers=b.op), b.c.post("/api/cases/LNOPE/relist", headers=b.op),
              b.c.post("/api/cases/LNOPE/operator/cosign", headers=b.op)):
        assert r.status_code == 404 and r.json()["error"]["code"] == "NOT_FOUND"


# ------------------------------------------------------------------ who may do what (D1, D8)


def test_only_the_farmers_own_key_can_read_or_answer_his_lot(b):
    v = b.create(listing())
    other = b.create(listing(farmer_id="F-other"))
    cid = v["case_id"]
    for who in ({}, b.buyer, b.demo, b.farmer[other["case_id"]], {"authorization": "Bearer farmer." + cid + ".forged"}):
        assert b.get(cid, as_=who).status_code in (401, 403)
        assert b.reply(cid, {"intent": "yes"}, as_=who).status_code in (401, 403)
    assert b.reply(cid, {"intent": "yes"}, as_=b.op).status_code == 403  # the Cafe cannot say yes for him
    assert b.get(cid, as_=b.op).status_code == 200  # the Cafe can see it


def test_case_list_cosign_and_buyer_onboarding_are_cafe_only(b):
    v = b.create(listing())
    farmer = b.farmer[v["case_id"]]
    for who in ({}, farmer, b.buyer, b.demo):
        assert b.c.get("/api/cases", headers=who).status_code in (401, 403)
        assert b.c.post(f"/api/cases/{v['case_id']}/operator/cosign", headers=who).status_code in (401, 403)
        assert b.c.post("/api/operator/buyers", json={"name": "Y Traders", "mandi": "Davangere"},
                        headers=who).status_code in (401, 403)
    forged_op = {"authorization": "Bearer operator.someone-else.0123456789abcdef0123456789abcdef"}
    assert b.c.get("/api/cases", headers=forged_op).status_code == 401


def test_demo_controls_need_the_demo_key_and_are_off_by_default(b, tmp_path):
    assert b.c.post("/api/demo/advance", json={"minutes": 10}).status_code == 401
    assert b.c.post("/api/demo/advance", json={"minutes": 10}, headers=b.op).status_code == 403
    app = create_app(f"sqlite:///{tmp_path / 'off.db'}", price_book=PriceBook(DEMO_PRICES, {"maize": "test"}),
                     ranges=FLAT, voice_enabled=False, demo=False)
    with TestClient(app) as c:
        assert c.post("/api/demo/session").status_code == 404
        assert c.post("/api/demo/advance", json={"minutes": 10}, headers=b.demo).status_code in (401, 404)


def test_a_tap_is_logged_as_a_tap_with_the_buttons_own_words(b):
    v = b.create(listing())
    cid = v["case_id"]
    b.reply(cid, {"intent": "yes", "channel": "voice", "utterance": "haudu (FORGED, no audio)"}).raise_for_status()
    ap = b.get(cid).json()["approvals"]
    assert ap and all(a["channel"] == "tap" and "FORGED" not in a["utterance"] for a in ap)


def test_a_bare_yes_or_a_missing_option_does_not_sell(b):
    """D5: a plain yes, a missing option and option 0 all used to sell to option 1."""
    v = b.create(listing())
    v = to_options(b, v["case_id"])
    cid = v["case_id"]
    for body in ({"intent": "yes"}, {"intent": "choose_option"}, {"intent": "choose_option", "option": 0},
                 {"intent": "choose"}):
        assert b.reply(cid, body).status_code == 400
    assert b.get(cid).json()["state"] == "awaiting_farmer"


# ------------------------------------------------------------------ buyers (D4, privacy)


def test_buyers_and_logs_never_see_identity_or_debt(b, caplog):
    caplog.set_level(logging.INFO, logger="bele")
    v = b.create(listing())
    cid = v["case_id"]
    b.reply(cid, {"intent": "yes"}).raise_for_status()
    seen = [b.c.get("/api/buyer/lots", headers=b.buyer).text]
    lots = b.c.get("/api/buyer/lots", headers=b.buyer).json()
    assert len(lots) == 1 and lots[0]["lot_id"] != cid  # buyers get a lot id that opens nothing else
    pid = lots[0]["lot_id"]
    assert b.c.get(f"/api/cases/{pid}", headers=b.buyer).status_code in (403, 404)
    seen.append(b.c.post(f"/api/buyer/lots/{pid}/bids", headers=b.buyer, json={
        "mandi": "Davangere", "price_per_qtl": 1600, "quantity_qtl": 20, "payment_delay_days": 2}).text)
    for text in seen:  # what the buyer receives: not even the case id
        for canary in (CANARY_NAME, CANARY_PHONE, str(CANARY_DUES), "Mayakonda", cid):
            assert canary not in text, f"{canary} leaked"
    for canary in (CANARY_NAME, CANARY_PHONE, str(CANARY_DUES), "Mayakonda"):  # the server log
        assert canary not in caplog.text, f"{canary} leaked into the log"


def test_bids_are_bounded_and_one_per_buyer(b):
    v = b.create(listing())
    b.reply(v["case_id"], {"intent": "yes"}).raise_for_status()
    pid = b.c.get("/api/buyer/lots", headers=b.buyer).json()[0]["lot_id"]

    def bid(**kw):
        body = {"mandi": "Davangere", "price_per_qtl": 1600, "quantity_qtl": 20, "payment_delay_days": 2, **kw}
        return b.c.post(f"/api/buyer/lots/{pid}/bids", headers=b.buyer, json=body)

    assert bid(price_per_qtl=99999).status_code == 400  # 60x the market
    assert bid(price_per_qtl=50).status_code == 400
    assert bid(quantity_qtl=21).status_code == 400  # more than the lot
    assert bid(price_per_qtl=-5).status_code == 422
    assert bid().json()["replaced_your_earlier_bid"] is False
    assert bid(price_per_qtl=1620).json()["replaced_your_earlier_bid"] is True
    bids = [x for x in b.get(v["case_id"], as_=b.op).json()["bids"] if x["buyer_id"] == "WDEMO001"]
    assert [x["price_per_qtl"] for x in bids] == [1620]
    assert b.c.post(f"/api/buyer/lots/{pid}/bids", json={"mandi": "Davangere", "price_per_qtl": 1600,
                                                          "quantity_qtl": 20, "payment_delay_days": 2}).status_code == 401


def test_cafe_onboards_buyers_with_a_whitelisted_kind(b):
    r = b.c.post("/api/operator/buyers", json={"name": "Ravi Grains", "kind": "bank", "mandi": "Davangere"}, headers=b.op)
    assert r.status_code == 422
    r = b.c.post("/api/operator/buyers", json={"name": "<b>Ravi</b>", "mandi": "Davangere"}, headers=b.op)
    assert r.status_code == 422
    r = b.c.post("/api/operator/buyers", json={"name": "Ravi Grains", "kind": "fpo", "mandi": "Davangere"}, headers=b.op)
    k = {"authorization": f"Bearer {r.json()['buyer_key']}"}
    assert b.c.get("/api/buyer/me", headers=k).json()["name"] == "Ravi Grains"


# ------------------------------------------------------------------ listing validation (D11)


@pytest.mark.parametrize("lot,dues", [
    ({"home_mandi": "Mumbai APMC"}, None), ({"quantity_qtl": 0.001}, None), ({"quantity_qtl": 1500}, None),
    ({"reserve_price_per_qtl": -5}, None), ({"village_cluster": ""}, None), ({"crop": "cotton"}, None),
    ({}, {"principal_rupees": 1e12}), ({}, {"rate_pa": 1.2}), ({}, {"trader_id": "T99"}), ({}, {"trader_name": ""}),
])
def test_bad_listings_are_refused_at_the_door(b, lot, dues):
    body = listing(**lot)
    if dues:
        body["dues"] = {**body["dues"], **dues}
    r = b.c.post("/api/cases", json=body)
    assert r.status_code == 422, r.text


def test_loan_needs_cafe_cosign_and_payout_shows_the_split(b):
    v = b.create(listing())
    v = to_options(b, v["case_id"])
    cid = v["case_id"]
    v = b.reply(cid, {"intent": "store"}).json()
    assert v["state"] == "awaiting_farmer"  # farmer's yes alone does not pledge the crop
    v = b.c.post(f"/api/cases/{cid}/operator/cosign", headers=b.op).json()
    assert v["pending"]["kind"] == "loan_payout"
    p = v["pending"]
    assert p["to_farmer_paise"] + p["to_trader_paise"] == p["amount_paise"] and p["to_trader_paise"] > 0
    assert [a["utterance"] for a in v["approvals"] if a["by"] == "operator"] == ["cafe-davangere-01"]
    v = b.reply(cid, {"intent": "yes"}).json()
    assert v["state"] == "stored"


def test_cosign_without_a_loan_on_offer_is_refused(b):
    v = b.create(listing())
    r = b.c.post(f"/api/cases/{v['case_id']}/operator/cosign", headers=b.op)
    assert r.status_code == 400


def test_demo_clock_survives_a_restart(tmp_path):
    db = f"sqlite:///{tmp_path / 'clock.db'}"
    kw = dict(price_book=PriceBook(DEMO_PRICES, {"maize": "test"}), ranges=FLAT, voice_enabled=False, demo=True)
    with TestClient(create_app(db, **kw)) as c:
        k = {"authorization": f"Bearer {c.post('/api/demo/session').json()['demo_key']}"}
        c.post("/api/demo/advance", json={"minutes": 600}, headers=k).raise_for_status()
    with TestClient(create_app(db, **kw)) as c:
        assert c.get("/api/health").json()["demo_offset_min"] == 600
