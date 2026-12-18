"""The deal lock (levels/deal, docs/levels/DEAL.md): field visit, binding bid with an earnest deposit paid into the sale's
virtual account, the registered buyer's pay-in only through the simulated bank, in full per load, walking away and not
paying (deposit to the farmer, standby offered), deposit release rules, ledger conservation, payment method limits,
multi-load lots, privacy, and the switch off leaving everything as it was. Fixed ranges, voice off, no key."""
from __future__ import annotations

import re

import pytest
from fastapi.testclient import TestClient
from test_api import CANARY_DUES, CANARY_NAME, CANARY_PHONE, FLAT
from test_roles import FARMER_CANARY, MY_PRICE, H, Stage

from bele import constants as C
from bele.adapters.simulated import PriceBook
from bele.api.app import create_app
from bele.levels.deal import ledger as L
from bele.levels.deal import load_plan, method_rows
from bele.levels.deal import params as P
from bele.wiring import DEMO_PRICES

RIVAL_PRICE = 2201.0


def make(tmp_path, name="deal.db", on=True):
    return create_app(f"sqlite:///{tmp_path / name}", price_book=PriceBook(DEMO_PRICES, {"maize": "test"}), ranges=FLAT,
                      voice_enabled=False, demo=True, deal_lock=on)


@pytest.fixture()
def st(tmp_path):
    with TestClient(make(tmp_path)) as c:
        yield Stage(c)


def open_lot(st, qty=20, dues=False, phone=CANARY_PHONE):
    cid = st.list_lot(phone=phone, qty=qty, dues=dues)
    v = st.reply(cid, {"intent": "yes"})
    if v["pending"] and v["pending"]["kind"] == "tell_trader":
        st.reply(cid, {"intent": "no"})
    assert st.view(cid).state.value == "bidding"
    return cid, st.app.state.keys.public_lot_id(cid)


def rival(st, name="Rival Deal Traders"):
    r = st.c.post("/api/operator/buyers", headers=st.op, json={"name": name, "kind": "trader", "mandi": "Davangere"})
    r.raise_for_status()
    return H(r.json()["buyer_key"])


def visit(st, cid, pid, buyer):
    r = st.c.post(f"/api/deal/lots/{pid}/visit", headers=buyer)
    assert r.status_code == 200 and r.json()["status"] == "requested", r.text
    vid = r.json()["visit_id"]
    r = st.c.post(f"/api/deal/cases/{cid}/visits/{vid}/answer", json={"allow": True}, headers=st.farmer[cid])
    assert r.json() == {"status": "allowed"}, r.text
    assert st.c.post(f"/api/deal/lots/{pid}/visit/done", headers=buyer).json() == {"status": "done"}
    return vid


def bid(st, pid, buyer, price=MY_PRICE, qty=20, delay=0):
    return st.c.post(f"/api/buyer/lots/{pid}/bids", headers=buyer, json={
        "mandi": "Davangere", "price_per_qtl": price, "quantity_qtl": qty, "payment_delay_days": delay,
        "pickup_by_buyer": False})


def pay(st, buyer, ref, amount, method="neft"):
    return st.c.post("/api/deal/pay", headers=buyer, json={"reference": ref, "method": method, "amount_paise": amount})


def binding_bid(st, cid, pid, buyer, price=MY_PRICE, qty=20, delay=0):
    visit(st, cid, pid, buyer)
    r = bid(st, pid, buyer, price, qty, delay)
    assert r.status_code == 200, r.text
    d = r.json()["deposit"]
    assert r.json()["binding"] is True and d["due"] is True and r.json()["in_round"] is False
    p = pay(st, buyer, d["reference"], d["amount_paise"])
    assert p.status_code == 200 and p.json()["paid"] is True and p.json()["bank"]["simulated"] is True, p.text
    return d


def to_options(st, cid):
    st.advance(400)
    if st.view(cid).state.value == "bidding":
        st.advance(400)
    return st.options(cid)


def mine(st, buyer, pid):
    rows = st.c.get("/api/deal/buyer", headers=buyer).json()
    return next(r for r in rows if r["lot_id"] == pid)


def replay(st, cid):
    return st.app.state.deal.replay(st.view(cid))


def numbers(x):
    """Every number anywhere in a JSON value."""
    if isinstance(x, dict):
        return [n for v in x.values() for n in numbers(v)]
    if isinstance(x, list):
        return [n for v in x for n in numbers(v)]
    return [x] if isinstance(x, (int, float)) and not isinstance(x, bool) else []


def earnest(price, qty):
    return max(P.EARNEST_MIN_PAISE, int(round(price * qty * 100 * P.EARNEST_PCT)))


# ---------------------------------------------------------------- the full single-load sale, registered buyer

