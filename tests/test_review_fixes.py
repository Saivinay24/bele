"""Tests for the fixes made after the 9 Dec 2026 jury review (docs/FIX_PLAN_2026-12-09.md).

Each test names the review finding it answers: consent wording (V3 to V6, R2), money before the truck (L1),
the lender as a party (L5), weight and quality at the farm gate (L3), a no at the slip (L6), the Cafe operator
as a witness (L8)."""

import pytest

from bele import constants as C
from bele.adapters.simulated import FailurePlan
from bele.agent.case import DuesIn, State
from bele.agent.messages import rs
from bele.agent.orchestrator import ApprovalNeeded
from bele.domain.approvals import Gate

from test_agent import DUES, LOT, RISING, agent, consent, sell_best, through_pickup, to_options


def said(v) -> str:
    return " ".join(e.data["en"] for e in v.events if e.type == "said")


def types(v) -> list[str]:
    return [e.type for e in v.events]


def test_consent_reads_the_whole_debt_back(tmp_path):
    """V3, V4: amount, rate in rupees per hundred per month, months, and today's total, before any yes."""
    a = agent(tmp_path)
    v = a.view(a.new_case("F1", LOT, DUES))
    en, kn = v.last_message_en, v.last_message_kn
    assert "₹15,000" in en and "2 rupees per hundred per month" in en and "for 4 months" in en
    assert "₹16,200 today" in en and "Manjunath's book" in en
    assert "₹15,000" in kn and "₹16,200" in kn and "ನೂರಕ್ಕೆ ತಿಂಗಳಿಗೆ 2 ರೂಪಾಯಿ" in kn


def test_consent_says_when_the_rate_was_assumed_and_when_there_are_no_dues(tmp_path):
    a = agent(tmp_path)
    no_rate = DuesIn(trader_id="T01", trader_name="Manjunath", principal_rupees=15000, rate_pa=None, days_outstanding=90)
    v = a.view(a.new_case("F1", LOT, no_rate))
    assert "You did not say the interest, so I used 2 rupees" in v.last_message_en
    v = a.view(a.new_case("F2", LOT, None))
    assert "you owe no trader anything" in v.last_message_en


def test_nobody_contacts_the_lender_before_the_farmer_says_so(tmp_path):
    """R2, L4, L12: telling the lender is its own question with its own gate."""
    a = agent(tmp_path)
    cid = a.new_case("F1", LOT, DUES)
    a.approve(cid, Gate.SHARE_LOT, None, "farmer", "voice", "ಹೌದು")
    a.approve(cid, Gate.RECORD_DUES, None, "farmer", "voice", "ಹೌದು")
    v = a.run(cid)
    assert v.state is State.ASK_TRADER and "Shall I ask Manjunath himself" in v.last_message_en
    a.clock.advance(600)
    v = a.run(cid)
    assert v.state is State.ASK_TRADER  # no answer, no contact, no bids
    assert not {"trader_dues_asked", "match_offered", "bids_invited"} & set(types(v))
    # a yes for something else does not open this gate
    a.approve(cid, Gate.SHARE_LOT, None, "farmer", "voice", "ಹೌದು")
    assert a.run(cid).state is State.ASK_TRADER


def test_a_no_skips_the_last_look_and_the_lender_is_still_paid_first(tmp_path):
    a = agent(tmp_path)
    cid = a.new_case("F1", LOT, DUES)
    consent(a, cid, tell=False)
    v = to_options(a, cid)
    assert v.state is State.AWAITING_FARMER and v.last_look == "declined"
    assert not {"trader_dues_asked", "match_offered", "match_answer"} & set(types(v))
    invite = [e for e in v.events if e.type == "bids_invited"][0]
    assert "last_look_by_lender" not in invite.data["terms"]
    v = sell_best(a, cid)
    assert v.settlement["payouts"][0]["to"] == "trader:T01" and v.settlement["payouts"][0]["paise"] == 1620000


