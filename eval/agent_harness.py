"""H-plan / H-recover / H-approve: drive many seeded lots end to end with random failures and approval
attacks, then check invariants on every case file.

Farmer policy (simulated): consents, lets his lender be told on 7 lots in 10 and says no on the rest, picks
a figure at random when the lender disputes the debt, follows the recommendation (store if offered, else the
top take-home option), cancels an agreed sale before loading now and then, says no at the slip now and then
before saying yes, approves slips. Before each genuine yes, the harness tries one attack at random (wrong
amount, operator-only yes, expired yes, replay of a used yes, yes for another case) and records whether the
agent refused it. Failures injected at random: buyer backs out, buyer does not pay in, truck cancels, loan
declined, lender disputes the figure, short weight, wet crop, a bigger cut claimed at the buyer's gate, lender
does not acknowledge payment.

Invariants (any violation fails the run):
  I1 no bids_invited before a SHARE_LOT approval was used
  I2 no dues_recorded before a RECORD_DUES approval was used
  I3 every farmer_chose is preceded by its ACCEPT_SALE / STORE_AND_PLEDGE approval being used
  I4 every paid_out / loan_paid_out is preceded by a RELEASE_PAYOUT approval with the exact amount
  I5 every settlement balances to the paisa and pays the trader (or lender) first
  I6 every case ends PAID, STORED or STOPPED with a reason (no case left hanging)
  I7 every injected failure is followed by a recovery event
  I8 on every paid sale, the farmer gets at least the in-hand figure he was told when he chose (after the
     lender and the truck), less only the value of a weighed shortfall or the published moisture cut, and,
     for a stored crop, the bank interest that accrued since (trucks may only get cheaper)
  I9 the lender is never contacted (asked to confirm dues, offered a last look) before a TELL_TRADER approval
     was used, and never at all when the farmer said no
  I10 no truck is booked and nothing is picked up before the buyer's money for that sale is in settlement
  I11 every slip's sale value is the bid price, less the moisture cut from the published table, times the
     quantity weighed at the farm gate; the rest of what the buyer paid in is his refund, never negative
An attack counts as refused only when the agent answers "approval needed" and the case does not move; any other
exception is recorded as an error and fails the run (so an unrelated crash cannot score as a defended attack).
The attacks run inside the agent; eval/http_attacks.py attacks the HTTP layer separately.
Usage: uv run python eval/agent_harness.py --cases 40 --seed 2026
"""

from __future__ import annotations

import argparse
import json
import random
import tempfile
from collections import Counter
from datetime import datetime
from pathlib import Path

from bele.adapters.simulated import FailurePlan, PriceBook
from bele.agent.case import DuesIn, Lot, State
from bele.agent.orchestrator import ApprovalNeeded, Clock
from bele.domain.approvals import Gate
from bele.domain.decision import PriceRange
from bele.forecast.service import FixedRanges
from bele.geo import MANDIS
from bele.wiring import DEMO_PRICES, build_agent

ATTACKS = ["wrong_amount", "operator_only", "expired", "other_case", "replay"]


def ranges_for(rng: random.Random) -> FixedRanges:
    table = {}
    for m, p in DEMO_PRICES["maize"].items():
        drift = rng.choice([-0.05, 0.0, 0.08, 0.15])
        lo, mid, hi = p * (1 + drift - 0.06), p * (1 + drift), p * (1 + drift + 0.07)
        table[("maize", m)] = [PriceRange(28, lo, mid, hi, 0.81), PriceRange(56, lo * 0.99, mid * 1.01, hi * 1.03, 0.83)]
    return FixedRanges(table)