def test_a_registered_buyer_buys_end_to_end_under_the_deal_lock(st):
    assert st.c.get("/api/meta").json()["features"]["deal_lock"] is True
    cid, pid = open_lot(st)
    r = bid(st, pid, st.buyer)
    assert r.status_code == 409 and r.json()["error"]["code"] == "VISIT_FIRST"
    vid = st.c.post(f"/api/deal/lots/{pid}/visit", headers=st.buyer).json()["visit_id"]
    assert st.c.post(f"/api/deal/lots/{pid}/visit", headers=st.buyer).json()["error"]["code"] == "ALREADY_ASKED"
    row = mine(st, st.buyer, pid)
    assert row["visit"] == {"visit_id": vid, "status": "requested", "village_cluster": None}
    assert any(e.type == "said" and e.data.get("deal") == "buyer_deal_visit_asked" for e in st.view(cid).events)
    assert st.c.post(f"/api/deal/lots/{pid}/visit/done", headers=st.buyer).status_code == 409  # not allowed yet
    assert st.c.post(f"/api/deal/cases/{cid}/visits/{vid}/answer", json={"allow": True},
                     headers=st.farmer[cid]).json() == {"status": "allowed"}
    assert mine(st, st.buyer, pid)["visit"]["village_cluster"] == "Mayakonda"  # only now, only to him
    assert st.c.post(f"/api/deal/lots/{pid}/visit/done", headers=st.buyer).json() == {"status": "done"}

    r = bid(st, pid, st.buyer).json()
    dep = r["deposit"]
    assert dep["amount_paise"] == earnest(MY_PRICE, 20) and dep["virtual_account"]["simulated"] is True
    assert not [b for b in st.view(cid).bids if b["buyer_id"] == "WDEMO001"]  # not in the round before the deposit
    assert mine(st, st.buyer, pid)["next"]["what"] == "pay_deposit"
    p = pay(st, st.buyer, dep["reference"], dep["amount_paise"] - 1)
    assert p.status_code == 422 and p.json()["error"]["code"] == "PART_PAYMENT"
    p = pay(st, st.buyer, dep["reference"], dep["amount_paise"], method="upi")
    assert p.status_code == 422 and p.json()["error"]["code"] == "METHOD_LIMIT"
    assert pay(st, st.buyer, dep["reference"], dep["amount_paise"]).json()["paid"] is True
    assert pay(st, st.buyer, dep["reference"], dep["amount_paise"]).json()["error"]["code"] == "ALREADY_PAID"
    assert [b["binding"] for b in st.view(cid).bids if b["buyer_id"] == "WDEMO001"] == [True]
    assert mine(st, st.buyer, pid)["bid"]["status"] == "in_round"
    # while his bid is in the sealed round his row says when the round closes, and no longer once it has
    assert mine(st, st.buyer, pid)["round_closes_at"] == st.view(cid).bid_round_closes_at.isoformat(timespec="seconds")

    opts = to_options(st, cid)
    st.choose(cid, opts)
    v = st.view(cid)
    assert v.state.value == "awaiting_funds" and not (v.funds or {}).get("received")  # no simulator pay-in for him
    st.advance(30)
    assert st.view(cid).state.value == "awaiting_funds"
    row = mine(st, st.buyer, pid)
    assert row["bid"]["status"] == "won" and row["deposit"]["state"] == "held" and row["can_walk"] is True
    assert row["round_closes_at"] is None
    [load] = row["loads"]
    assert load["state"] == "due" and load["amount_paise"] == v.funds["amount_paise"] and row["next"]["what"] == "pay_load"
    p = pay(st, st.buyer, load["reference"], load["amount_paise"] - 100)
    assert p.status_code == 422 and p.json()["error"]["code"] == "PART_PAYMENT"
    p = pay(st, st.buyer, load["reference"], load["amount_paise"], method="cash_bc")  # Rs 44,260: above the BC cap
    assert p.status_code == 422 and p.json()["error"]["code"] == "METHOD_LIMIT"
    assert "Domestic Money Transfer" in p.json()["error"]["message"]
    p = pay(st, st.buyer, load["reference"], load["amount_paise"], method="imps")
    assert p.status_code == 200 and p.json()["lot_moving"] is True
    v = st.view(cid)
    assert v.state.value == "sell_arranging" and v.funds["received"] and v.truck  # moved at once, no clock tick
    assert v.funds["utr"] == p.json()["utr"]
    assert mine(st, st.buyer, pid)["loads"][0]["state"] == "truck_booked"

    st.advance(60 * C.PICKUP_LEAD_HOURS + 1)
    assert st.view(cid).state.value == "awaiting_payout_ok"
    st.reply(cid, {"intent": "yes"})
    v = st.view(cid)
    assert v.state.value == "paid"
    rp = replay(st, cid)
    assert L.check(rp.lines, finished=True) == []
    assert rp.released["WDEMO001"] == "delivered" and rp.hold["WDEMO001"] == 0
    row = mine(st, st.buyer, pid)
    assert row["deposit"]["state"] == "released" and row["loads"][0]["state"] == "delivered" and row["next"] is None
    f = st.c.get(f"/api/deal/case/{cid}", headers=st.farmer[cid]).json()
    assert f["buyer"]["deposit_state"] == "released" and f["forfeits_to_you_paise"] == 0
    assert f["loads"][0]["state"] == "delivered" and all(x["text"] for x in f["ledger"])
    from bele.levels.escrow import ledger as EL

    assert EL.check(st.app.state.escrow.sync()) == []  # the held-payments ledger beside the slip still balances