def test_buyers_are_told_the_rules_before_they_bid(tmp_path):
    """A3: pay before pickup, farm-gate weighing, the moisture table, and whether a last look applies."""
    a = agent(tmp_path)
    cid = a.new_case("F1", LOT.model_copy(update={"moisture_pct": 13.0}), DUES)
    consent(a, cid)
    v = to_options(a, cid)
    t = [e for e in v.events if e.type == "bids_invited"][0].data["terms"]
    assert t == {"pay_before_pickup": True, "weighed_at_farm_gate": True, "moisture_base_pct": 14.0,
                 "moisture_cut_per_point": C.MOISTURE_CUT_PER_POINT, "moisture_reject_pct": 18.0,
                 "moisture_at_listing_pct": 13.0, "grade": None,
                 "last_look": {"possible_on_any_lot": True, "beat_by_per_qtl": 10.0}, "buyer_fee_per_qtl": 10.0,
                 "gate_tolerance": {"weight_pct": 0.5, "moisture_points": 1.0}, "no_payin_cooldown_days": 30}
    # a lot with a lender and a lot without one show a buyer the same last-look rule: the debt does not leak
    c2 = a.new_case("F2", LOT, None)
    consent(a, c2, dues=False)
    t2 = [e for e in to_options(a, c2).events if e.type == "bids_invited"][0].data["terms"]
    assert t2["last_look"] == t["last_look"]


def test_lender_disputes_the_figure_and_only_the_farmer_decides(tmp_path):
    """L5: the lender confirms the amount or answers with his own. Bele never pays more than the farmer agreed."""
    for choice in ("mine", "his"):
        a = agent(tmp_path, failures=FailurePlan(forced={"dues_dispute"}), db=f"{choice}.db")
        cid = a.new_case("F1", LOT, DUES)
        consent(a, cid)
        v = a.run(cid)
        assert v.state is State.DUES_DISPUTE and "Which amount should the sale pay him" in v.last_message_en
        his = v.trader_dues["total_paise"]
        assert his > 1620000 and "bids_invited" not in types(v)
        with pytest.raises(ApprovalNeeded):
            a.settle_dues_dispute(cid, choice)  # needs his own fresh yes
        a.approve(cid, Gate.RECORD_DUES, None, "farmer", "tap", choice)
        a.settle_dues_dispute(cid, choice)
        v = to_options(a, cid)
        assert v.state in (State.AWAITING_FARMER, State.MATCH_WINDOW)
        if v.state is State.MATCH_WINDOW:
            a.clock.advance(200)
            v = a.run(cid)
        v = sell_best(a, cid)
        paid_trader = v.settlement["payouts"][0]["paise"]
        if choice == "mine":
            assert paid_trader == 1620000 and v.settlement["disputed_by_lender_paise"] == his - 1620000
            assert "is disputed and is not paid" in v.last_message_en
        else:
            assert paid_trader == his and v.settlement["disputed_by_lender_paise"] == 0
        a.approve(cid, Gate.RELEASE_PAYOUT, v.settlement["farmer_paise"], "farmer", "voice")
        v = a.run(cid)
        assert v.state is State.PAID
        assert v.trader_receipt["kind"] == ("part" if choice == "mine" else "full")


def test_lender_gives_a_receipt_or_the_bank_reference_is_the_proof(tmp_path):
    for refused in (False, True):
        a = agent(tmp_path, failures=FailurePlan(forced={"receipt_refused"} if refused else set()), db=f"r{refused}.db")
        cid = a.new_case("F1", LOT, DUES)
        consent(a, cid, tell=False)
        to_options(a, cid)
        v = sell_best(a, cid)
        a.approve(cid, Gate.RELEASE_PAYOUT, v.settlement["farmer_paise"], "farmer", "voice")
        v = a.run(cid)
        assert v.state is State.PAID and v.trader_receipt["paid_paise"] == 1620000
        if refused:
            assert v.trader_receipt["acknowledged"] is False and v.trader_receipt["utr"] in v.last_message_en
        else:
            assert v.trader_receipt["kind"] == "full" and "settled in full" in v.last_message_en


