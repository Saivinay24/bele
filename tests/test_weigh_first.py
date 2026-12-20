"""Weigh first (BELE_WEIGH_FIRST=1, 20 Dec 2026): buyers bid a rate a quintal; after the farmer's yes nothing is cut until
the buyer (or a man he sends) is at the field and both have tapped "I am here"; they load and weigh together; each types
the net weight from the weighbridge slip, and only when the two agree is the total fixed (rate x net weight) and the pay-in
asked. The lorry leaves only once that exact total is in the sale account; then the slip, lender first. A buyer who does
not come loses his deposit to the farmer and the next offer is put to him, with the crop still standing. Fixed ranges,
voice off, no key."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from test_deal import RIVAL_PRICE, binding_bid, earnest, make, mine, open_lot, pay, replay, rival, to_options
from test_roles import MY_PRICE, Stage

from bele import constants as C
from bele.levels.deal import ledger as L


@pytest.fixture()
def wf(tmp_path, monkeypatch):
    monkeypatch.setenv("BELE_WEIGH_FIRST", "1")
    with TestClient(make(tmp_path)) as c:
        yield Stage(c)


def pending(st, cid):
    return st.c.get(f"/api/cases/{cid}", headers=st.farmer[cid]).json()["pending"]


def farmer(st, cid, body):
    return st.c.post(f"/api/cases/{cid}/reply", json=body, headers=st.farmer[cid])


def here(st, pid, buyer, **rep):
    return st.c.post(f"/api/buyer/lots/{pid}/weigh/here", headers=buyer, json=rep)


def weight(st, pid, buyer, q):
    return st.c.post(f"/api/buyer/lots/{pid}/weigh/weight", headers=buyer, json={"net_qtl": q})


def chosen(st, with_rival=False):
    cid, pid = open_lot(st, dues=True)
    binding_bid(st, cid, pid, st.buyer, MY_PRICE)
    other = None
    if with_rival:
        other = rival(st)
        binding_bid(st, cid, pid, other, RIVAL_PRICE)
    st.choose(cid, to_options(st, cid))
    return cid, pid, other


def test_a_registered_buyer_weighs_first_then_pays_the_exact_total(wf):
    st = wf
    cid, pid, _ = chosen(st)
    v = st.view(cid)
    assert v.state.value == "weighing" and v.funds is None  # no money asked on the farmer's estimate
    assert not [e for e in v.events if e.type == "funds_requested"]
    said = [e for e in v.events if e.type == "said"][-1].data["en"]
    assert "Do not cut yet" in said and "weighbridge" in said
    p = pending(st, cid)
    assert p["kind"] == "weigh" and p["can_cancel"] is True and p["farmer_here"] is False
    assert p["estimated_gross_paise"] == round(MY_PRICE * 20 * 100)

    # nothing can be weighed before both are at the field
    assert weight(st, pid, st.buyer, 19.5).status_code == 409
    assert farmer(st, cid, {"intent": "weight", "net_qtl": 19.5}).status_code in (400, 409, 422)
    w = st.c.get("/api/buyer/won", headers=st.buyer).json()[0]
    assert w["delivery"]["status"] == "weighing" and w["weigh"]["buyer_here"] is False

    assert here(st, pid, st.buyer, rep_name="Manju", rep_phone="9876501234").json()["ok"] is True
    assert farmer(st, cid, {"intent": "here"}).status_code == 200
    v = st.view(cid)
    slip = v.weighing["slip"]
    assert slip and slip["simulated"] and 0.96 * 20 - 1e-6 <= slip["net_qtl"] <= 20
    assert pending(st, cid)["can_cancel"] is False  # cut and weighed: no undo from the phone

    # the two entries disagree: both type again, nothing is fixed
    net = slip["net_qtl"]
    assert farmer(st, cid, {"intent": "weight", "net_qtl": net}).status_code == 200
    assert weight(st, pid, st.buyer, round(net - 0.5, 2)).status_code == 200
    v = st.view(cid)
    assert v.state.value == "weighing" and v.weighing["entries"] == {} and v.weighing["mismatches"] == 1
    assert [e for e in v.events if e.type == "weight_mismatch"]

    assert farmer(st, cid, {"intent": "weight", "net_qtl": net}).status_code == 200
    r = weight(st, pid, st.buyer, net).json()
    v = st.view(cid)
    total = round(MY_PRICE * net * 100)
    assert v.state.value == "awaiting_funds" and v.weighing["agreed_qtl"] == net
    assert v.funds["amount_paise"] == total == r["amount_paise"] and v.funds["quantity_qtl"] == net
    [load] = mine(st, st.buyer, pid)["loads"]
    assert load["amount_paise"] == total and load["quantity_qtl"] == net and load["of"] == 1

    p = pay(st, st.buyer, load["reference"], total)
    assert p.status_code == 200 and p.json()["lot_moving"] is True
    st.advance(1)  # the lorry is loaded and weighed already: it leaves at once, no loading slot to wait for
    v = st.view(cid)
    assert v.state.value == "awaiting_payout_ok"
    assert v.pickup["weighment_qtl"] == net and v.pickup["moisture_cut_pct"] == 0.0 and v.pickup["slip_no"] == slip["slip_no"]
    assert any(e.type == "said" and "lorry can leave" in e.data["en"] for e in v.events)
    st.reply(cid, {"intent": "yes"})
    v = st.view(cid)
    assert v.state.value == "paid"
    pays = v.settlement["payouts"]
    assert pays[0]["to"].startswith(("trader:", "lender"))  # the lender is paid first, as before
    rp = replay(st, cid)
    assert L.check(rp.lines, finished=True) == [] and rp.released["WDEMO001"] == "delivered"


def test_a_buyer_who_does_not_come_loses_his_deposit_and_the_next_offer_is_put(wf):
    st = wf
    cid, pid, other = chosen(st, with_rival=True)
    assert st.view(cid).state.value == "weighing"
    farmer(st, cid, {"intent": "here"})  # the farmer waits at his field; a registered buyer is never answered for
    st.advance(60 * C.HARVEST_ARRIVE_HOURS + 1)
    v = st.view(cid)
    assert v.state.value == "awaiting_farmer" and v.weighing is None
    assert "buyer_no_show" in [e.data["what"] for e in v.events if e.type == "recovery"]
    lost = [e.data for e in v.events if e.type == "deal_forfeited"]
    assert lost and lost[0]["deposit_paise"] == earnest(MY_PRICE, 20) and lost[0]["why"] == "buyer_no_show"
    assert any(e.type == "said" and "still standing" in e.data["en"] for e in v.events)
    assert pending(st, cid)["kind"] == "choose"  # his yes is still needed for the next offer
    assert not [e for e in v.events if e.type == "weighbridge_slip"]  # nothing was cut


def test_the_farmer_can_cancel_before_the_crop_is_cut_and_not_after(wf):
    st = wf
    cid, pid, _ = chosen(st)
    assert farmer(st, cid, {"intent": "cancel"}).status_code == 200
    assert st.view(cid).state.value == "awaiting_farmer"

    cid, pid, _ = chosen(st)
    here(st, pid, st.buyer)
    farmer(st, cid, {"intent": "here"})
    r = farmer(st, cid, {"intent": "cancel"})
    assert r.status_code in (400, 409, 422) and st.view(cid).state.value == "weighing"


def test_a_simulated_buyer_comes_when_the_farmer_is_at_the_field(tmp_path, monkeypatch):
    monkeypatch.setenv("BELE_WEIGH_FIRST", "1")
    with TestClient(make(tmp_path, on=False)) as c:
        st = Stage(c)
        cid = st.list_lot(dues=True)
        v = st.reply(cid, {"intent": "yes"})
        if v["pending"] and v["pending"]["kind"] == "tell_trader":
            st.reply(cid, {"intent": "no"})
        st.advance(400)
        if st.view(cid).state.value == "bidding":
            st.advance(400)
        o = st.options(cid)["pending"]["options"][0]
        st.reply(cid, {"intent": "choose_option", "option": o["n"]})
        st.reply(cid, {"intent": "yes"})
        assert st.view(cid).state.value == "weighing"
        st.advance(1)
        assert st.view(cid).weighing["here"] == {}  # he is not there until the farmer is
        st.reply(cid, {"intent": "here"})
        v = st.view(cid)
        assert set(v.weighing["here"]) == {"farmer", "buyer"} and v.weighing["slip"]
        net = v.weighing["slip"]["net_qtl"]
        st.reply(cid, {"intent": "weight", "net_qtl": net})
        v = st.view(cid)
        assert v.weighing["agreed_qtl"] == net
        assert v.funds["amount_paise"] == round(o["price_per_qtl"] * net * 100) - v.funds["netted_dues_paise"]
        st.advance(60 * 24 * 8)
        v = st.view(cid)
        assert v.state.value == "awaiting_payout_ok" and v.pickup["weighment_qtl"] == net
        if v.truck["booking_id"] == "BUYER-PICKUP":  # his own lorry: nothing booked, nothing charged for it
            assert v.truck["transport_paise"] == 0
        else:
            assert v.truck["load_qtl"] == net  # Bele's lorry carries what was weighed, not the estimate


def test_switch_off_leaves_the_old_flow(tmp_path):
    with TestClient(make(tmp_path)) as c:
        st = Stage(c)
        cid, pid = open_lot(st, dues=True)
        binding_bid(st, cid, pid, st.buyer, MY_PRICE)
        st.choose(cid, to_options(st, cid))
        v = st.view(cid)
        assert v.state.value == "awaiting_funds" and v.weighing is None
        assert "quantity_qtl" not in v.funds and "on_weight" not in v.funds


def test_a_buyer_who_will_not_pay_after_the_crop_is_weighed_loses_his_deposit(wf):
    """The hold-up at the field: the crop is cut and weighed, and the buyer wants a lower rate. The rate was fixed at
    the farmer's yes and no screen can change it; the buyer can only pay rate x agreed weight or not pay. Not paying
    costs him his deposit, to the farmer, and the next offer is put to him."""
    st = wf
    cid, pid, other = chosen(st, with_rival=True)
    here(st, pid, st.buyer)
    farmer(st, cid, {"intent": "here"})
    net = st.view(cid).weighing["slip"]["net_qtl"]
    farmer(st, cid, {"intent": "weight", "net_qtl": net})
    weight(st, pid, st.buyer, net)
    assert st.view(cid).state.value == "awaiting_funds"
    st.advance(60 * 24 * 10)  # past the due day and every payment reminder, nothing paid in
    v = st.view(cid)
    lost = [e.data for e in v.events if e.type == "deal_forfeited"]
    assert lost and lost[0]["why"] == "buyer_no_funds" and lost[0]["deposit_paise"] == earnest(MY_PRICE, 20)
    assert lost[0]["to"] == "farmer"
    # the next offer is put to him, or, when the offers have gone stale over the reminder days, buyers are asked again
    assert v.state.value in ("awaiting_farmer", "bidding")
    assert not [e for e in v.events if e.type == "funds_received"]
