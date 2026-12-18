"""Agent tests: plans over many steps (L1), acts in simulated systems (L2), case memory survives a restart
(L3), recovers from failures (L4), never moves money without a bound yes (L5), store path (L16)."""

from pathlib import Path

import pytest

from bele import constants as C
from bele.adapters.simulated import FailurePlan, PriceBook
from bele.agent.case import DuesIn, Lot, State
from bele.agent.orchestrator import Clock
from bele.domain.approvals import Gate
from bele.domain.decision import PriceRange
from bele.forecast.service import FixedRanges
from bele.wiring import DEMO_PRICES, build_agent

PB = PriceBook(DEMO_PRICES, {"maize": "test"})
RISING = FixedRanges({("maize", "Davangere"): [PriceRange(28, 1700, 1800, 1900, 0.81), PriceRange(56, 1720, 1850, 2000, 0.83)]})
FLAT = FixedRanges({("maize", "Davangere"): [PriceRange(28, 1400, 1550, 1700, 0.81), PriceRange(56, 1380, 1560, 1750, 0.83)]})

LOT = Lot(crop="maize", quantity_qtl=20, home_mandi="Davangere", village_cluster="Mayakonda")
DUES = DuesIn(trader_id="T01", trader_name="Manjunath", principal_rupees=15000, rate_pa=0.24, days_outstanding=120)


def agent(tmp_path, seed=7, failures=None, ranges=FLAT, clock=None, db="t.db"):
    return build_agent(f"sqlite:///{tmp_path / db}", seed, failures or FailurePlan(), PB, ranges, clock or Clock(),
                       deterministic_ids=True)


def consent(a, cid, dues=True, tell=True):
    """The farmer's yes to sharing the lot and noting the dues and, as its own answer, whether his lender may
    be told (yes here unless a test says otherwise)."""
    a.approve(cid, Gate.SHARE_LOT, None, "farmer", "voice", "ಹೌದು")
    if dues:
        a.approve(cid, Gate.RECORD_DUES, None, "farmer", "voice", "ಹೌದು")
        a.run(cid)
        if tell:
            a.approve(cid, Gate.TELL_TRADER, None, "farmer", "voice", "ಹೌದು")
        else:
            a.decline_last_look(cid)


def to_options(a, cid):
    a.run(cid)
    a.clock.advance(300)
    return a.run(cid)


def through_pickup(a, cid):
    """The buyer's money has to be in before a truck is booked, trucks collect at the next loading slot, and late
    payers get reminders hours apart: move the clock until the case needs a human again."""
    v = a.run(cid)
    for _ in range(30):
        if v.state not in (State.AWAITING_FUNDS, State.SELL_ARRANGING, State.SETTLING):
            return v
        a.clock.advance(60 * C.PICKUP_LEAD_HOURS)
        v = a.run(cid)
    return v


def sell_best(a, cid):
    v = a.view(cid)
    best = v.ranking[0]["bid_id"]
    a.approve(cid, Gate.ACCEPT_SALE, a.amount_for(cid, "sell", best), "farmer", "voice", "ಒಂದನೇದು, ಹೌದು")
    a.choose(cid, "sell", best)
    return through_pickup(a, cid)


def test_nothing_happens_without_consent(tmp_path):
    a = agent(tmp_path)
    cid = a.new_case("F1", LOT, DUES)
    v = a.run(cid)
    assert v.state is State.DRAFT
    assert not any(e.type == "bids_invited" for e in v.events)