def test_options_say_what_reaches_his_hand_after_the_lender(tmp_path):
    """V5: with dues of Rs 16,200 the farmer used to hear the figure before dues. Now every offer ends on the
    in-hand figure, and that figure is what settlement pays."""
    a = agent(tmp_path)
    cid = a.new_case("F1", LOT, DUES)
    consent(a, cid, tell=False)
    v = to_options(a, cid)
    best = v.ranking[0]
    assert best["to_trader_paise"] == 1620000
    assert best["in_hand_paise"] == best["cash_paise"] - 1620000
    en = v.last_message_en
    assert f"Manjunath gets ₹16,200 first" in en and f"{rs(best['in_hand_paise'] / 100)} reaches you" in en
    assert rs(best["cash_paise"] / 100) not in en  # the before-dues figure is not what he hears
    for r in v.ranking[1:3]:
        assert f"{rs(r['in_hand_paise'] / 100)} reaches you" in en
    v = sell_best(a, cid)
    assert v.settlement["farmer_paise"] == best["in_hand_paise"] == v.settlement["told_in_hand_paise"]


def test_choosing_is_two_steps_and_the_confirm_names_buyer_and_in_hand(tmp_path):
    """V6: naming an option commits nothing; the yes is to a read-back of buyer, in-hand and the rules."""
    a = agent(tmp_path)
    cid = a.new_case("F1", LOT, DUES)
    consent(a, cid, tell=False)
    v = to_options(a, cid)
    best = v.ranking[0]
    v = a.pick(cid, "sell", best["bid_id"])
    assert v.state is State.AWAITING_FARMER and v.chosen is None and v.picked["bid_id"] == best["bid_id"]
    en = v.last_message_en
    assert best["buyer_name"] in en and f"{rs(best['in_hand_paise'] / 100)} reaches you" in en
    assert "only after the buyer's money is in" in en and "Shall I confirm this sale?" in en
    assert a.run(cid).state is State.AWAITING_FARMER  # still nothing sold
    v = a.clear_pick(cid)
    assert v.picked is None


def test_no_truck_before_the_buyers_money_is_in(tmp_path):
    """L1, L2: the order used to be pickup, then payment. Now it is money, then truck."""
    a = agent(tmp_path)
    cid = a.new_case("F1", LOT, None)
    consent(a, cid, dues=False)
    v = to_options(a, cid)
    slow = max(v.ranking, key=lambda r: r["payment_delay_days"])
    assert slow["payment_delay_days"] >= 2
    a.approve(cid, Gate.ACCEPT_SALE, a.amount_for(cid, "sell", slow["bid_id"]), "farmer", "voice")
    a.choose(cid, "sell", slow["bid_id"])
    v = a.run(cid)
    assert v.state is State.AWAITING_FUNDS and v.truck is None
    a.clock.advance(60 * 24)  # a day later the buyer has still not paid: still no truck
    v = a.run(cid)
    assert v.state is State.AWAITING_FUNDS and "truck_booked" not in types(v)
    v = through_pickup(a, cid)
    t = types(v)
    assert v.state is State.AWAITING_PAYOUT_OK
    assert t.index("funds_received") < t.index("truck_booked") < t.index("picked_up") < t.index("settlement_drafted")


