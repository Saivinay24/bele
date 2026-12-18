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
        self.people: dict[str, dict] = {}

    def person(self, phone=CANARY_PHONE, name="Basavaraj"):
        """A registered farmer: his number proved by the one-time code (the simulated SMS is read back in demo mode)."""
        if phone not in self.people:
            sms = self.c.post("/api/farmers/otp", json={"phone": phone}).json()["simulated_sms"]
            code = "".join(ch for ch in sms.split("code is ")[1][:6])
            r = self.c.post("/api/farmers/verify", json={"phone": phone, "code": code, "name": name})
            r.raise_for_status()
            self.people[phone] = {"x-bele-person": r.json()["person_key"]}
        return self.people[phone]

    def create(self, body, phone=CANARY_PHONE, extra=None):
        r = self.c.post("/api/cases", json=body, headers={**self.person(phone), **(extra or {})})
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


def listing(**lot):
    return {"utterance": f"call me on {CANARY_PHONE}",
            "lot": {"crop": "maize", "quantity_qtl": 20, "home_mandi": "Davangere", "village_cluster": "Mayakonda", **lot},
            "dues": {"trader_id": "T01", "trader_name": CANARY_NAME, "principal_rupees": CANARY_DUES,
                     "rate_pa": 0.24, "days_outstanding": 120}}


def consent(b, cid, tell="no"):
    """Yes to sharing the lot and noting the dues; then his own answer on whether the lender may be told."""
    v = b.reply(cid, {"intent": "yes"}).json()
    if v["pending"] and v["pending"]["kind"] == "tell_trader":
        v = b.reply(cid, {"intent": tell}).json()
    return v


def to_options(b, cid, tell="no"):
    consent(b, cid, tell)
    b.advance(400)
    v = b.get(cid).json()
    if v["state"] == "bidding":
        # Lot ids here are random, and each simulated buyer sits out a round one time in four by lot id. About one
        # lot in 200 draws fewer than two first-round bids; the agent then widens the radius once and runs a second
        # round (test_a_thin_first_round_widens_once...). Let that round close as well.
        b.advance(400)
        v = b.get(cid).json()
    return v


def sell(b, cid, option=1):
    """Name the offer, confirm it, then let the buyer pay in and the truck load."""
    v = b.reply(cid, {"intent": "choose_option", "option": option}).json()
    assert v["pending"]["kind"] == "confirm" and v["state"] == "awaiting_farmer"
    days = v["pending"]["option"]["payment_delay_days"]
    b.reply(cid, {"intent": "yes"}).raise_for_status()
    b.advance(60 * 24 * days + 1)
    b.advance(720)
    return b.get(cid).json()


def test_full_sell_flow_over_http(b):
    v = b.create(listing())
    assert v["state"] == "draft" and v["pending"]["kind"] == "consent"
    v = to_options(b, v["case_id"])
    assert v["state"] == "awaiting_farmer" and v["pending"]["kind"] == "choose"
    cid = v["case_id"]
    told = v["pending"]["options"][0]["in_hand_paise"]
    v = sell(b, cid)
    assert v["pending"]["kind"] == "payout"
    assert v["pending"]["to_farmer_paise"] == told  # what the button showed when he chose is what is paid
    s = v["settlement"]
    assert sum(p["paise"] for p in s["payouts"]) == s["gross_paise"]
    assert v["pending"]["to_farmer_paise"] == s["farmer_paise"]
    v = b.reply(cid, {"intent": "yes"}).json()
    assert v["state"] == "paid"


def test_yes_with_nothing_pending_is_refused_with_one_error_shape(b):
    v = b.create(listing())
    consent(b, v["case_id"])
    r = b.reply(v["case_id"], {"intent": "yes"})  # bidding: nothing to say yes to
    assert r.status_code == 400 and set(r.json()["error"]) == {"code", "message"}


def test_validation_errors_use_the_same_shape(b):
    r = b.c.post("/api/cases", json=listing(quantity_qtl=-1), headers=b.person())
    assert r.status_code == 422 and r.json()["error"]["code"] == "INVALID_INPUT" and "detail" not in r.json()