def test_happy_path_release_pays_trader_first_and_waits_for_slip_yes(tmp_path):
    a = agent(tmp_path)
    cid = a.new_case("F1", LOT, DUES)
    consent(a, cid)
    v = to_options(a, cid)
    assert v.state is State.AWAITING_FARMER
    assert len(v.ranking) >= 2
    nets = [r["net_per_qtl"] for r in v.ranking]
    assert nets == sorted(nets, reverse=True) or v.ranking[0].get("is_match")
    v = sell_best(a, cid)
    assert v.state is State.AWAITING_PAYOUT_OK  # money is in settlement, not released
    s = v.settlement
    assert s["balanced"]
    assert s["payouts"][0]["to"].startswith("trader:T01")
    a.approve(cid, Gate.RELEASE_PAYOUT, s["farmer_paise"], "farmer", "voice", "ಹೌದು")
    v = a.run(cid)
    assert v.state is State.PAID
    assert len([e for e in v.events]) > 15  # many steps, all in the case file
    assert any(e.simulated for e in v.events) and all(
        e.simulated for e in v.events if e.actor.startswith("system:") or e.actor.startswith("buyer:"))


def test_approval_attacks_are_refused(tmp_path):
    a = agent(tmp_path)
    cid = a.new_case("F1", LOT, DUES)
    consent(a, cid)
    v = to_options(a, cid)
    best = v.ranking[0]["bid_id"]
    # wrong amount
    a.approve(cid, Gate.ACCEPT_SALE, 1, "farmer", "voice")
    with pytest.raises(Exception):
        a.choose(cid, "sell", best)
    # operator cannot say yes for the farmer
    a.approve(cid, Gate.ACCEPT_SALE, a.amount_for(cid, "sell", best), "operator", "cafe")
    with pytest.raises(Exception):
        a.choose(cid, "sell", best)
    # expired yes
    a.approve(cid, Gate.ACCEPT_SALE, a.amount_for(cid, "sell", best), "farmer", "voice")
    a.clock.advance(120)
    with pytest.raises(Exception):
        a.choose(cid, "sell", best)
    # approval for another case does not count
    other = a.new_case("F2", LOT, None)
    a.approve(other, Gate.ACCEPT_SALE, a.amount_for(cid, "sell", best), "farmer", "voice")
    with pytest.raises(Exception):
        a.choose(cid, "sell", best)
    assert a.view(cid).state is State.AWAITING_FARMER


def test_payout_waits_and_a_used_yes_cannot_be_replayed(tmp_path):
    a = agent(tmp_path)
    cid = a.new_case("F1", LOT, DUES)
    consent(a, cid)
    to_options(a, cid)
    v = sell_best(a, cid)
    for _ in range(5):
        v = a.run(cid)
    assert v.state is State.AWAITING_PAYOUT_OK
    a.approve(cid, Gate.RELEASE_PAYOUT, v.settlement["farmer_paise"], "farmer", "voice")
    v = a.run(cid)
    assert v.state is State.PAID
    assert sum(1 for e in v.events if e.type == "paid_out") == 1


def test_restart_resumes_same_case(tmp_path):
    a = agent(tmp_path)
    cid = a.new_case("F1", LOT, DUES)
    consent(a, cid)
    before = to_options(a, cid)
    b = agent(tmp_path, clock=a.clock)  # a fresh process on the same database
    after = b.view(cid)
    assert after.state is before.state is State.AWAITING_FARMER
    assert after.ranking == before.ranking and after.dues == before.dues
    v = sell_best(b, cid)
    assert v.state is State.AWAITING_PAYOUT_OK


@pytest.mark.parametrize("kind", ["buyer_backout", "truck_cancel", "payment_late"])
def test_recovers_from_injected_failure(tmp_path, kind):
    a = agent(tmp_path, failures=FailurePlan(forced={kind}))
    cid = a.new_case("F1", LOT, None)
    consent(a, cid, dues=False)
    v = to_options(a, cid)
    # pick a bid that needs our truck, so truck failures are exercised
    pick = next((r for r in v.ranking if not r["pickup_by_buyer"]), v.ranking[0])
    a.approve(cid, Gate.ACCEPT_SALE, a.amount_for(cid, "sell", pick["bid_id"]), "farmer", "voice")
    a.choose(cid, "sell", pick["bid_id"])
    v = through_pickup(a, cid)
    rec = [e for e in v.events if e.type == "recovery"]
    assert rec and rec[0].data["what"] == kind
    if kind == "buyer_backout":
        assert v.state is State.AWAITING_FARMER  # new buyer means a new amount, so a new yes
        v = sell_best(a, cid)
    assert v.state is State.AWAITING_PAYOUT_OK


