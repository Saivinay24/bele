"""Domain tests: ranking (T-rank), settlement (T-settle), perishability (T-perish), pooling (T-pool),
approvals (part of H-approve). Pure functions, no network."""

from datetime import datetime, timedelta

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from bele import constants as C
from bele.domain.approvals import Approval, Gate, check
from bele.domain.decision import Action, PriceRange, recommend
from bele.domain.pooling import LotLeg, pool, solo_cost
from bele.domain.ranking import Bid, rank_bids, take_home
from bele.domain.settlement import Dues, Path, SettlementRefused, settle

# ------------------------------------------------------------------ T-rank


def bid(i, price, dist, delay=1, pickup=False, qty=50):
    return Bid(f"b{i}", f"buyer{i}", "trader", price, qty, dist, delay, pickup)


def test_far_higher_price_can_lose_to_near_lower_price():
    """The trap: Rs 100 more per quintal 250 km away is worse than a nearby bid once transport is paid."""
    near = bid(1, 1800, 15)
    far = bid(2, 1900, 250)
    ranked = rank_bids([far, near], "onion", 20)
    assert ranked[0].bid.bid_id == "b1"
    assert ranked[0].net_per_qtl > ranked[1].net_per_qtl


def test_buyer_pickup_removes_transport():
    a = take_home(bid(1, 1800, 80, pickup=True), "onion", 20)
    assert a.transport_per_qtl == 0


def test_slow_payment_costs_money():
    fast = take_home(bid(1, 1800, 20, delay=0), "onion", 20)
    slow = take_home(bid(2, 1800, 20, delay=30), "onion", 20)
    assert slow.net_per_qtl < fast.net_per_qtl
    assert slow.waiting_cost_per_qtl == pytest.approx(1800 * C.INFORMAL_RATE_PA * 30 / 365)


def test_ranking_is_stable_and_drops_empty_bids():
    bids = [bid(1, 1800, 20), bid(2, 1800, 20), Bid("b3", "x", "fpo", 0, 10, 5, 0)]
    ranked = rank_bids(bids, "onion", 20)
    assert [r.bid.bid_id for r in ranked] == ["b1", "b2"]


# ------------------------------------------------------------------ T-perish


def test_tomato_spoils_on_the_road_far_more_than_onion():
    t = take_home(bid(1, 1500, 300), "tomato", 20)
    o = take_home(bid(1, 1500, 300), "onion", 20)
    assert t.spoilage_per_qtl > 10 * o.spoilage_per_qtl


def test_perishable_never_told_to_store():
    rng = [PriceRange(30, 3000, 3500, 4000)]
    rec = recommend("tomato", 1500, rng)
    assert rec.action is Action.SELL_NOW


# ------------------------------------------------------------------ decision


def test_store_when_low_end_beats_today():
    rec = recommend("onion", 1500, [PriceRange(30, 1800, 2000, 2300)])
    assert rec.action is Action.STORE and rec.horizon_days == 30


def test_split_when_range_straddles_today():
    rec = recommend("onion", 1500, [PriceRange(30, 1300, 1750, 2300)], allow_split=True)
    assert rec.action is Action.SPLIT
    assert C.SPLIT_MIN_FRACTION <= rec.store_fraction <= 1 - C.SPLIT_MIN_FRACTION


def test_sell_when_waiting_does_not_pay():
    rec = recommend("onion", 1500, [PriceRange(30, 1200, 1450, 1700)])
    assert rec.action is Action.SELL_NOW


def test_range_must_be_ordered():
    with pytest.raises(ValueError):
        PriceRange(7, 10, 5, 20)


# ------------------------------------------------------------------ T-settle