def test_unknown_case_is_404_everywhere(b):
    for r in (b.c.get("/api/cases/LNOPE", headers=b.op), b.c.post("/api/cases/LNOPE/relist", headers=b.op),
              b.c.post("/api/cases/LNOPE/operator/cosign", headers=b.op)):
        assert r.status_code == 404 and r.json()["error"]["code"] == "NOT_FOUND"


# ------------------------------------------------------------------ who may do what (D1, D8)


def test_only_the_farmers_own_key_can_read_or_answer_his_lot(b):
    v = b.create(listing())
    other = b.create(listing(), phone="9800000001")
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
    consent(b, cid)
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
    # review L7, L13: the Cafe operator's view of someone else's lot carries no debt, no bids, no farmer id
    for text in (b.get(cid, as_=b.op).text, b.c.get("/api/cases", headers=b.op).text):
        for canary in (CANARY_NAME, CANARY_PHONE, str(CANARY_DUES), "Mayakonda", "1600", "farmer_id", "dues"):
            assert canary not in text, f"{canary} visible to the Cafe operator"


def test_bids_are_bounded_and_one_per_buyer(b):
    v = b.create(listing())
    consent(b, v["case_id"])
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
    bids = [x for x in b.c.app.state.agent.view(v["case_id"]).bids if x["buyer_id"] == "WDEMO001"]
    assert [x["price_per_qtl"] for x in bids] == [1620]
    # sealed means sealed (review L7): while the round is open neither the Cafe nor the farmer's own screen
    # shows a price, so there is nothing to pass to a late bidder
    assert "bids" not in b.get(v["case_id"], as_=b.op).json()
    mine = b.get(v["case_id"]).json()
    assert mine["state"] == "bidding" and mine["bids"] and all(x["price_per_qtl"] is None for x in mine["bids"])
    assert "1620" not in b.get(v["case_id"]).text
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
    ({"home_mandi": "Mumbai APMC"}, None), ({"quantity_qtl": 0.001}, None), ({"quantity_qtl": 15000}, None),
    ({"reserve_price_per_qtl": -5}, None), ({"village_cluster": ""}, None), ({"crop": "cotton"}, None),
    ({}, {"principal_rupees": 1e12}), ({}, {"rate_pa": 1.2}), ({}, {"trader_id": "T99"}), ({}, {"trader_name": ""}),
])
def test_bad_listings_are_refused_at_the_door(b, lot, dues):
    body = listing(**lot)
    if dues:
        body["dues"] = {**body["dues"], **dues}
    r = b.c.post("/api/cases", json=body, headers=b.person())
    assert r.status_code == 422, r.text


def test_loan_needs_cafe_cosign_and_payout_shows_the_split(b):
    v = b.create(listing())
    v = to_options(b, v["case_id"])
    cid = v["case_id"]
    # review L8: the operator is a witness, so he cannot sign before the farmer has said yes to the loan
    assert b.c.post(f"/api/cases/{cid}/operator/cosign", headers=b.op).status_code == 400
    v = b.reply(cid, {"intent": "store"}).json()
    assert v["pending"]["kind"] == "confirm" and v["pending"]["action"] == "store"  # named, not yet agreed
    assert "does not guarantee the loan" in v["last_message_en"]
    assert b.c.post(f"/api/cases/{cid}/operator/cosign", headers=b.op).status_code == 400
    v = b.reply(cid, {"intent": "yes"}).json()
    assert v["state"] == "awaiting_farmer"  # farmer's yes alone does not pledge the crop
    r = b.c.post(f"/api/cases/{cid}/operator/cosign", headers=b.op)
    assert r.status_code == 200 and "approvals" not in r.json()  # the operator gets his need-to-know view back
    v = b.get(cid).json()
    assert v["pending"]["kind"] == "loan_payout"
    p = v["pending"]
    assert p["to_farmer_paise"] + p["to_trader_paise"] == p["amount_paise"] and p["to_trader_paise"] > 0
    assert [a["utterance"] for a in v["approvals"] if a["by"] == "operator"] == ["witness, not guarantor: cafe-davangere-01"]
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


# ------------------------------------------------------------------ after the 9 Dec jury review