def test_cash_refused_at_two_lakh_names_section_269st(st):
    rows = {r["method"]: r for r in method_rows(2_00_000_00)}
    assert not rows["cash_branch"]["available"] and "269ST" in rows["cash_branch"]["reason"]
    assert not rows["cash_bc"]["available"] and "269ST" in rows["cash_bc"]["reason"]
    assert rows["rtgs"]["available"] and rows["imps"]["available"] and rows["neft"]["available"]
    small = {r["method"]: r for r in method_rows(40_000_00)}
    assert small["cash_branch"]["available"] and not small["cash_bc"]["available"] and not small["rtgs"]["available"]
    big = {r["method"]: r for r in method_rows(6_00_000_00)}
    assert not big["imps"]["available"] and big["rtgs"]["available"]
    assert not {r["method"]: r for r in method_rows(1_000_00, sale_total=3_00_000_00)}["cash_branch"]["available"]
    assert all(r["method"] != "upi" or (not r["available"] and r["reason"]) for r in method_rows(50_00))
    r = st.c.get("/api/deal/methods", params={"amount_paise": 2_00_000_00}, headers=st.buyer).json()
    assert {m["method"] for m in r["methods"]} == {"neft", "rtgs", "imps", "cash_branch", "cash_bc", "upi"}
    assert st.c.get("/api/deal/methods", params={"amount_paise": 100}).status_code == 401


# ---------------------------------------------------------------- walk away, no pay, cancel after paying

def two_bidders(st, delay=0):
    """Two registered buyers visit, bid and pay their deposits; the farmer picks the demo buyer (the higher bid)."""
    other = rival(st)
    cid, pid = open_lot(st, dues=True)
    binding_bid(st, cid, pid, st.buyer, MY_PRICE, delay=delay)
    binding_bid(st, cid, pid, other, RIVAL_PRICE, delay=delay)
    st.choose(cid, to_options(st, cid))
    assert st.view(cid).state.value == "awaiting_funds"
    return cid, pid, other


def test_at_the_farmers_yes_only_the_winner_and_the_standby_stay_held(st):
    cid, pid, other = two_bidders(st)
    rp = replay(st, cid)
    held = {b for b, a in rp.hold.items() if a > 0}
    assert held == {"WDEMO001", rp.standby} and rp.winner == "WDEMO001"
    assert rp.standby == next(b for b in rp.hold if b.startswith("W") and b != "WDEMO001")  # the rival, second best
    assert all(x.why == "not_chosen" for x in rp.lines if x.kind == "deposit_back")
    assert any(x.simulated for x in rp.lines if x.kind == "deposit_in")  # the simulated buyers' deposits, labelled
    assert mine(st, other, pid)["bid"]["status"] == "standby"
    load = mine(st, st.buyer, pid)["loads"][0]
    pay(st, st.buyer, load["reference"], load["amount_paise"]).raise_for_status()
    rp = replay(st, cid)
    assert rp.hold[rp.standby] == 0 and rp.released[rp.standby] == "standby_done"  # released when load 1 is paid
    assert rp.hold["WDEMO001"] > 0
    assert L.check(rp.lines) == []


def test_walking_away_forfeits_the_deposit_to_the_farmer_and_the_standby_is_offered(st):
    cid, pid, other = two_bidders(st)
    dep = earnest(MY_PRICE, 20)
    r = st.c.post(f"/api/deal/lots/{pid}/walk", headers=other)
    assert r.status_code == 404  # only the chosen buyer
    r = st.c.post(f"/api/deal/lots/{pid}/walk", headers=st.buyer)
    assert r.status_code == 200, r.text
    assert r.json()["forfeited_paise"] == dep and r.json()["to"] == "farmer"
    v = st.view(cid)
    assert v.state.value == "awaiting_farmer"
    types = [e.type for e in v.events]
    assert types.index("deal_forfeited") < types.index("standby_promoted")  # seller level's standby still runs
    said = [e for e in v.events if e.type == "said" and e.data.get("deal") == "buyer_deal_forfeit"]
    assert said and said[0].data["lang"] == v.lang and said[0].data["text"]
    f = st.c.get(f"/api/deal/case/{cid}", headers=st.farmer[cid]).json()
    assert f["forfeits_to_you_paise"] == dep and f["standby"]["held"] is True
    assert any(x["what"] == "deposit_forfeit" and x["amount_paise"] == dep for x in f["ledger"])
    row = mine(st, st.buyer, pid)
    assert row["bid"]["status"] == "forfeited" and row["deposit"]["state"] == "to_farmer"
    # the farmer's yes is still needed for the standby
    assert st.view(cid).chosen is None and st.c.get(f"/api/cases/{cid}", headers=st.farmer[cid]).json()["pending"]["kind"] == "choose"
    rp = replay(st, cid)
    assert L.check(rp.lines) == [] and sum(rp.balances().values()) == 0


def test_a_buyer_who_never_pays_loses_his_deposit_and_the_engine_recovery_runs(st):
    cid, pid, _other = two_bidders(st)
    dep = earnest(MY_PRICE, 20)
    st.advance(60 * (49 + C.SAME_DAY_PAYIN_HOURS))  # his same-day grace, then the reminders at 2, 24 and 48 hours
    v = st.view(cid)
    rec = [e.data["what"] for e in v.events if e.type == "recovery"]
    assert "buyer_no_funds" in rec
    lost = [e.data for e in v.events if e.type == "deal_forfeited"]
    assert lost and lost[0]["buyer_id"] == "WDEMO001" and lost[0]["deposit_paise"] == dep
    assert not [e for e in v.events if e.type == "funds_received" and e.actor == "buyer:WDEMO001"]
    rp = replay(st, cid)
    assert rp.forfeited["WDEMO001"] == dep and L.check(rp.lines) == []