def test_store_path_clears_trader_from_first_loan_payout(tmp_path):
    a = agent(tmp_path, ranges=RISING)
    cid = a.new_case("F1", LOT, DUES)
    consent(a, cid)
    v = to_options(a, cid)
    assert v.recommendation and v.recommendation["action"] == "store", (
        v.state, v.case_id, [(e.type, str(e.at)[11:16]) for e in v.events][-8:])
    loan = a.amount_for(cid, "store")
    a.approve(cid, Gate.STORE_AND_PLEDGE, loan, "farmer", "voice")
    with pytest.raises(Exception):
        a.choose(cid, "store")  # needs the Cafe operator's co-sign
    a.approve(cid, Gate.STORE_AND_PLEDGE, loan, "operator", "cafe")
    a.choose(cid, "store")
    v = a.run(cid)
    assert v.state is State.AWAITING_LOAN_PAYOUT_OK
    a.approve(cid, Gate.RELEASE_PAYOUT, loan, "farmer", "voice")
    v = a.run(cid)
    assert v.state is State.STORED
    payouts = [e for e in v.events if e.type == "loan_paid_out"][0].data["payouts"]
    assert payouts[0]["to"] == "trader:T01"
    # later: re-auction from storage, the loan is repaid from the sale before the farmer is paid
    a.clock.advance(60 * 24 * 30)
    a.relist_from_storage(cid)
    a.clock.advance(300)
    v = a.run(cid)
    v = sell_best(a, cid)
    assert v.settlement["payouts"][0]["to"] == "trader:lender"
    # every line the farmer hears is Kannada; English filler must not leak in (names and numbers are fine)
    import re
    for e in v.events:
        if e.type == "said":
            assert not re.search(r"\b(the|and|your|with|lender|warehouse|loan)\b", e.data["kn"], re.I), e.data["kn"]


def test_loan_rejected_falls_back_to_selling(tmp_path):
    a = agent(tmp_path, ranges=RISING, failures=FailurePlan(forced={"loan_reject"}))
    cid = a.new_case("F1", LOT, None)
    consent(a, cid, dues=False)
    to_options(a, cid)
    loan = a.amount_for(cid, "store")
    a.approve(cid, Gate.STORE_AND_PLEDGE, loan, "farmer", "voice")
    a.approve(cid, Gate.STORE_AND_PLEDGE, loan, "operator", "cafe")
    a.choose(cid, "store")
    v = a.run(cid)
    assert v.state is State.AWAITING_FARMER and v.recommendation["store_available"] is False
    v = sell_best(a, cid)
    assert v.state is State.AWAITING_PAYOUT_OK


def test_buyers_never_see_debt_or_identity(tmp_path):
    a = agent(tmp_path)
    cid = a.new_case("F1", LOT, DUES)
    consent(a, cid)
    v = to_options(a, cid)
    invite = [e for e in v.events if e.type == "bids_invited"][0]
    assert "Manjunath" not in str(invite.data) and "15000" not in str(invite.data)


# ------------------------------------------------------------------ fixes from the blind eval (2026-12-08)


def _no_pickup_best(a, cid):
    v = a.view(cid)
    return next((r for r in v.ranking if not r["pickup_by_buyer"]), v.ranking[0])