def test_listing_needs_a_number_proved_by_a_one_time_code(b):
    """Review 2.1: anyone could list a lot in a farmer's name by putting his id in the body."""
    assert b.c.post("/api/cases", json=listing()).status_code == 401
    assert b.c.post("/api/cases", json=listing(), headers=b.op).status_code == 401  # the Cafe alone cannot list for him
    assert b.c.post("/api/cases", json=listing(), headers={"x-bele-person": "person.FAKE.0123"}).status_code == 401
    b.c.post("/api/farmers/otp", json={"phone": "9811122233"}).raise_for_status()
    bad = b.c.post("/api/farmers/verify", json={"phone": "9811122233", "code": "000000", "name": "X Y"})
    assert bad.status_code == 403 and bad.json()["error"]["code"] == "BAD_CODE"
    v = b.create({**listing(), "farmer_id": "F-someone-else"}, phone="9811122233")
    fid = b.c.app.state.agent.view(v["case_id"]).farmer_id
    assert fid != "F-someone-else" and fid.startswith("F") and "9811122233" not in fid  # from the key, and hashed
    assert v["payee_name"] == "Basavaraj"


def test_one_time_code_locks_after_five_wrong_tries(b):
    sms = b.c.post("/api/farmers/otp", json={"phone": "9822233344"}).json()["simulated_sms"]
    code = sms.split("code is ")[1][:6]
    wrong = "000000" if code != "000000" else "111111"
    for _ in range(5):
        assert b.c.post("/api/farmers/verify", json={"phone": "9822233344", "code": wrong, "name": "A B"}).status_code == 403
    r = b.c.post("/api/farmers/verify", json={"phone": "9822233344", "code": code, "name": "A B"})
    assert r.status_code == 403 and "too many" in r.json()["error"]["message"]


def test_the_simulated_sms_is_not_handed_out_when_demo_is_off(tmp_path):
    app = create_app(f"sqlite:///{tmp_path / 'off2.db'}", price_book=PriceBook(DEMO_PRICES, {"maize": "test"}),
                     ranges=FLAT, voice_enabled=False, demo=False)
    with TestClient(app) as c:
        r = c.post("/api/farmers/otp", json={"phone": "9833344455"}).json()
        assert r == {"sent": True, "sms_gateway": "simulated", "registered": False}


def test_the_lender_is_told_only_on_the_farmers_yes_over_http(b):
    v = b.create(listing())
    cid = v["case_id"]
    v = b.reply(cid, {"intent": "yes"}).json()
    assert v["state"] == "ask_trader" and v["pending"]["kind"] == "tell_trader"
    assert not any(e["type"] in ("trader_dues_asked", "bids_invited") for e in v["events"])
    v = b.reply(cid, {"intent": "no"}).json()
    assert v["state"] == "bidding" and v["last_look"] == "declined"
    assert not any(e["type"] == "trader_dues_asked" for e in v["events"])
    # buyers see the rules they bid under. The last-look rule is the same on every lot: whether THIS farmer has a
    # lender is not something a buyer is told
    t = b.c.get("/api/buyer/lots", headers=b.buyer).json()[0]["terms"]
    assert t["pay_before_pickup"] is True and t["moisture_base_pct"] == 14.0 and "last_look_by_lender" not in t
    assert t["last_look"] == {"possible_on_any_lot": True, "beat_by_per_qtl": 10.0}


def test_a_lenders_claim_lodged_at_the_cafe_is_put_to_the_farmer(b):
    """Review 1.3, L10: a farmer could drop his debt and keep the whole sale."""
    assert b.c.post("/api/operator/claims", json={"farmer_phone": "9844455566", "trader_id": "T01", "total_rupees": 22000},
                    headers=b.farmer.get("x", {})).status_code == 401
    b.c.post("/api/operator/claims", json={"farmer_phone": "9844455566", "trader_id": "T01", "total_rupees": 22000},
             headers=b.op).raise_for_status()
    body = listing()
    body["dues"] = None
    v = b.create(body, phone="9844455566")
    assert v["dues"]["source"] == "trader_claim"
    assert "has told the JanAI Cafe that you owe him ₹22,000" in v["last_message_en"]
    v = to_options(b, v["case_id"])
    assert v["pending"]["options"][0]["to_trader_paise"] == 2200000