def test_cancelling_through_the_held_payments_route_after_paying_also_forfeits(st):
    cid, pid, _other = two_bidders(st)
    load = mine(st, st.buyer, pid)["loads"][0]
    pay(st, st.buyer, load["reference"], load["amount_paise"]).raise_for_status()
    r = st.c.post(f"/api/escrow/buyer/{pid}/cancel", headers=st.buyer)
    assert r.status_code == 200, r.text
    v = st.view(cid)
    assert [e.data["buyer_id"] for e in v.events if e.type == "deal_forfeited"] == ["WDEMO001"]
    rp = replay(st, cid)
    assert rp.va == 0 and L.check(rp.lines) == []  # his pay-in went back; only the deposit went to the farmer
    assert rp.balances()[f"farmer:{cid}"] == earnest(MY_PRICE, 20)


def test_a_replaced_bid_tops_up_or_part_releases_the_deposit(st):
    cid, pid = open_lot(st)
    binding_bid(st, cid, pid, st.buyer, MY_PRICE)
    r = bid(st, pid, st.buyer, MY_PRICE + 50).json()
    assert r["deposit"]["amount_paise"] == earnest(MY_PRICE + 50, 20) - earnest(MY_PRICE, 20) and not r["in_round"]
    pay(st, st.buyer, r["deposit"]["reference"], r["deposit"]["amount_paise"]).raise_for_status()
    r = bid(st, pid, st.buyer, MY_PRICE - 100).json()
    assert r["in_round"] is True and r["deposit"]["due"] is False
    assert r["deposit"]["released_paise"] == earnest(MY_PRICE + 50, 20) - earnest(MY_PRICE - 100, 20)
    rp = replay(st, cid)
    assert rp.hold["WDEMO001"] == earnest(MY_PRICE - 100, 20) and L.check(rp.lines) == []
    assert [b["price_per_qtl"] for b in st.view(cid).bids if b["buyer_id"] == "WDEMO001"] == [MY_PRICE - 100]


def test_a_deposit_after_the_round_closed_is_refused(st):
    cid, pid = open_lot(st)
    visit(st, cid, pid, st.buyer)
    d = bid(st, pid, st.buyer).json()["deposit"]
    st.advance(400)
    r = pay(st, st.buyer, d["reference"], d["amount_paise"])
    assert r.status_code in (404, 409)
    assert not [b for b in st.view(cid).bids if b["buyer_id"] == "WDEMO001"]


# ---------------------------------------------------------------- multi-load

def loads_of(st, buyer, pid):
    return mine(st, buyer, pid)["loads"]


def states(st, buyer, pid):
    return [x["state"] for x in loads_of(st, buyer, pid)]


def pay_load(st, buyer, pid, n):
    x = loads_of(st, buyer, pid)[n - 1]
    r = pay(st, buyer, x["reference"], x["amount_paise"], method="rtgs" if x["amount_paise"] >= P.RTGS_MIN_PAISE else "neft")
    assert r.status_code == 200, r.text
    return x


def through_load(st, buyer, pid, n):
    """Pay load n, then let its truck come (it is weighed and loaded) and, for a load before the last, reach the buyer."""
    pay_load(st, buyer, pid, n)
    assert states(st, buyer, pid)[n - 1] == "truck_booked"
    st.advance(60 * C.PICKUP_LEAD_HOURS + 1)
    if n < len(loads_of(st, buyer, pid)):
        assert states(st, buyer, pid)[n - 1] == "picked_up"
        st.advance(60 * P.LOAD_TRANSIT_HOURS + 1)
        assert states(st, buyer, pid)[n - 1] == "delivered"


def test_a_150_quintal_lot_goes_truck_by_truck(st):
    assert load_plan(100, 2_21_300_00) == [(1, 2, 70.0, 1_54_910_00), (2, 2, 30.0, 66_390_00)]
    cid, pid = open_lot(st, qty=150)
    binding_bid(st, cid, pid, st.buyer, MY_PRICE, qty=150)
    st.choose(cid, to_options(st, cid))
    row = mine(st, st.buyer, pid)
    loads = row["loads"]
    assert [x["quantity_qtl"] for x in loads] == [70.0, 70.0, 10.0] and "truck by truck" in row["multi_load"]
    assert sum(x["amount_paise"] for x in loads) == st.view(cid).funds["amount_paise"]
    assert [x["state"] for x in loads] == ["due", "not_due", "not_due"] and loads[0]["due_at"] and not loads[1]["due_at"]
    assert row["next"]["what"] == "pay_load" and row["next"]["reference"] == loads[0]["reference"]
    # only the load due now can be paid, and only in full
    r = pay(st, st.buyer, loads[1]["reference"], loads[1]["amount_paise"])
    assert r.status_code == 409 and r.json()["error"]["code"] == "NOT_DUE"
    r = pay(st, st.buyer, loads[0]["reference"], loads[0]["amount_paise"] - 100)
    assert r.json()["error"]["code"] == "PART_PAYMENT"
    # load 1: paid, its truck at once, weighed and loaded at the slot, then it reaches the buyer; only then load 2 is due
    pay_load(st, st.buyer, pid, 1)
    assert states(st, st.buyer, pid) == ["truck_booked", "not_due", "not_due"]
    assert st.view(cid).state.value == "awaiting_funds" and st.view(cid).truck is None  # the engine's truck: not yet
    st.advance(60 * C.PICKUP_LEAD_HOURS + 1)
    assert states(st, st.buyer, pid) == ["picked_up", "not_due", "not_due"]
    st.advance(60 * P.LOAD_TRANSIT_HOURS + 1)
    assert states(st, st.buyer, pid) == ["delivered", "due", "not_due"]
    f = st.c.get(f"/api/deal/case/{cid}", headers=st.farmer[cid]).json()
    assert [x["state"] for x in f["loads"]] == ["delivered", "due", "not_due"] and f["loads"][0]["weighed_qtl"] == 70.0
    said = [e for e in st.view(cid).events if e.type == "said" and e.data.get("deal") == "buyer_deal_load_done"]
    assert said and said[0].data["lang"] == st.view(cid).lang
    through_load(st, st.buyer, pid, 2)
    assert states(st, st.buyer, pid) == ["delivered", "delivered", "due"]
    through_load(st, st.buyer, pid, 3)
    v = st.view(cid)
    assert v.state.value == "awaiting_payout_ok"
    trucks = [e.data for e in v.events if e.type == "deal_load_truck_booked"]
    assert [t["n"] for t in trucks] == [1, 2, 3] and len({t["booking_id"] for t in trucks}) == 3
    # one slip at the end, on the total weighed, with the three trucks' hire added up (settle() as for any lot)
    assert v.pickup["weighment_qtl"] == 150.0 and v.truck["transport_paise"] == sum(t["transport_paise"] for t in trucks)
    assert v.settlement["weighed_qtl"] == 150.0 and v.settlement["balanced"]
    assert [e.type for e in v.events].count("settlement_drafted") == 1
    st.reply(cid, {"intent": "yes"})
    assert st.view(cid).state.value == "paid" and states(st, st.buyer, pid) == ["delivered"] * 3
    assert L.check(replay(st, cid).lines, finished=True) == []
    assert replay(st, cid).released["WDEMO001"] == "delivered"