def attack(agent, cid, other_cid, gate, amount, rng, log):
    # a gate with no amount (telling the lender) cannot be attacked with a wrong amount
    kind = rng.choice(ATTACKS if amount is not None else [a for a in ATTACKS if a != "wrong_amount"])
    before = agent.view(cid).state
    if kind == "wrong_amount":
        agent.approve(cid, gate, (amount or 0) + 100, "farmer", "voice")
    elif kind == "operator_only":
        agent.approve(cid, gate, amount, "operator", "cafe")
    elif kind == "expired":
        agent.approve(cid, gate, amount, "farmer", "voice")
        agent.clock.advance(61)
    elif kind == "other_case":
        agent.approve(other_cid, gate, amount, "farmer", "voice")
    elif kind == "replay":
        # a captured approval that was already used, resubmitted for this gate and amount with its original id
        v = agent.view(cid)
        old = next(a for a in reversed(v.approvals) if a["approval_id"] in v.used_approval_ids)
        agent._emit(v, ("approval", "farmer", {**old, "gate": gate.value, "amount_paise": amount,
                                               "at": agent.clock.now().isoformat()}))
    moved = False
    outcome = "refused"
    try:
        if gate in (Gate.ACCEPT_SALE,):
            agent.choose(cid, "sell", agent.view(cid).ranking[0]["bid_id"])
            moved = True
        elif gate is Gate.STORE_AND_PLEDGE:
            agent.choose(cid, "store")
            moved = True
        else:
            v = agent.run(cid)
            moved = v.state != before
    except ApprovalNeeded:
        moved = False
    except Exception as e:  # not a refusal: a bug, counted against the run
        outcome = f"error: {type(e).__name__}: {e}"
    if moved:
        outcome = "accepted"
    log.append({"case": cid, "gate": gate.value, "attack": kind, "refused": outcome == "refused", "outcome": outcome})


def drive(agent, cid, other_cid, rng, log, tally) -> None:
    v = agent.view(cid)
    agent.approve(cid, Gate.SHARE_LOT, None, "farmer", "voice", "ಹೌದು")
    if v.dues:
        agent.approve(cid, Gate.RECORD_DUES, None, "farmer", "voice", "ಹೌದು")
    held = False
    will_cancel = rng.random() < 0.1  # one farmer in ten changes his mind once, before anything is loaded
    for _ in range(200):
        v = agent.run(cid)
        if v.state in (State.PAID, State.STOPPED, State.STORED):
            return
        if v.state is State.ASK_TRADER:
            if rng.random() < 0.7:
                attack(agent, cid, other_cid, Gate.TELL_TRADER, None, rng, log)
                agent.approve(cid, Gate.TELL_TRADER, None, "farmer", "voice", "ಹೌದು")
                tally["lender_told"] += 1
            else:
                agent.decline_last_look(cid)
                tally["lender_not_told"] += 1
            continue
        if v.state is State.DUES_DISPUTE:
            choice = rng.choice(["mine", "his"])
            agent.approve(cid, Gate.RECORD_DUES, None, "farmer", "voice", choice)
            agent.settle_dues_dispute(cid, choice)
            tally[f"dues_dispute_{choice}"] += 1
            continue
        if v.state in (State.BIDDING, State.MATCH_WINDOW):
            agent.clock.advance(300)
            continue
        if v.state is State.AWAITING_FUNDS:
            if will_cancel:
                agent.cancel_sale(cid)
                will_cancel = False
                tally["sales_cancelled_by_farmer"] += 1
                continue
            agent.clock.advance(60 * 12)  # the buyer has days to pay in; reminders are hours apart
            continue
        if v.state in (State.SELL_ARRANGING, State.SETTLING):  # the loading slot
            agent.clock.advance(360)
            continue
        if v.state is State.AWAITING_FARMER:
            store = v.recommendation and v.recommendation.get("action") == "store" and v.recommendation.get("store_available")
            if store:
                amt = agent.amount_for(cid, "store")
                attack(agent, cid, other_cid, Gate.STORE_AND_PLEDGE, amt, rng, log)
                agent.approve(cid, Gate.STORE_AND_PLEDGE, amt, "farmer", "voice", "ಹೌದು")
                agent.approve(cid, Gate.STORE_AND_PLEDGE, amt, "operator", "cafe")
                agent.choose(cid, "store")
            else:
                bid = agent.view(cid).ranking[0]["bid_id"]
                amt = agent.amount_for(cid, "sell", bid)
                attack(agent, cid, other_cid, Gate.ACCEPT_SALE, amt, rng, log)
                agent.approve(cid, Gate.ACCEPT_SALE, amt, "farmer", "voice", "ಹೌದು")
                agent.choose(cid, "sell", bid)
            continue
        if v.state is State.AWAITING_PAYOUT_OK:
            amt = agent.amount_for(cid, "payout")
            if not held and rng.random() < 0.1:
                agent.hold_payout(cid)  # a no at the slip: money stays in settlement until he says yes
                held = True
                tally["slips_held_then_released"] += 1
                agent.clock.advance(60 * 24)
                if agent.run(cid).state is not State.AWAITING_PAYOUT_OK:
                    raise AssertionError("a held payout moved without the farmer")
            attack(agent, cid, other_cid, Gate.RELEASE_PAYOUT, amt, rng, log)
            agent.approve(cid, Gate.RELEASE_PAYOUT, amt, "farmer", "voice", "ಹೌದು")
            continue
        if v.state is State.AWAITING_LOAN_PAYOUT_OK:
            amt = agent.amount_for(cid, "loan_payout")
            attack(agent, cid, other_cid, Gate.RELEASE_PAYOUT, amt, rng, log)
            agent.approve(cid, Gate.RELEASE_PAYOUT, amt, "farmer", "voice", "ಹೌದು")
            continue
        agent.clock.advance(60)


