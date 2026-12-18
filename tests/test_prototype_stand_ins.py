"""Prototype mode (the switches bele.seed.create_seeded_app sets): one person can finish any role's path alone.
Short pickup lead, a round that waits for a person who is visiting, a sample farmer who answers, and the rest of a
lot sold in part. None of it is on without its switch."""

import json
from datetime import datetime

import pytest
from fastapi.testclient import TestClient
from test_api import FLAT
from test_roles import Stage

from bele.adapters.simulated import PriceBook
from bele.api.app import create_app
from bele.repos.store import ServerStore
from bele.wiring import DEMO_PRICES

SWITCHES = {"BELE_DEAL_LOCK": "1", "BELE_BID_ROUND_MINUTES": "1", "BELE_SIM_PAYIN_SECONDS": "20",
            "BELE_PICKUP_LEAD_MINUTES": "1", "BELE_STAND_IN": "1", "BELE_STAND_IN_THREAD": "0"}


@pytest.fixture()
def st(tmp_path, monkeypatch):
    for k, v in SWITCHES.items():
        monkeypatch.setenv(k, v)
    app = create_app(f"sqlite:///{tmp_path / 'proto.db'}", price_book=PriceBook(DEMO_PRICES, {"maize": "t"}),
                     ranges=FLAT, voice_enabled=False, demo=True)
    with TestClient(app) as c:
        yield Stage(c)


def closes(st, cid):
    return datetime.fromisoformat(st.c.get(f"/api/cases/{cid}", headers=st.farmer[cid]).json()["bid_round_closes_at"])


def test_a_person_alone_sells_to_paid_in_minutes_and_knows_where_the_rest_is(st):
    clock = st.app.state.clock
    cid = st.list_lot(dues=False)
    st.reply(cid, {"intent": "yes"})
    clock.advance(1.1)
    v = st.c.get(f"/api/cases/{cid}", headers=st.farmer[cid]).json()
    assert v["pending"]["kind"] == "choose"
    st.reply(cid, {"intent": "choose_option", "option": 1})
    v = st.reply(cid, {"intent": "yes"})
    for _ in range(8):  # the simulated buyer pays, the truck loads a minute after booking, the slip is read
        clock.advance(0.5)
        v = st.c.get(f"/api/cases/{cid}", headers=st.farmer[cid]).json()
        if (v.get("pending") or {}).get("kind") == "payout":
            break
    assert v["pending"]["kind"] == "payout", v["state"]
    assert st.reply(cid, {"intent": "yes"})["state"] == "paid"
    assert v["rest"] is None  # the whole lot was in the sale


def test_the_round_waits_for_a_person_who_is_visiting_then_closes_a_minute_after_his_bid(st):
    c, clock = st.c, st.app.state.clock
    cid = st.list_lot(dues=False)
    st.reply(cid, {"intent": "yes"})
    first = closes(st, cid)
    pid = st.app.state.keys.public_lot_id(cid)
    vid = c.post(f"/api/deal/lots/{pid}/visit", headers=st.buyer).json()["visit_id"]
    assert (closes(st, cid) - first).total_seconds() >= 230  # at least five minutes from the ask
    clock.advance(2)  # past the first minute: still open
    assert c.get(f"/api/cases/{cid}", headers=st.farmer[cid]).json()["state"] == "bidding"
    assert c.post(f"/api/deal/cases/{cid}/visits/{vid}/answer", headers=st.farmer[cid], json={"allow": True}).status_code == 200
    assert c.post(f"/api/deal/lots/{pid}/visit/done", headers=st.buyer).status_code == 200
    d = c.post(f"/api/buyer/lots/{pid}/bids", headers=st.buyer, json={"mandi": "Davangere", "price_per_qtl": 1700,
               "quantity_qtl": 20, "payment_delay_days": 0, "pickup_by_buyer": False}).json()["deposit"]
    assert c.post("/api/deal/pay", headers=st.buyer, json={"reference": d["reference"], "method": "neft",
                                                           "amount_paise": d["amount_paise"]}).json()["bid_in_round"]
    left = (closes(st, cid) - clock.now()).total_seconds()
    assert 50 <= left <= 61  # his bid is in: one more minute, not five
    clock.advance(1.1)
    opts = c.get(f"/api/cases/{cid}", headers=st.farmer[cid]).json()["pending"]["options"]
    assert any(o["price_per_qtl"] == 1700 for o in opts)
    # the lot is a person's: the stand-in never answers for him
    st.app.state.stand_in_tick()
    assert c.get(f"/api/cases/{cid}", headers=st.farmer[cid]).json()["pending"]["kind"] == "choose"