def test_a_thin_first_round_widens_once_and_still_reaches_the_offers(b, monkeypatch):
    """The cause of a test that failed about one full run in ten: any lot whose random id drew fewer than two
    first-round bids was still in its second, wider round when the test looked for offers (`pending` was None).
    Lot L8516AEE1 is such a lot: one bid from the six buyers within 60 km."""
    from types import SimpleNamespace

    import bele.agent.orchestrator as orchestrator
    monkeypatch.setattr(orchestrator.uuid, "uuid4", lambda: SimpleNamespace(hex="8516aee1" + "0" * 24))
    v = b.create(listing())
    cid = v["case_id"]
    assert cid == "L8516AEE1"
    monkeypatch.undo()
    consent(b, cid)
    b.advance(400)
    v = b.get(cid).json()
    rounds = [e["data"] for e in v["events"] if e["type"] == "bids_invited"]
    assert v["state"] == "bidding" and v["pending"] is None  # not offers yet: the first round was too thin to rank
    assert [r["radius_km"] for r in rounds] == [60.0, 120.0]  # widened once
    assert sum(e["type"] == "bid_received" for e in v["events"][:next(i for i, e in enumerate(v["events"]) if e["type"] == "bids_invited" and e["data"]["round"] == 2)]) == 1
    b.advance(400)
    v = b.get(cid).json()
    assert v["state"] == "awaiting_farmer" and v["pending"]["kind"] == "choose"


def test_the_offers_helper_follows_a_widened_round(b, monkeypatch):
    """With the helper as it was (one wait, then read) this lot gave `pending` None and every test built on it failed."""
    from types import SimpleNamespace

    import bele.agent.orchestrator as orchestrator
    monkeypatch.setattr(orchestrator.uuid, "uuid4", lambda: SimpleNamespace(hex="8516aee1" + "0" * 24))
    cid = b.create(listing())["case_id"]
    monkeypatch.undo()
    v = to_options(b, cid)
    assert cid == "L8516AEE1" and v["pending"]["kind"] == "choose"
    assert sum(e["type"] == "bids_invited" for e in v["events"]) == 2


def test_a_no_at_the_slip_holds_the_money_over_http(b):
    v = b.create(listing())
    cid = to_options(b, v["case_id"])["case_id"]
    v = sell(b, cid)
    v = b.reply(cid, {"intent": "no"}).json()
    assert v["state"] == "awaiting_payout_ok" and v["pending"]["held"] is True
    assert b.get(cid, as_=b.op).json()["needs_cafe"] == "farmer said no at the slip; money is held"
    v = b.reply(cid, {"intent": "yes"}).json()
    assert v["state"] == "paid" and v["trader_receipt"]["paid_paise"] > 0


def test_cancel_before_loading_over_http(b):
    v = b.create(listing())
    cid = to_options(b, v["case_id"])["case_id"]
    b.reply(cid, {"intent": "choose_option", "option": 1}).raise_for_status()
    v = b.reply(cid, {"intent": "yes"}).json()
    # a buyer who pays the same day is already in when we look: money in, truck being arranged. Either way the
    # crop has not been loaded, so he can still cancel
    assert v["state"] in ("awaiting_funds", "sell_arranging")
    assert v["pending"] == {**v["pending"], "kind": "waiting", "can_cancel": True}
    assert b.reply(cid, {"intent": "cancel"}, as_=b.op).status_code == 403  # only he can undo his own sale
    v = b.reply(cid, {"intent": "cancel"}).json()
    assert v["chosen"] is None and v["state"] in ("awaiting_farmer", "bidding")


def test_a_lot_listed_on_the_cafes_device_is_flagged_as_assisted(b):
    v = b.create(listing(), phone="9855566677", extra=b.op)
    assert v["assisted_by"] == "cafe-davangere-01"
    row = [x for x in b.c.get("/api/cases", headers=b.op).json() if x["case_id"] == v["case_id"]][0]
    assert row["assisted"] is True
    # the operator still cannot answer for him: every yes needs the lot key issued to the farmer's verified number
    assert b.reply(v["case_id"], {"intent": "yes"}, as_=b.op).status_code == 403