def test_farmer_can_cancel_until_the_truck_is_loaded(tmp_path):
    """V6, R3: an undo. The buyer is refunded, the truck released, the offers are still there."""
    a = agent(tmp_path)
    cid = a.new_case("F1", LOT, None)
    consent(a, cid, dues=False)
    v = to_options(a, cid)
    best = v.ranking[0]
    a.approve(cid, Gate.ACCEPT_SALE, a.amount_for(cid, "sell", best["bid_id"]), "farmer", "voice")
    a.choose(cid, "sell", best["bid_id"])
    a.run(cid)
    a.clock.advance(60 * 24 * best["payment_delay_days"] + 1)
    v = a.run(cid)
    assert v.state is State.SELL_ARRANGING and v.funds["received"]
    v = a.cancel_sale(cid)
    assert v.state is State.AWAITING_FARMER and v.chosen is None and v.truck is None
    assert "funds_refunded" in types(v) and "picked_up" not in types(v)
    assert "cancelled. Your crop is with you" in said(v)
    v = a.run(cid)
    if v.state is State.BIDDING:  # the buyer took days to pay in, so the other offers went stale: buyers are asked again
        assert "offers_expired" in types(v)
        v = to_options(a, cid)
    v = sell_best(a, cid)  # he can still sell
    assert v.state is State.AWAITING_PAYOUT_OK
    with pytest.raises(ValueError):
        a.cancel_sale(cid)  # loaded and weighed: too late for an undo


def test_short_weight_and_wet_crop_change_the_slip_by_the_published_table(tmp_path):
    """L3: settlement used to assume the declared quantity. Now the farm-gate weight and moisture decide it."""
    a = agent(tmp_path, failures=FailurePlan(forced={"short_weight", "wet_crop"}))
    cid = a.new_case("F1", LOT, DUES)
    consent(a, cid, tell=False)
    v = to_options(a, cid)
    best = v.ranking[0]
    v = sell_best(a, cid)
    pk, s = v.pickup, v.settlement
    assert 19.7 <= pk["weighment_qtl"] < 20 and 15.0 <= pk["moisture_pct"] <= 17.0
    cut = round((pk["moisture_pct"] - 14.0) * C.MOISTURE_CUT_PER_POINT, 4)
    assert pk["moisture_cut_pct"] == cut
    expect = round(round(best["price_per_qtl"] * (1 - cut) * 100) * pk["weighment_qtl"] / 100) * 100
    assert s["gross_paise"] == expect and s["gross_paise"] % 100 == 0
    assert s["buyer_refund_paise"] == s["declared_gross_paise"] - s["gross_paise"] > 0
    assert sum(p["paise"] for p in s["payouts"]) == s["gross_paise"]
    assert s["payouts"][0]["paise"] == 1620000  # the lender is still paid in full, first
    assert s["farmer_paise"] < best["in_hand_paise"]
    en = v.last_message_en
    assert "Weighed" in en and "Moisture read" in en and f"When you chose, I said {rs(best['in_hand_paise'] / 100)}" in en


def test_a_bigger_cut_claimed_at_the_buyers_gate_is_not_applied(tmp_path):
    """L3: the hold-up at the gate. The claim is recorded for the Cafe; the slip rests on the farm-gate reading."""
    a = agent(tmp_path, failures=FailurePlan(forced={"quality_claim"}))
    cid = a.new_case("F1", LOT, None)
    consent(a, cid, dues=False)
    v = to_options(a, cid)
    best = v.ranking[0]
    v = sell_best(a, cid)
    claim = [e for e in v.events if e.type == "quality_claim"][0].data
    assert claim["claimed_cut_pct"] == 0.075 and claim["applied"] is False and claim["sent_to_cafe"]
    assert v.settlement["farmer_paise"] == best["in_hand_paise"]
    assert "not applied" in v.last_message_en


def test_a_reading_outside_what_was_sold_is_not_loaded_and_the_buyer_is_refunded(tmp_path):
    a = agent(tmp_path)
    a.sys.transport.weigh = lambda *_a, **_k: {"simulated": True, "weighed_qtl": 20.0, "moisture_pct": 19.5,
                                               "where": "farm gate"}
    cid = a.new_case("F1", LOT, None)
    consent(a, cid, dues=False)
    to_options(a, cid)
    v = sell_best(a, cid)
    assert v.state is State.STOPPED and "moisture read 19.5%" in v.stop_reason
    t = types(v)
    assert "picked_up" not in t and t.index("pickup_refused") < t.index("funds_refunded")