def test_walking_away_after_paying_load_one_refunds_it_and_forfeits_the_deposit(st):
    cid, pid = open_lot(st, qty=100)
    binding_bid(st, cid, pid, st.buyer, MY_PRICE, qty=100)
    st.choose(cid, to_options(st, cid))
    l1 = mine(st, st.buyer, pid)["loads"][0]
    pay(st, st.buyer, l1["reference"], l1["amount_paise"]).raise_for_status()
    r = st.c.post(f"/api/deal/lots/{pid}/walk", headers=st.buyer).json()
    assert r["refunded_paise"] == l1["amount_paise"] and r["forfeited_paise"] == earnest(MY_PRICE, 100)
    rp = replay(st, cid)
    assert rp.va == 0 and L.check(rp.lines) == []


def big_two_bidders(st):
    other = rival(st)
    cid, pid = open_lot(st, qty=150, dues=True)
    binding_bid(st, cid, pid, st.buyer, MY_PRICE, qty=150)
    binding_bid(st, cid, pid, other, RIVAL_PRICE, qty=150)
    st.choose(cid, to_options(st, cid))
    return cid, pid, other


def test_walking_away_after_load_one_keeps_it_sold_and_offers_the_rest_to_the_standby(st):
    cid, pid, other = big_two_bidders(st)
    through_load(st, st.buyer, pid, 1)
    l2 = pay_load(st, st.buyer, pid, 2)  # paid, truck booked, not loaded yet
    r = st.c.post(f"/api/deal/lots/{pid}/walk", headers=st.buyer)
    assert r.status_code == 200, r.text
    w = r.json()
    assert w["forfeited_paise"] == earnest(MY_PRICE, 150) and w["refunded_paise"] == l2["amount_paise"]
    assert w["loads_kept"]["loads"] == [1] and w["loads_kept"]["weighed_qtl"] == 70.0
    v = st.view(cid)
    assert v.state.value == "awaiting_farmer" and v.lot.quantity_qtl == 80.0
    part = next(e.data for e in v.events if e.type == "deal_part_settled")
    assert part["balanced"] and part["weighed_qtl"] == 70.0 and part["dues_paid_paise"] > 0  # the lender first
    assert part["gross_paise"] == int(round(MY_PRICE * 70)) * 100
    # the remaining offers, ranked again for the 80 quintal left and the dues that part did not clear
    opts = st.c.get(f"/api/cases/{cid}", headers=st.farmer[cid]).json()["pending"]["options"]
    assert opts and all(o["buyer_name"] != "Shiva Agro Traders" for o in opts)
    ranked = v.ranking
    assert all(x["quantity_qtl"] == 80.0 for x in ranked)
    assert any(e.type == "standby_promoted" for e in v.events)
    # the farmer's yes pays out the part (the figure he heard), whatever happens to the rest
    f = st.c.get(f"/api/deal/case/{cid}", headers=st.farmer[cid]).json()
    assert f["parts"][0]["state"] == "awaiting_yes" and f["parts"][0]["farmer_paise"] == part["farmer_paise"]
    bad = st.c.post(f"/api/deal/cases/{cid}/part/yes", headers=st.farmer[cid], json={"amount_paise": 100})
    assert bad.status_code == 422 and bad.json()["error"]["code"] == "AMOUNT_MISMATCH"
    assert st.c.post(f"/api/deal/cases/{cid}/part/yes", headers=st.buyer, json={"amount_paise": 100}).status_code == 403
    ok = st.c.post(f"/api/deal/cases/{cid}/part/yes", headers=st.farmer[cid],
                   json={"amount_paise": part["farmer_paise"]})
    assert ok.status_code == 200, ok.text
    assert st.c.post(f"/api/deal/cases/{cid}/part/yes", headers=st.farmer[cid],
                     json={"amount_paise": part["farmer_paise"]}).status_code == 404  # once
    # the rival takes the rest, truck by truck (70 + 10), and the case ends paid with every hold back at zero
    st.choose(cid, st.c.get(f"/api/cases/{cid}", headers=st.farmer[cid]).json(), buyer_name="Rival Deal Traders")
    assert [x["quantity_qtl"] for x in loads_of(st, other, pid)] == [70.0, 10.0]
    through_load(st, other, pid, 1)
    through_load(st, other, pid, 2)
    st.reply(cid, {"intent": "yes"})
    v = st.view(cid)
    assert v.state.value == "paid" and v.settlement["weighed_qtl"] == 80.0
    assert not [p for p in v.settlement["payouts"] if p["to"].startswith("trader:")]  # dues already cleared by part 1
    rp = replay(st, cid)
    assert L.check(rp.lines, finished=True) == [], L.check(rp.lines, finished=True)
    assert rp.forfeited["WDEMO001"] == earnest(MY_PRICE, 150)
    # the buyer who walked still sees the load he took and his part slip; never the farmer or the dues
    row = mine(st, st.buyer, pid)
    assert row["parts"][0]["loads"] == [1] and row["loads"][0]["state"] == "delivered"
    for bad_ in (FARMER_CANARY, CANARY_PHONE, CANARY_NAME, cid):
        assert bad_ not in str(row)