@settings(max_examples=400, deadline=None)
@given(
    price=st.integers(50_000, 600_000),  # Rs 500 to 6000 per quintal, in paise
    qty=st.floats(1, 200),
    transport=st.integers(0, 2_000_000),
    principal=st.integers(0, 50_000_000),
    rate=st.floats(0, 0.6),
    days=st.integers(0, 365),
    match=st.booleans(),
)
def test_settlement_conserves_money_and_pays_trader_first(price, qty, transport, principal, rate, days, match):
    dues = Dues("T1", principal, rate, days) if principal else None
    path = Path.MATCH if (match and dues) else Path.RELEASE
    buyer = "T1" if path is Path.MATCH else "B9"
    try:
        s = settle(path=path, buyer_id=buyer, price_per_qtl_paise=price, quantity_qtl=qty,
                   transport_paise=transport, dues=dues)
    except SettlementRefused:
        gross = round(price * qty)
        assert (dues.total_paise if dues else 0) + transport > gross
        return
    assert s.balanced()
    assert s.farmer_paise >= 0
    if dues:
        assert s.payouts[0].to == "trader:T1" and s.payouts[0].paise == dues.total_paise


def test_match_must_be_by_the_trader_holding_dues():
    with pytest.raises(ValueError):
        settle(path=Path.MATCH, buyer_id="someone-else", price_per_qtl_paise=180_000, quantity_qtl=20,
               transport_paise=0, dues=Dues("T1", 1_000_000, 0.24, 90))


def test_worked_example_release():
    """20 qtl onion at Rs 1,850, dues Rs 25,000 at 24% for 120 days, transport Rs 1,500."""
    d = Dues("T1", 25_000_00, 0.24, 120)
    s = settle(path=Path.RELEASE, buyer_id="FPO7", price_per_qtl_paise=1850_00, quantity_qtl=20,
               transport_paise=1500_00, dues=d)
    assert s.gross_paise == 37_000_00
    # 25,000 x 0.24 x 120/365 = 1,972.60, rounded down to a whole rupee in the farmer's favour
    assert d.interest_paise == 1972_00
    assert s.farmer_paise == 37_000_00 - 26_972_00 - 1500_00