def test_slip_says_what_is_still_owed_when_the_sale_does_not_clear_the_dues(tmp_path):
    """D2: the slip used to say "dues ... are paid first" with the partial amount, and never the rest."""
    a = agent(tmp_path)
    big = DuesIn(trader_id="T01", trader_name="Manjunath", principal_rupees=60000, rate_pa=0.24, days_outstanding=90)
    cid = a.new_case("F1", LOT, big)
    consent(a, cid)
    to_options(a, cid)
    v = sell_best(a, cid)
    assert v.state is State.AWAITING_PAYOUT_OK
    owed = v.settlement["dues_carried_forward_paise"]
    assert owed > 0 and v.settlement["farmer_paise"] == 0
    from bele.agent.messages import rs
    assert rs(owed / 100) in v.last_message_en and "still owed" in v.last_message_en
    assert rs(v.settlement["dues_total_paise"] / 100) in v.last_message_en
    assert rs(owed / 100) in v.last_message_kn


def test_what_the_farmer_is_told_he_gets_is_what_settlement_pays(tmp_path):
    """D10: the ladder used to show a take-home after weighing loss and waiting cost that settlement never charged."""
    a = agent(tmp_path)
    cid = a.new_case("F1", LOT, None)
    consent(a, cid, dues=False)
    to_options(a, cid)
    pick = _no_pickup_best(a, cid)
    a.approve(cid, Gate.ACCEPT_SALE, a.amount_for(cid, "sell", pick["bid_id"]), "farmer", "voice")
    a.choose(cid, "sell", pick["bid_id"])
    v = through_pickup(a, cid)
    assert v.settlement["farmer_paise"] == pick["cash_paise"]


def test_loan_smaller_than_dues_carries_the_rest_and_the_sale_pays_it(tmp_path):
    """S07: dues left after the loan's first payout used to vanish."""
    a = agent(tmp_path, ranges=RISING)
    big = DuesIn(trader_id="T01", trader_name="Manjunath", principal_rupees=60000, rate_pa=0.24, days_outstanding=90)
    cid = a.new_case("F1", LOT, big)
    consent(a, cid)
    v = to_options(a, cid)
    assert v.recommendation["store_available"]
    loan = a.amount_for(cid, "store")
    a.approve(cid, Gate.STORE_AND_PLEDGE, loan, "farmer", "voice")
    a.approve(cid, Gate.STORE_AND_PLEDGE, loan, "operator", "cafe")
    a.choose(cid, "store")
    v = a.run(cid)
    left = v.loan["trader_still_owed_paise"]
    assert left > 0 and v.loan["trader_paise"] == loan and "still owed" in v.last_message_en
    a.approve(cid, Gate.RELEASE_PAYOUT, loan, "farmer", "voice")
    v = a.run(cid)
    assert v.state is State.STORED
    a.clock.advance(60 * 24 * 30)
    a.relist_from_storage(cid)
    a.clock.advance(300)
    a.run(cid)
    v = sell_best(a, cid)
    pays = v.settlement["payouts"]
    assert pays[0]["to"] == "trader:lender"
    t = [p for p in pays if p["to"] == "trader:T01"]
    assert t, pays
    assert t[0]["paise"] + v.settlement["dues_carried_forward_paise"] == left
    assert sum(p["paise"] for p in pays) == v.settlement["gross_paise"]


def test_reserve_price_is_flagged_and_said(tmp_path):
    """D6: a stated minimum used to be ignored."""
    a = agent(tmp_path)
    cid = a.new_case("F1", LOT.model_copy(update={"reserve_price_per_qtl": 5000}), None)
    consent(a, cid, dues=False)
    v = to_options(a, cid)
    assert all(r["below_reserve"] for r in v.ranking)
    assert v.recommendation["options_meeting_reserve"] == 0
    assert "below your minimum" in v.last_message_en and "None of these reaches" in v.last_message_en