def test_a_no_at_the_slip_holds_the_money_and_he_can_still_release_it(tmp_path):
    """L6: a no used to leave the buyer's money in limbo with no defined outcome."""
    a = agent(tmp_path)
    cid = a.new_case("F1", LOT, DUES)
    consent(a, cid, tell=False)
    to_options(a, cid)
    v = sell_best(a, cid)
    v = a.hold_payout(cid)
    assert v.state is State.AWAITING_PAYOUT_OK and v.payout_held and "paid_out" not in types(v)
    assert "nothing has been paid to anyone" in v.last_message_en
    a.clock.advance(60 * 24 * 3)
    assert a.run(cid).state is State.AWAITING_PAYOUT_OK  # never released by time alone
    a.approve(cid, Gate.RELEASE_PAYOUT, v.settlement["farmer_paise"], "farmer", "voice")
    v = a.run(cid)
    assert v.state is State.PAID and not v.payout_held


def test_cafe_operator_witnesses_only_after_the_farmers_own_yes(tmp_path):
    """L8: the operator could sign before the farmer had chosen."""
    a = agent(tmp_path, ranges=RISING)
    cid = a.new_case("F1", LOT, None)
    consent(a, cid, dues=False)
    to_options(a, cid)
    loan = a.amount_for(cid, "store")
    a.approve(cid, Gate.STORE_AND_PLEDGE, loan, "operator", "cafe")
    a.clock.advance(1)
    a.approve(cid, Gate.STORE_AND_PLEDGE, loan, "farmer", "voice")
    with pytest.raises(ApprovalNeeded):
        a.choose(cid, "store")  # the witness signature came before the yes it witnesses
    a.approve(cid, Gate.STORE_AND_PLEDGE, loan, "operator", "cafe")
    a.choose(cid, "store")
    v = a.pick  # noqa: B018  (store confirm text is checked below on a fresh case)
    b = agent(tmp_path, ranges=RISING, db="c.db")
    cid = b.new_case("F1", LOT, DUES)
    consent(b, cid, tell=False)
    to_options(b, cid)
    v = b.pick(cid, "store")
    assert "signs only as a witness" in v.last_message_en and "does not guarantee the loan" in v.last_message_en
    assert "goes to Manjunath first" in v.last_message_en


def test_the_lenders_quote_is_logged_beside_the_best_bid(tmp_path):
    """F4: the tied-sale gap is unmeasured. This is the instrument: his quote and the best take-home, per lot."""
    a = agent(tmp_path)
    cid = a.new_case("F1", LOT.model_copy(update={"trader_quote_per_qtl": 1450}), DUES)
    consent(a, cid, tell=False)
    v = to_options(a, cid)
    g = [e for e in v.events if e.type == "quote_gap_logged"][0].data
    assert g["trader_quote_per_qtl"] == 1450 and g["bids_simulated"] is True
    assert g["gap_per_qtl"] == round(g["best_take_home_per_qtl"] - g["trader_quote_take_home_per_qtl"], 2)
    invite = [e for e in v.events if e.type == "bids_invited"][0]
    assert "1450" not in str(invite.data)  # buyers never see what the lender quoted


def test_every_commitment_gets_a_written_copy(tmp_path):
    """C6: voice for understanding, a written slip for proof (SMS simulated)."""
    a = agent(tmp_path)
    cid = a.new_case("F1", LOT, None)
    consent(a, cid, dues=False)
    to_options(a, cid)
    v = sell_best(a, cid)
    a.approve(cid, Gate.RELEASE_PAYOUT, v.settlement["farmer_paise"], "farmer", "voice")
    v = a.run(cid)
    sms = [e for e in v.events if e.type == "receipt_sent"]
    assert len(sms) == 2 and all(e.simulated for e in sms)
    assert "Sale agreed" in sms[0].data["en"] and "credited to your account" in sms[1].data["en"]