def test_demo_ids_make_the_first_lot_repeatable(tmp_path, monkeypatch):
    """BELE_DEMO_IDS: a fresh database replays the same lot id, so the stage demo shows the figures the deck quotes.
    After a restart on the same database an id already used is skipped, not reused."""
    monkeypatch.setenv("BELE_DEMO_IDS", "694")
    ids = []
    for db in ("a.db", "b.db", "a.db"):
        app = create_app(f"sqlite:///{tmp_path / db}", price_book=PriceBook(DEMO_PRICES, {"maize": "test"}),
                         ranges=FLAT, voice_enabled=False, demo=True)
        with TestClient(app) as c:
            ids.append(Bele(c).create(listing())["case_id"])
    assert ids[0] == ids[1] == "LB3F96A64"
    assert ids[2] != ids[0]


def _app(path):
    return create_app(f"sqlite:///{path}", price_book=PriceBook(DEMO_PRICES, {"maize": "test"}), ranges=FLAT,
                      voice_enabled=False, demo=True)


def test_keys_from_before_the_demo_data_was_replaced_do_not_open_the_new_lots(tmp_path, monkeypatch):
    """12 Dec audit: one BELE_SECRET and repeatable lot ids gave the first lot after a reset the id, and so the
    farmer key, of the first lot before it. A phone that had run the demo earlier could answer for the new lot."""
    monkeypatch.setenv("BELE_SECRET", "one-secret-for-both")
    monkeypatch.setenv("BELE_DEMO_IDS", "694")
    with TestClient(_app(tmp_path / "before.db")) as c:
        a = Bele(c)
        old = a.create(listing())
        old_key, old_person = a.farmer[old["case_id"]], a.person()
        assert a.reply(old["case_id"], {"intent": "yes"}).status_code == 200
    # the same database opened again (a restart mid-sale): his key still works
    with TestClient(_app(tmp_path / "before.db")) as c:
        assert c.get(f"/api/cases/{old['case_id']}", headers=old_key).status_code == 200
    with TestClient(_app(tmp_path / "after.db")) as c:
        b = Bele(c)
        new = b.create(listing(), phone="9811111111")
        assert new["case_id"] == old["case_id"]  # repeatable ids: the same lot id again
        assert c.get(f"/api/cases/{new['case_id']}", headers=old_key).status_code == 401
        assert c.post(f"/api/cases/{new['case_id']}/reply", json={"intent": "yes"}, headers=old_key).status_code == 401
        assert b.get(new["case_id"]).json()["state"] == "draft"  # nobody answered for him
        # the old phone is sent back to the one-time code, in the words the web app recovers from
        r = c.post("/api/cases", json=listing(), headers=old_person)
        assert r.status_code == 401 and "one-time code" in r.json()["error"]["message"]


def test_a_no_at_the_read_back_is_answered_and_the_lot_can_be_put_right(b):
    """A no at the read-back is never a dead end: Bele says nothing was shared, the farmer corrects the lot (his own
    debt figure too) while it is still a draft, hears it read back again, and only his fresh yes sends it out."""
    v = b.create(listing(trader_quote_per_qtl=5))
    cid = v["case_id"]
    v = b.reply(cid, {"intent": "no"}).json()
    assert v["state"] == "draft" and v["pending"]["kind"] == "consent"
    types = [e["type"] for e in v["events"]]
    assert types[-1] == "said" and "consent_declined" in types
    assert not any(t == "bids_invited" for t in types)  # nothing went to buyers
    body = listing(trader_quote_per_qtl=1500, quantity_qtl=30)
    body["dues"]["principal_rupees"] = 40000
    r = b.c.post(f"/api/cases/{cid}/lot", json=body, headers=b.farmer[cid])
    assert r.status_code == 200, r.text
    v = r.json()
    assert v["state"] == "draft" and v["pending"]["kind"] == "consent"
    assert v["lot"]["quantity_qtl"] == 30 and v["lot"]["trader_quote_per_qtl"] == 1500
    assert v["dues"]["principal_rupees"] == 40000
    assert v["events"][-1]["type"] == "said"  # read back again
    # another farmer's key cannot correct it
    assert b.c.post(f"/api/cases/{cid}/lot", json=body, headers=b.buyer).status_code in (401, 403)
    v = consent(b, cid)
    assert v["state"] in ("bidding", "ask_trader")
    # once it has gone to buyers it can no longer be changed
    assert b.c.post(f"/api/cases/{cid}/lot", json=body, headers=b.farmer[cid]).status_code == 400