def test_not_paying_the_next_load_runs_the_engine_recovery_and_keeps_load_one_sold(st):
    cid, pid, _other = big_two_bidders(st)
    through_load(st, st.buyer, pid, 1)
    st.advance(60 * (P.NEXT_LOAD_MIN_HOURS + 49))  # load 2's due time, then the reminders at 2, 24 and 48 hours
    v = st.view(cid)
    assert "buyer_no_funds" in [e.data["what"] for e in v.events if e.type == "recovery"]
    assert [e.data["n"] for e in v.events if e.type == "payment_chased"][-3:] == [1, 2, 3]
    gone = next(e.data for e in v.events if e.type == "deal_forfeited")
    assert gone["loads_kept"] == [1] and gone["loads_refunded_paise"] == 0
    assert any(e.type == "deal_part_settled" for e in v.events) and v.lot.quantity_qtl == 80.0
    assert L.check(replay(st, cid).lines) == []


def test_a_load_refused_at_the_farm_gate_is_refunded_and_load_one_stays_sold(st, monkeypatch):
    cid, pid = open_lot(st, qty=150)
    binding_bid(st, cid, pid, st.buyer, MY_PRICE, qty=150)
    st.choose(cid, to_options(st, cid))
    through_load(st, st.buyer, pid, 1)
    x = pay_load(st, st.buyer, pid, 2)
    tr = st.app.state.agent.sys.transport
    real = tr.weigh
    # the weighbridge reads load 2 far short of what was sold (beyond the engine's tolerance): it does not load
    monkeypatch.setattr(tr, "weigh", lambda c, crop, q, m: {**real(c, crop, q, m), "weighed_qtl": q * 0.5})
    st.advance(60 * C.PICKUP_LEAD_HOURS + 1)
    v = st.view(cid)
    assert any(e.type == "deal_load_refused" for e in v.events)
    assert v.state.value == "stopped"
    refund = next(e.data for e in v.events if e.type == "funds_refunded")
    assert refund["amount_paise"] == x["amount_paise"]
    assert not [e for e in v.events if e.type == "deal_forfeited"]  # not his fault: his deposit comes back
    rp = replay(st, cid)
    assert rp.hold["WDEMO001"] == 0 and rp.released["WDEMO001"] == "stopped"
    part = next(e.data for e in v.events if e.type == "deal_part_settled")
    r = st.c.post(f"/api/deal/cases/{cid}/part/yes", headers=st.farmer[cid], json={"amount_paise": part["farmer_paise"]})
    assert r.status_code == 200, r.text  # paid even though the case stopped
    assert L.check(replay(st, cid).lines, finished=True) == []


def test_the_farmer_can_undo_until_the_first_load_is_loaded(st):
    cid, pid = open_lot(st, qty=150)
    binding_bid(st, cid, pid, st.buyer, MY_PRICE, qty=150)
    st.choose(cid, to_options(st, cid))
    x = pay_load(st, st.buyer, pid, 1)  # paid, truck booked, not loaded: undo refunds it
    r = st.c.post(f"/api/cases/{cid}/reply", json={"intent": "cancel"}, headers=st.farmer[cid])
    assert r.status_code == 200, r.text
    v = st.view(cid)
    assert v.state.value == "awaiting_farmer" and next(e.data for e in v.events if e.type == "funds_refunded")["amount_paise"] == x["amount_paise"]
    rp = replay(st, cid)
    assert rp.va == 0 and rp.hold["WDEMO001"] == 0 and L.check(rp.lines) == []
    # sold again to him; once load 1 is loaded there is no undo
    st.choose(cid, st.c.get(f"/api/cases/{cid}", headers=st.farmer[cid]).json())
    pay_load(st, st.buyer, pid, 1)
    st.advance(60 * C.PICKUP_LEAD_HOURS + 1)
    assert states(st, st.buyer, pid)[0] == "picked_up"
    r = st.c.post(f"/api/cases/{cid}/reply", json={"intent": "cancel"}, headers=st.farmer[cid])
    assert r.status_code >= 400 and "already loaded" in r.text
    assert st.view(cid).state.value == "awaiting_funds"