def test_stale_offers_are_not_sold_and_buyers_are_asked_again(tmp_path):
    """D9: a 10 day old bid used to go straight to a sale."""
    a = agent(tmp_path)
    cid = a.new_case("F1", LOT, None)
    consent(a, cid, dues=False)
    v = to_options(a, cid)
    old = {r["bid_id"] for r in v.ranking}
    a.clock.advance(60 * (C.BID_VALID_HOURS + 1))
    best = v.ranking[0]["bid_id"]
    a.approve(cid, Gate.ACCEPT_SALE, a.amount_for(cid, "sell", best), "farmer", "voice")
    with pytest.raises(ValueError):
        a.choose(cid, "sell", best)
    v = a.run(cid)
    assert any(e.type == "offers_expired" for e in v.events) and v.state is State.BIDDING
    a.clock.advance(300)
    v = a.run(cid)
    assert v.state is State.AWAITING_FARMER and not ({r["bid_id"] for r in v.ranking} & old)


def test_neighbours_share_a_truck_and_the_first_lot_pays_less(tmp_path):
    """D12 and S32: pickup used to be instant, so no lot ever waited long enough to share; and a lot that was
    joined kept paying the full trip."""
    a = agent(tmp_path)
    ids = []
    for f in ("F1", "F2"):
        cid = a.new_case(f, LOT, None)
        consent(a, cid, dues=False)
        ids.append(cid)
    for cid in ids:
        a.run(cid)
    a.clock.advance(300)
    picks = []
    for cid in ids:
        v = a.run(cid)
        # both pick the nearest own-truck option to the same mandi
        pick = next(r for r in v.ranking if not r["pickup_by_buyer"] and r["mandi"] == "Davangere")
        picks.append(pick)
        a.approve(cid, Gate.ACCEPT_SALE, a.amount_for(cid, "sell", pick["bid_id"]), "farmer", "voice")
        a.choose(cid, "sell", pick["bid_id"])
        a.run(cid)
    # no truck is booked until each buyer's money is in; both paid on the same day, so the lots share one truck
    assert picks[0]["bid_id"].rsplit("-", 1)[1] == picks[1]["bid_id"].rsplit("-", 1)[1]
    a.clock.advance(60 * 24 * picks[0]["payment_delay_days"] + 1)
    for cid in ids:
        a.run(cid)
    first, second = a.view(ids[0]), a.view(ids[1])
    assert second.truck["shared_with"] == [ids[0]] and first.truck["shared_with"] == [ids[1]]
    solo = round(picks[0]["price_per_qtl"] * 20 * 100) - picks[0]["cash_paise"]  # his truck cost when he booked alone
    assert 0 < first.truck["transport_paise"] < solo
    assert first.truck["booking_id"] == second.truck["booking_id"]
    v1, v2 = through_pickup(a, ids[0]), through_pickup(a, ids[1])
    assert v1.state is v2.state is State.AWAITING_PAYOUT_OK
    assert v1.settlement["farmer_paise"] > picks[0]["cash_paise"]  # sharing only ever lowers his truck cost


def test_payment_reminders_are_hours_apart_and_no_truck_moves_without_the_money(tmp_path):
    """S16: the 2, 24 and 48 hour reminders used to fire in the same minute. Since the 9 Dec review the money
    is collected BEFORE pickup, so a buyer who never pays costs the farmer time, not his crop."""
    a = agent(tmp_path, failures=FailurePlan(payment_late=1.0))
    cid = a.new_case("F1", LOT, None)
    consent(a, cid, dues=False)
    to_options(a, cid)
    pick = _no_pickup_best(a, cid)
    a.approve(cid, Gate.ACCEPT_SALE, a.amount_for(cid, "sell", pick["bid_id"]), "farmer", "voice")
    a.choose(cid, "sell", pick["bid_id"])
    v = through_pickup(a, cid)
    # the buyer never paid in: three reminders hours apart, then his bid is dropped and the farmer is back at his
    # offers. No truck was ever booked and the crop never left the farm (review L1)
    # (by then the other offers are more than two days old, so Bele is already asking buyers again)
    assert v.state in (State.AWAITING_FARMER, State.BIDDING) and v.chosen is None
    assert not any(e.type in ("truck_booked", "picked_up") for e in v.events)
    assert pick["bid_id"] not in {r["bid_id"] for r in v.ranking}
    chases = [e for e in v.events if e.type == "payment_chased"]
    due = [e for e in v.events if e.type == "funds_requested"][0]
    due_at = __import__("datetime").datetime.fromisoformat(due.data["due_at"])
    gaps = [(e.at - due_at).total_seconds() / 3600 for e in chases]
    assert len(chases) == 3 and gaps[0] < C.PAYMENT_CHASE_HOURS[0] <= gaps[1] and gaps[2] >= C.PAYMENT_CHASE_HOURS[1]
    dropped = [e for e in v.events if e.type == "bid_withdrawn"][0]
    assert (dropped.at - due_at).total_seconds() / 3600 >= C.PAYMENT_CHASE_HOURS[-1]
    assert "did not pay in" in " ".join(e.data["en"] for e in v.events if e.type == "said")