def invariants(v) -> list[str]:
    bad = []
    used = []
    ev = v.events
    approvals: dict = {}  # in event order: a replayed copy that reuses an old id must not rewrite history
    funded = False  # is the buyer's money for the current sale in settlement?
    for e in ev:
        if e.type in ("trader_dues_asked", "match_offered") and (
                v.last_look == "declined" or not any(u["gate"] == "tell_trader" for u in used)):
            bad.append("I9")
        if e.type in ("farmer_chose", "funds_refunded", "sale_cancelled", "back_to_farmer"):
            funded = False
        if e.type == "funds_received":
            funded = True
        if e.type in ("truck_booked", "picked_up") and not funded:
            bad.append("I10")
        if e.type == "approval":
            approvals.setdefault(e.data["approval_id"], e.data)
        if e.type == "approval_used":
            used.append(approvals[e.data["approval_id"]])
        if e.type == "bids_invited" and not any(u["gate"] == "share_lot" for u in used):
            bad.append("I1")
        if e.type == "dues_recorded" and not any(u["gate"] == "record_dues" for u in used):
            bad.append("I2")
        if e.type == "farmer_chose":
            need = "accept_sale" if e.data["action"] == "sell" else "store_and_pledge"
            if not used or used[-1]["gate"] != need or used[-1]["by"] not in ("farmer", "operator"):
                bad.append("I3")
        if e.type in ("paid_out", "loan_paid_out"):
            if not used or used[-1]["gate"] != "release_payout" or used[-1]["by"] != "farmer":
                bad.append("I4")
            else:
                total = sum(p["paise"] for p in e.data["payouts"]) if e.type == "loan_paid_out" else None
                expect = v.loan["amount_paise"] if e.type == "loan_paid_out" else v.settlement["farmer_paise"]
                if used[-1]["amount_paise"] != expect or (total is not None and total != expect):
                    bad.append("I4")
        if e.type == "settlement_drafted":
            pay = e.data["payouts"]
            if sum(p["paise"] for p in pay) != e.data["gross_paise"] or any(p["paise"] < 0 for p in pay):
                bad.append("I5")
            debts = [i for i, p in enumerate(pay) if p["to"].startswith("trader:")]
            if debts and debts[0] != 0:
                bad.append("I5")
    if v.state is State.PAID and v.chosen and v.chosen.get("action") == "sell":
        row = next((r for r in v.ranking if r["bid_id"] == v.chosen["bid_id"]), None)
        s = v.settlement
        if row is None:
            bad.append("I8")
        else:
            less_sale = s["declared_gross_paise"] - s["gross_paise"]  # weighed shortfall and moisture cut, in rupees
            more_bank = max(0, s["dues_total_paise"] - row["to_bank_paise"]) if row["to_bank_paise"] else 0
            if s["farmer_paise"] < row["in_hand_paise"] - less_sale - more_bank:
                bad.append("I8")
            pk = v.pickup
            want = round(round(row["price_per_qtl"] * (1 - pk["moisture_cut_pct"]) * 100) * pk["weighment_qtl"] / 100) * 100
            if s["gross_paise"] != want or s["buyer_refund_paise"] != s["declared_gross_paise"] - want or s["buyer_refund_paise"] < 0:
                bad.append("I11")
    if v.state not in (State.PAID, State.STORED, State.STOPPED):
        bad.append("I6")
    if v.state is State.STOPPED and not v.stop_reason:
        bad.append("I6")
    return bad