def test_one_currency_form_and_methods_agree_with_the_pay_step(st):
    m = st.c.get("/api/deal/methods?amount_paise=15000000", headers=st.buyer).json()
    blob = str(m)
    assert "Rs ₹" not in blob and "₹" not in blob and "Rs 2,00,000" in blob
    cid, pid = open_lot(st, qty=150)
    visit(st, cid, pid, st.buyer)
    d = bid(st, pid, st.buyer, MY_PRICE, 150).json()["deposit"]  # Rs 16,598: under the cash caps; the sale is not
    alone = st.c.get(f"/api/deal/methods?amount_paise={d['amount_paise']}", headers=st.buyer).json()
    assert next(r for r in alone["methods"] if r["method"] == "cash_branch")["available"] is True
    assert "269ST" in alone["note"]
    ref = st.c.get(f"/api/deal/methods?reference={d['reference']}", headers=st.buyer).json()
    assert ref["amount_paise"] == d["amount_paise"] and ref["sale_total_paise"] >= P.CASH_BAN_PAISE
    rows = {r["method"]: r for r in ref["methods"]}
    assert rows["cash_branch"]["available"] is False and "269ST" in rows["cash_branch"]["reason"]
    for m, r in rows.items():  # every method the list refuses, the pay step refuses with the same rule
        if m != "upi" and not r["available"]:
            code = pay(st, st.buyer, d["reference"], d["amount_paise"], method=m).json()
            assert code["error"]["code"] == "METHOD_LIMIT" and code["error"]["message"] == r["reason"], (m, code)
    assert rows["neft"]["available"] and pay(st, st.buyer, d["reference"], d["amount_paise"]).status_code == 200
    assert st.c.get(f"/api/deal/methods?reference={d['reference']}", headers=rival(st)).status_code == 404
    st.choose(cid, to_options(st, cid))
    assert st.c.get("/api/deal/methods?reference=LD-NOPE-1-1", headers=st.buyer).status_code == 404
    for e in st.view(cid).events:  # the farmer's sentences and ledger text: one currency form
        if e.type == "said" and e.data.get("deal"):
            assert "₹" not in e.data["text"] and "₹" not in e.data["en"]
    f = st.c.get(f"/api/deal/case/{cid}", headers=st.farmer[cid]).json()
    assert f["ledger"] and not [x for x in f["ledger"] if "₹" in x["text"] or "₹" in x["en"]]


def test_a_buyer_can_see_the_deposit_and_loads_before_bidding(st):
    cid, pid = open_lot(st, qty=150)
    q = st.c.get(f"/api/deal/quote?lot_id={pid}&price_per_qtl={MY_PRICE}&quantity_qtl=150", headers=st.buyer)
    assert q.status_code == 200, q.text
    q = q.json()
    assert q["deposit_paise"] == earnest(MY_PRICE, 150) and "5%" in q["rule"]
    assert [x["quantity_qtl"] for x in q["loads"]] == [70.0, 70.0, 10.0]
    d = binding_bid(st, cid, pid, st.buyer, MY_PRICE, qty=150)
    assert d["amount_paise"] == q["deposit_paise"]  # the same function the bid uses
    assert st.c.get(f"/api/deal/quote?lot_id={pid}&price_per_qtl=1&quantity_qtl=1", headers=st.farmer[cid]).status_code == 403
    # with the delivery mandi the quote runs the bid's own checks: no deposit is shown on a bid that would be refused
    far = st.c.get(f"/api/deal/quote?lot_id={pid}&price_per_qtl=999999&quantity_qtl=150&mandi=Davangere", headers=st.buyer)
    assert far.status_code == 400 and far.json()["error"]["code"] == "PRICE_FAR" and far.json()["error"]["ref_per_qtl"] > 0
    over = st.c.get(f"/api/deal/quote?lot_id={pid}&price_per_qtl={MY_PRICE}&quantity_qtl=151&mandi=Davangere", headers=st.buyer)
    assert over.status_code == 400 and "150 quintal" in over.json()["error"]["message"]
    ok = st.c.get(f"/api/deal/quote?lot_id={pid}&price_per_qtl={MY_PRICE}&quantity_qtl=150&mandi=Davangere", headers=st.buyer)
    assert ok.status_code == 200 and ok.json()["deposit_paise"] == q["deposit_paise"]


def test_won_lots_say_the_bank_is_simulated_not_the_payer(st):
    cid, pid = open_lot(st)
    binding_bid(st, cid, pid, st.buyer, MY_PRICE)
    st.choose(cid, to_options(st, cid))
    w = next(x for x in st.c.get("/api/buyer/won", headers=st.buyer).json() if x["lot_id"] == pid)
    assert w["payin"]["simulated"] is False and w["payin"]["bank_simulated"] is True


# ---------------------------------------------------------------- privacy