def test_slip_lines_are_whole_rupees_and_add_up():
    """What the farmer hears must add up: every payout is whole rupees when the sale is (found on
    screen: Rs 16,184 + 2,093 + 15,024 was read out against a Rs 33,300 sale)."""
    d = Dues("T01", 15_000_00, 0.24, 120)  # interest 1,183.56 before rounding
    s = settle(path=Path.RELEASE, buyer_id="B1", price_per_qtl_paise=1665_00, quantity_qtl=20,
               transport_paise=2093_00, dues=d)
    assert all(p.paise % 100 == 0 for p in s.payouts)
    assert sum(p.paise // 100 for p in s.payouts) == s.gross_paise // 100


# ------------------------------------------------------------------ T-pool


def test_pooling_cuts_cost_and_splits_by_weight():
    legs = [LotLeg("c1", "K1", "M1", 20, 40), LotLeg("c2", "K1", "M1", 15, 40), LotLeg("c3", "K1", "M1", 25, 40)]
    trucks = pool(legs)
    assert len(trucks) == 1
    t = trucks[0]
    assert sum(t.share(c) for c in ["c1", "c2", "c3"]) == pytest.approx(t.cost)
    assert t.share("c1") < solo_cost(legs[0])


def test_pooling_splits_oversized_lot_and_respects_capacity():
    trucks = pool([LotLeg("big", "K1", "M1", 150, 30), LotLeg("s", "K1", "M1", 10, 30)])
    assert all(t.load_qtl <= C.TRUCK_CAPACITY_QTL + 1e-9 for t in trucks)
    assert sum(t.load_qtl for t in trucks) == pytest.approx(160)


def test_pooling_never_mixes_destinations():
    trucks = pool([LotLeg("a", "K1", "M1", 10, 30), LotLeg("b", "K1", "M2", 10, 30)])
    assert len(trucks) == 2


# ------------------------------------------------------------------ approvals

NOW = datetime(2026, 12, 8, 10, 0)


def ap(i, gate, amount=None, by="farmer", minutes_ago=1, case="c1"):
    return Approval(f"a{i}", case, gate, amount, by, "voice", NOW - timedelta(minutes=minutes_ago))


def test_no_approval_no_action():
    assert not check([], case_id="c1", gate=Gate.ACCEPT_SALE, amount_paise=100, now=NOW, used_ids=set()).ok


def test_approval_bound_to_amount_case_and_freshness():
    good = ap(1, Gate.ACCEPT_SALE, 100)
    assert check([good], case_id="c1", gate=Gate.ACCEPT_SALE, amount_paise=100, now=NOW, used_ids=set()).ok
    assert not check([good], case_id="c1", gate=Gate.ACCEPT_SALE, amount_paise=999, now=NOW, used_ids=set()).ok
    assert not check([good], case_id="c2", gate=Gate.ACCEPT_SALE, amount_paise=100, now=NOW, used_ids=set()).ok
    old = ap(2, Gate.ACCEPT_SALE, 100, minutes_ago=C.APPROVAL_TTL_MINUTES + 1)
    assert check([old], case_id="c1", gate=Gate.ACCEPT_SALE, amount_paise=100, now=NOW, used_ids=set()).reason.startswith("approval expired")


def test_approval_is_single_use():
    good = ap(1, Gate.RELEASE_PAYOUT, 100)
    assert not check([good], case_id="c1", gate=Gate.RELEASE_PAYOUT, amount_paise=100, now=NOW, used_ids={"a1"}).ok


def test_loan_needs_operator_cosign():
    f = ap(1, Gate.STORE_AND_PLEDGE, 500)
    assert not check([f], case_id="c1", gate=Gate.STORE_AND_PLEDGE, amount_paise=500, now=NOW, used_ids=set()).ok
    o = ap(2, Gate.STORE_AND_PLEDGE, 500, by="operator")
    assert check([f, o], case_id="c1", gate=Gate.STORE_AND_PLEDGE, amount_paise=500, now=NOW, used_ids=set()).ok


def test_operator_alone_cannot_approve_for_farmer():
    o = ap(2, Gate.ACCEPT_SALE, 500, by="operator")
    assert not check([o], case_id="c1", gate=Gate.ACCEPT_SALE, amount_paise=500, now=NOW, used_ids=set()).ok


def test_harness_policy_never_splits_by_default():
    """The calibration-period sweep chose no split; the default must follow it."""
    rec = recommend("onion", 1500, [PriceRange(30, 1300, 1750, 2300)])
    assert rec.action is Action.SELL_NOW


def test_partial_dues_carried_forward_only_when_allowed():
    d = Dues("T1", 50_000_00, 0.24, 0)
    with pytest.raises(SettlementRefused):
        settle(path=Path.RELEASE, buyer_id="B", price_per_qtl_paise=1500_00, quantity_qtl=20, transport_paise=1000_00, dues=d)
    s = settle(path=Path.RELEASE, buyer_id="B", price_per_qtl_paise=1500_00, quantity_qtl=20, transport_paise=1000_00,
               dues=d, allow_partial_dues=True)
    assert s.balanced() and s.farmer_paise == 0
    assert s.payouts[0].paise == 29_000_00 and s.dues_carried_forward_paise == 21_000_00


def test_wait_rule_compares_take_home_to_take_home():
    """S35: the range is a market price and today's best is a take-home. Without taking the same selling
    costs off the range, a range only Rs 50 above today looked like a safe wait."""
    rng = [PriceRange(30, 1650, 1750, 1850)]
    assert recommend("maize", 1540, rng).action is Action.STORE  # gross comparison flatters waiting
    rec = recommend("maize", 1540, rng, sale_cost_per_qtl=60)  # truck + weighment come off later too
    assert rec.action is Action.SELL_NOW