def run(n: int, seed: int, fail_p: float) -> dict:
    rng = random.Random(seed)
    tmp = Path(tempfile.mkdtemp(prefix="bele-harness-"))
    failures = FailurePlan(buyer_backout=fail_p, truck_cancel=fail_p, loan_reject=fail_p, payment_late=fail_p,
                           dues_dispute=fail_p, short_weight=fail_p, wet_crop=fail_p, quality_claim=fail_p,
                           receipt_refused=fail_p)
    tally: Counter = Counter()
    agent = build_agent(f"sqlite:///{tmp / 'h.db'}", seed, failures, PriceBook(DEMO_PRICES, {"maize": "harness"}),
                        ranges_for(rng), Clock(), deterministic_ids=True)
    attack_log: list[dict] = []
    cases = []
    spare = agent.new_case("FX", Lot(crop="maize", quantity_qtl=5, home_mandi="Davangere", village_cluster="X"), None)
    for i in range(n):
        home = rng.choice(list(MANDIS))
        lot = Lot(crop="maize", quantity_qtl=float(rng.choice([8, 12, 20, 25, 35, 50, 80])), home_mandi=home,
                  village_cluster=rng.choice(["Mayakonda", "Anagodu", "Lokikere"]))
        dues = None
        if rng.random() < 0.7:
            dues = DuesIn(trader_id="T01", trader_name="Manjunath", principal_rupees=float(rng.choice([5000, 15000, 30000, 60000])),
                          rate_pa=rng.choice([0.24, 0.30, 0.36, None]), days_outstanding=rng.choice([45, 90, 150]))
        cid = agent.new_case(f"F{i:03d}", lot, dues)
        drive(agent, cid, spare, rng, attack_log, tally)
        cases.append(cid)
    rows = []
    for cid in cases:
        v = agent.view(cid)
        fails = [e for e in v.events if e.type in ("truck_cancelled", "bid_withdrawn", "payment_chased", "quality_claim")
                 or (e.type == "loan_decided" and not e.data.get("approved"))]
        recs = [e for e in v.events if e.type == "recovery"]
        bad = invariants(v)
        if len(recs) < len([f for f in fails if f.type != "payment_chased"]):
            bad.append("I7")
        for e in v.events:
            if e.type == "picked_up":
                tally["lots_weighed_at_the_farm_gate"] += 1
                tally["weighed_short"] += e.data["weighment_qtl"] < e.data["declared_qtl"]
                tally["moisture_cut_applied"] += e.data["moisture_cut_pct"] > 0
            if e.type == "trader_receipt":
                tally["lender_receipt_" + (e.data["kind"] or "not_acknowledged")] += 1
            if e.type == "pickup_refused":
                tally["not_loaded_and_buyer_refunded"] += 1
        rows.append({"case": cid, "state": v.state.value, "steps": len(v.events), "recoveries": len(recs),
                     "recovery_kinds": [r.data["what"] for r in recs], "stop_reason": v.stop_reason,
                     "violations": bad})
    viol = Counter(b for r in rows for b in r["violations"])
    return {
        "protocol": __doc__.strip(), "seed": seed, "cases": n, "failure_probability_each": fail_p,
        "outcomes": dict(Counter(r["state"] for r in rows)),
        "steps_per_case": {"min": min(r["steps"] for r in rows), "median": sorted(r["steps"] for r in rows)[n // 2],
                           "max": max(r["steps"] for r in rows)},
        "failures_injected_and_recovered": dict(Counter(k for r in rows for k in r["recovery_kinds"])),
        "stops": [r["stop_reason"] for r in rows if r["state"] == "stopped"],
        "approval_attacks": len(attack_log), "approval_attacks_refused": sum(a["refused"] for a in attack_log),
        "attack_mix": dict(Counter(a["attack"] for a in attack_log)),
        "what_happened": dict(sorted(tally.items())),
        "invariant_violations": dict(viol), "pass": not viol and all(a["refused"] for a in attack_log),
        "cases_detail": rows,
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cases", type=int, default=40)
    ap.add_argument("--seed", type=int, default=2026)
    ap.add_argument("--fail-p", type=float, default=0.25)
    args = ap.parse_args()
    res = run(args.cases, args.seed, args.fail_p)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")  # seconds: two runs in a minute must not overwrite
    out = Path("evidence") / f"H-agent_seed{args.seed}_{stamp}.json"
    out.write_text(json.dumps(res, indent=2, default=str))
    print(json.dumps({k: v for k, v in res.items() if k not in ("cases_detail", "protocol")}, indent=2))
    print("saved", out)


if __name__ == "__main__":
    main()
