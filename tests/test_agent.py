"""Agent tests: plans over many steps (L1), acts in simulated systems (L2), case memory survives a restart
(L3), recovers from failures (L4), never moves money without a bound yes (L5), store path (L16)."""

from pathlib import Path

import pytest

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


def consent(a, cid, dues=True):
    a.approve(cid, Gate.SHARE_LOT, None, "farmer", "voice", "ಹೌದು")
    if dues:
        a.approve(cid, Gate.RECORD_DUES, None, "farmer", "voice", "ಹೌದು")


def to_options(a, cid):
    a.run(cid)
    a.clock.advance(300)
    return a.run(cid)


def sell_best(a, cid):
    v = a.view(cid)
    best = v.ranking[0]["bid_id"]
    a.approve(cid, Gate.ACCEPT_SALE, a.amount_for(cid, "sell", best), "farmer", "voice", "ಒಂದನೇದು, ಹೌದು")
    a.choose(cid, "sell", best)
    return a.run(cid)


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
    v = a.run(cid)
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