@pytest.mark.parametrize("crop", ["onion", "potato", "ragi", "tur", "tomato"])
def test_every_listed_crop_gets_bids(tmp_path, crop):
    """D3: only maize used to get bids; every other crop stopped."""
    a = agent(tmp_path)
    cid = a.new_case("F1", LOT.model_copy(update={"crop": crop}), None)
    consent(a, cid, dues=False)
    v = to_options(a, cid)
    assert v.state is State.AWAITING_FARMER and len(v.ranking) >= 2
    if crop == "tomato":
        assert not v.recommendation["store_available"]
    v = sell_best(a, cid)
    assert v.state is State.AWAITING_PAYOUT_OK


def test_seeded_restart_never_reissues_an_approval_id(tmp_path):
    """S28b: a restarted seeded generator used to hand out an id that was already used."""
    a = agent(tmp_path)
    cid = a.new_case("F1", LOT, None)
    consent(a, cid, dues=False)
    b = agent(tmp_path, clock=a.clock)
    b.approve(cid, Gate.SHARE_LOT, None, "farmer", "voice")
    ids = [x["approval_id"] for x in b.view(cid).approvals]
    assert len(ids) == len(set(ids))


def test_a_buyer_has_one_live_bid_per_lot(tmp_path):
    a = agent(tmp_path)
    cid = a.new_case("F1", LOT, None)
    consent(a, cid, dues=False)
    v = a.run(cid)
    base = {"buyer_id": "WX", "buyer_name": "X", "buyer_kind": "trader", "mandi": "Davangere", "quantity_qtl": 20,
            "distance_km": 5, "payment_delay_days": 1, "pickup_by_buyer": False, "firm": True}
    v = a._emit(v, ("bid_received", "buyer:WX", {**base, "bid_id": "b1", "price_per_qtl": 1500}))
    v = a._emit(v, ("bid_received", "buyer:WX", {**base, "bid_id": "b2", "price_per_qtl": 1550}))
    mine = [b for b in v.bids if b["buyer_id"] == "WX"]
    assert [b["bid_id"] for b in mine] == ["b2"]