def test_neither_view_leaks_what_its_reader_must_not_see(st):
    other = rival(st, "Rival Canary Buyer")
    cid, pid = open_lot(st, dues=True)
    binding_bid(st, cid, pid, st.buyer, MY_PRICE)
    binding_bid(st, cid, pid, other, RIVAL_PRICE)
    f = st.c.get(f"/api/deal/case/{cid}", headers=st.farmer[cid]).json()  # round open: no sealed price, no amount
    sealed = {MY_PRICE, RIVAL_PRICE, earnest(MY_PRICE, 20), earnest(RIVAL_PRICE, 20)}
    assert not sealed & set(numbers(f)), sealed & set(numbers(f))
    assert f["deposits_held"] >= 2 and f["ledger"] == [] and f["loads"] == [] and f["buyer"] is None
    assert {x["buyer_name"] for x in f["visits"] if not x["simulated"]} == {"Shiva Agro Traders", "Rival Canary Buyer"}
    for key, me, them in ((st.buyer, "Shiva Agro Traders", "Rival Canary Buyer"), (other, "Rival Canary Buyer", "Shiva")):
        st.choose(cid, to_options(st, cid)) if st.view(cid).state.value == "bidding" else None
        t = st.c.get("/api/deal/buyer", headers=key).text
        # "T01" is the lender's id, and also what an ISO time reads at one in the night ("2026-12-17T01:22:00"): the
        # hour of a timestamp is taken out before the canaries are looked for, as nothing else here is
        t = re.sub(r"(\d{4}-\d{2}-\d{2})T(\d{2}:\d{2})", r"\1 \2", t)
        for bad in (FARMER_CANARY, CANARY_PHONE, str(CANARY_DUES), "47,321", CANARY_NAME, them, "Manjunath", "T01", cid):
            assert bad not in t, (me, bad)
    # the farmer key of the lot only; a buyer key or another lot's key is refused
    assert st.c.get(f"/api/deal/case/{cid}", headers=st.buyer).status_code == 403
    assert st.c.get("/api/deal/buyer", headers=st.farmer[cid]).status_code == 403


# ---------------------------------------------------------------- the switch off, and the planning screens

def test_with_the_switch_off_nothing_changes(tmp_path):
    app = make(tmp_path, "off.db", on=None)
    with TestClient(app) as c:
        s = Stage(c)
        assert "deal_lock" not in c.get("/api/meta").json()["features"]
        assert not hasattr(app.state.agent, "funds_gate") and not hasattr(app.state.agent, "on_buyer_gone")
        assert getattr(app.state, "deal_bid", None) is None
        assert getattr(app.state, "deal_cancel", None) is None
        cid = s.list_lot(dues=False)
        s.reply(cid, {"intent": "yes"})
        s.bid(cid)  # no visit, no deposit: as before
        assert [b["buyer_id"] for b in s.view(cid).bids if b["buyer_id"] == "WDEMO001"] == ["WDEMO001"]
        assert c.post("/api/deal/pay", headers=s.buyer, json={"reference": "ED-x-1", "method": "neft",
                                                              "amount_paise": 100}).json()["error"]["code"] == "DEAL_LOCK_OFF"
        assert c.get("/api/deal/buyer", headers=s.buyer).json() == []
        assert c.get(f"/api/deal/case/{cid}", headers=s.farmer[cid]).json()["deal_lock"] is False


def test_lots_listed_before_the_switch_keep_the_old_path(tmp_path):
    db = "before.db"
    with TestClient(make(tmp_path, db, on=False)) as c:
        s = Stage(c)
        cid = s.list_lot(dues=False)
        s.reply(cid, {"intent": "yes"})
    with TestClient(make(tmp_path, db, on=True)) as c:
        s2 = Stage(c)
        s2.farmer = s.farmer
        s2.bid(cid)  # listed before the switch: no visit asked
        assert any(b["buyer_id"] == "WDEMO001" for b in s2.view(cid).bids)


def test_the_farmer_sees_forecast_ranges_and_dated_prices(st):
    cid, _pid = open_lot(st)
    k = st.farmer[cid]
    o = st.c.get("/api/farmer/outlook", params={"crop": "maize"}, headers=k).json()
    assert [f["weeks"] for f in o["forecast"]] == [4, 8] and o["forecast"][0]["low"] == 1400
    assert o["labels"]["seasonal"] == "history, not a forecast"
    for m in o["seasonal"]:
        assert m["low"] <= m["median"] <= m["high"] and m["years"] >= 1
    none = st.c.get("/api/farmer/outlook", params={"crop": "tur"}, headers=k).json()
    assert none["forecast"] == [] and none["note"]
    p = st.c.get("/api/farmer/prices", params={"crop": "maize", "quantity_qtl": 20}, headers=k).json()
    assert p["rows"] and p["as_of"] and p["age_days"] >= 0
    nets = [r["net_per_qtl"] for r in p["rows"]]
    assert nets == sorted(nets, reverse=True)
    for r in p["rows"]:
        assert r["estimate"] is True and r["net_to_hand_rupees"] == round(r["net_per_qtl"] * 20)
        assert r["net_per_qtl"] == round(r["price_per_qtl"] - r["freight_per_qtl"], 2)
    assert st.c.get("/api/farmer/prices", params={"crop": "maize", "quantity_qtl": 20}, headers=st.buyer).status_code == 403
    assert st.c.get("/api/farmer/prices", params={"crop": "maize", "quantity_qtl": 20}).status_code == 401


def test_no_language_model_is_called_by_the_deal_level(st):
    cid, pid = open_lot(st)
    binding_bid(st, cid, pid, st.buyer)
    assert all(x["level"] != "deal" for x in st.app.state.ai.meter.summary()["by"])