def test_a_sample_farmer_takes_the_best_offer_when_a_person_has_bid_and_is_marked_simulated(st):
    c, clock, app = st.c, st.app.state.clock, st.app
    cid = st.list_lot(dues=False)
    st.reply(cid, {"intent": "yes"})
    ServerStore(app.state.agent.store.engine).put("seed_farmers", json.dumps([app.state.agent.view(cid).farmer_id]))
    pid = app.state.keys.public_lot_id(cid)
    assert c.post(f"/api/deal/lots/{pid}/visit", headers=st.buyer).json()["status"] == "allowed"
    c.post(f"/api/deal/lots/{pid}/visit/done", headers=st.buyer)
    d = c.post(f"/api/buyer/lots/{pid}/bids", headers=st.buyer, json={"mandi": "Davangere", "price_per_qtl": 1900,
               "quantity_qtl": 20, "payment_delay_days": 0, "pickup_by_buyer": False}).json()["deposit"]
    c.post("/api/deal/pay", headers=st.buyer, json={"reference": d["reference"], "method": "neft", "amount_paise": d["amount_paise"]})
    clock.advance(1.1)
    app.state.stand_in_tick()  # chooses
    app.state.stand_in_tick()  # confirms
    v = app.state.agent.view(cid)
    assert v.chosen and v.state.value == "awaiting_funds"
    assert next(r for r in v.ranking if r["bid_id"] == v.chosen["bid_id"])["price_per_qtl"] == 1900
    marks = [e for e in v.events if e.type == "stand_in"]
    assert len(marks) == 2 and all(e.simulated for e in marks)
    row = next(r for r in c.get("/api/deal/buyer", headers=st.buyer).json() if r["lot_id"] == pid)
    assert row["bid"]["status"] == "won"


def test_the_rest_of_a_lot_sold_in_part_is_listed_once_as_its_own_lot(st):
    c, clock = st.c, st.app.state.clock
    r = c.post("/api/cases", headers=st.person("9845099001"), json={"lot": {"crop": "maize", "quantity_qtl": 5000, "home_mandi": "Davangere",
                                                               "village_cluster": "Kurki"}})
    assert r.status_code == 200, r.text
    cid, fk = r.json()["case_id"], {"authorization": f"Bearer {r.json()['farmer_key']}"}
    c.post(f"/api/cases/{cid}/reply", headers=fk, json={"intent": "yes"})
    assert c.post(f"/api/cases/{cid}/rest", headers=fk).status_code == 409  # nothing chosen yet
    clock.advance(1.1)
    v = c.get(f"/api/cases/{cid}", headers=fk).json()
    c.post(f"/api/cases/{cid}/reply", headers=fk, json={"intent": "choose_option", "option": 1})
    v = c.post(f"/api/cases/{cid}/reply", headers=fk, json={"intent": "yes"}).json()
    rest = v["rest"]
    assert rest["listed_qtl"] == 5000 and rest["sold_qtl"] + rest["rest_qtl"] == 5000 and rest["rest_case_id"] is None
    new = c.post(f"/api/cases/{cid}/rest", headers=fk).json()
    assert new["lot"]["quantity_qtl"] == rest["rest_qtl"] and new["case_id"] != cid and new["farmer_key"]
    again = c.post(f"/api/cases/{cid}/rest", headers=fk).json()
    assert again["case_id"] == new["case_id"]  # once: the second call hands back the same lot
    assert c.get(f"/api/cases/{cid}", headers=fk).json()["rest"]["rest_case_id"] == new["case_id"]
    assert c.post(f"/api/cases/{cid}/rest", headers=st.buyer).status_code in (401, 403)