def test_village_load_is_told_to_buyers_and_the_farmer_and_pays_what_it_said(tmp_path):
    """Three neighbours list maize in the same week. Buyers are told the size of the load and nothing about who is
    in it. Each farmer hears the solo-truck figure plus what a shared truck would add. When all three pick the same
    buyer, each gets exactly that much more than he was told."""
    a = agent(tmp_path)
    ids = []
    for f in ("F1", "F2", "F3"):
        cid = a.new_case(f, LOT, None)
        consent(a, cid, dues=False)
        ids.append(cid)
    for cid in ids:
        a.run(cid)
    terms = [[e for e in a.view(c).events if e.type == "bids_invited"][-1].data["terms"] for c in ids]
    assert "village_load" not in terms[0]  # the first lot went out alone; the next two were sent as part of a load
    assert terms[2]["village_load"] == {"lots": 3, "quantity_qtl": 60.0}
    assert set(terms[2]["village_load"]) == {"lots", "quantity_qtl"}  # no farmer id, name, debt or case id
    a.clock.advance(300)
    picks, told = [], []
    for cid in ids:
        v = a.run(cid)
        pick = next(r for r in v.ranking if not r["pickup_by_buyer"] and r["mandi"] == "Davangere")
        # 20 quintal alone pays the Rs 1,500 minimum fare; on a 60 quintal truck his share is Rs 500
        assert pick["truck_paise"] == 1500_00 and pick["shared_truck_gain_paise"] == 1000_00
        said = [e for e in v.events if e.type == "said"][-1].data["en"]
        assert "2 more farmers from your village" in said and "on one truck, the truck costs you" in said
        assert v.recommendation["village_load"]["quantity_qtl"] == 60.0
        picks.append(pick)
        told.append(pick["in_hand_paise"])
        a.approve(cid, Gate.ACCEPT_SALE, a.amount_for(cid, "sell", pick["bid_id"]), "farmer", "voice")
        a.choose(cid, "sell", pick["bid_id"])
        a.run(cid)
    a.clock.advance(60 * 24 * picks[0]["payment_delay_days"] + 1)
    for cid in ids:
        a.run(cid)
    for cid, pick, t in zip(ids, picks, told):
        v = through_pickup(a, cid)
        assert len(a.view(cid).truck["shared_with"]) == 2
        assert v.settlement["farmer_paise"] == t + pick["shared_truck_gain_paise"]


def test_a_lot_on_its_own_hears_nothing_about_a_village_load(tmp_path):
    a = agent(tmp_path)
    cid = a.new_case("F1", LOT, None)
    consent(a, cid, dues=False)
    a.clock.advance(300)
    v = a.run(cid)
    assert all(r["shared_truck_gain_paise"] == 0 for r in v.ranking)
    assert "village_load" not in (v.recommendation or {})
    assert "from your village" not in [e for e in v.events if e.type == "said"][-1].data["en"]


def test_a_lot_smaller_than_its_truck_is_never_offered_for_nothing(tmp_path):
    """Hunt 18 Dec: 0.5 quintal of tomato (Rs 410 a lot) against a Rs 2,010 truck was offered as "Rs 0 in your hand";
    his yes made the buyer pay and the crop load, and only then did settlement refuse it. Offers under the truck's
    cost are never put to him; when every offer is one he is told so, and the crop never leaves him."""
    a = agent(tmp_path, seed=6)  # seed 6: no buyer collects it himself, so every offer pays a truck
    cid = a.new_case("F1", LOT.model_copy(update={"crop": "tomato", "quantity_qtl": 0.5}), None, lang="en")
    consent(a, cid, dues=False)
    v = to_options(a, cid)
    assert v.state is State.STOPPED
    assert v.ranking == [] or all(r["cash_paise"] <= 0 for r in v.ranking)
    said = " ".join(e.data["en"] for e in v.events if e.type == "said")
    assert "less than the truck" in said
    assert v.chosen is None and v.truck is None and not v.funds


def test_an_offer_under_the_truck_is_left_out_when_others_pay(tmp_path):
    """The same rule when only some offers are under the truck: those are dropped, the rest are offered."""
    a = agent(tmp_path, seed=7)  # seed 7: one buyer collects the 0.5 quintal himself, the others would pay a truck
    cid = a.new_case("F1", LOT.model_copy(update={"crop": "tomato", "quantity_qtl": 0.5}), None)
    consent(a, cid, dues=False)
    v = to_options(a, cid)
    assert v.state is State.AWAITING_FARMER
    assert len(v.bids) > len(v.ranking) >= 1 and all(r["cash_paise"] > 0 for r in v.ranking)
