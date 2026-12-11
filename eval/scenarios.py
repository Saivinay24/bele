"""S-scenarios: every realistic case a farmer, trader, buyer or attacker could bring, run against the real agent.

Each scenario builds a fresh agent on its own SQLite file (deterministic ids, fixed clock, the same simulated
adapters the harness uses, fixed price ranges so no model is loaded), drives one story end to end, and records
what Bele actually did next to what it should do. A scenario that shows a real gap is recorded as FAIL; this
script does not change any product code. HTTP scenarios use FastAPI's TestClient on the real app factory.

Usage: uv run python eval/scenarios.py      (writes evidence/S-scenarios_<YYYYMMDD-HHMM>.json)
"""

from __future__ import annotations

import json
import re
import random
import tempfile
import traceback
from datetime import datetime
from pathlib import Path

from bele import constants as C
from bele.adapters.simulated import FailurePlan, PriceBook
from bele.agent.case import DuesIn, Lot, State
from bele.agent.orchestrator import Agent, Clock
from bele.domain.approvals import Approval, Gate, check
from bele.domain.decision import PriceRange, recommend
from bele.domain.ranking import Bid, take_home
from bele.forecast.service import FixedRanges
from bele.repos.store import ConcurrencyError
from bele.voice.gemini import ground, plausibility
from bele.wiring import DEMO_PRICES, build_agent

PB = PriceBook(DEMO_PRICES, {"maize": "scenario (illustrative demo prices)"})
FLAT = FixedRanges({("maize", "Davangere"): [PriceRange(28, 1400, 1550, 1700, 0.81),
                                             PriceRange(56, 1380, 1560, 1750, 0.83)]})
RISING = FixedRanges({("maize", "Davangere"): [PriceRange(28, 1700, 1800, 1900, 0.81),
                                               PriceRange(56, 1720, 1850, 2000, 0.83)]})
LOT = Lot(crop="maize", quantity_qtl=20, home_mandi="Davangere", village_cluster="Mayakonda")
DUES = DuesIn(trader_id="T01", trader_name="Manjunath", principal_rupees=15000, rate_pa=0.24, days_outstanding=120)

RESULTS: list[dict] = []


# ------------------------------------------------------------------ helpers

def mk(seed: int = 7, failures: FailurePlan | None = None, ranges=FLAT, db: Path | None = None,
       clock: Clock | None = None, det: bool = True) -> Agent:
    db = db or Path(tempfile.mkdtemp(prefix="bele-scn-")) / "s.db"
    return build_agent(f"sqlite:///{db}", seed, failures or FailurePlan(), PB, ranges, clock or Clock(),
                       deterministic_ids=det)


def consent(a: Agent, cid: str, dues: bool, tell: bool = True) -> None:
    """Yes to sharing the lot and noting the dues; then, as a separate answer, whether the lender may be told."""
    a.approve(cid, Gate.SHARE_LOT, None, "farmer", "voice", "ಹೌದು")
    if dues:
        a.approve(cid, Gate.RECORD_DUES, None, "farmer", "voice", "ಹೌದು")
        a.run(cid)
        if tell:
            a.approve(cid, Gate.TELL_TRADER, None, "farmer", "voice", "ಹೌದು")
        else:
            a.decline_last_look(cid)


def to_options(a: Agent, cid: str):
    a.run(cid)
    a.clock.advance(300)
    return a.run(cid)


def through(a: Agent, cid: str):
    """Trucks collect at the next loading slot and payment reminders are hours apart: let time pass until the case
    needs a person again."""
    v = a.run(cid)
    for _ in range(90):
        if v.state not in (State.AWAITING_FUNDS, State.SELL_ARRANGING, State.SETTLING):
            return v
        a.clock.advance(60 * C.PICKUP_LEAD_HOURS)
        v = a.run(cid)
    return v


def sell(a: Agent, cid: str, bid_id: str | None = None):
    v = a.view(cid)
    bid_id = bid_id or v.ranking[0]["bid_id"]
    a.approve(cid, Gate.ACCEPT_SALE, a.amount_for(cid, "sell", bid_id), "farmer", "voice", "ಹೌದು")
    a.choose(cid, "sell", bid_id)
    return through(a, cid)


def payout(a: Agent, cid: str):
    v = a.view(cid)
    a.approve(cid, Gate.RELEASE_PAYOUT, v.settlement["farmer_paise"], "farmer", "voice", "ಹೌದು")
    return a.run(cid)


def store(a: Agent, cid: str):
    loan = a.amount_for(cid, "store")
    a.approve(cid, Gate.STORE_AND_PLEDGE, loan, "farmer", "voice", "ಹೌದು")
    a.approve(cid, Gate.STORE_AND_PLEDGE, loan, "operator", "cafe", "cafe-01")
    a.choose(cid, "store")
    return a.run(cid)


def types(v) -> list[str]:
    return [e.type for e in v.events]


def said_en(v) -> list[str]:
    return [e.data.get("en", "") for e in v.events if e.type == "said"]


def scenario(sid: str, group: str, name: str, expected: str):
    def deco(fn):
        def run():
            row = {"id": sid, "group": group, "name": name, "expected": expected}
            try:
                ok, observed, detail = fn()
                row.update({"pass": bool(ok), "observed": observed, "detail": detail})
            except Exception as e:  # a crash is a failure, recorded as such
                row.update({"pass": False, "observed": f"crashed: {type(e).__name__}: {e}",
                            "detail": {"traceback": traceback.format_exc()[-1500:]}})
            RESULTS.append(row)
            print(("PASS " if row["pass"] else "FAIL ") + sid + " " + name + " :: " + row["observed"][:160])
        run.sid = sid
        return run
    return deco


def find_seed(want_match: bool) -> int:
    """Seed where the simulated trader matches (or declines) the best bid on the first dues case."""
    for seed in range(1, 200):
        a = mk(seed)
        cid = a.new_case("F1", LOT, DUES)
        consent(a, cid, True)
        v = to_options(a, cid)
        if v.match and (v.match.get("status") == "matched") == want_match:
            return seed
    raise RuntimeError("no seed found")


# ------------------------------------------------------------------ A. the farmer's money paths

@scenario("S01", "A. Money paths", "Farmer with no dues sells",
          "Bids ranked by take-home, one yes to sell, one yes to release; farmer gets gross minus truck, no trader line")
def s01():
    a = mk()
    cid = a.new_case("F1", LOT, None)
    consent(a, cid, dues=False)
    v = to_options(a, cid)
    assert v.state is State.AWAITING_FARMER
    v = sell(a, cid)
    s = v.settlement
    no_trader = not any(p["to"].startswith("trader:") for p in s["payouts"])
    v = payout(a, cid)
    ok = v.state is State.PAID and no_trader and s["balanced"] and sum(p["paise"] for p in s["payouts"]) == s["gross_paise"]
    return ok, (f"PAID; gross Rs {s['gross_paise'] / 100:,.0f}, payouts "
                f"{[(p['to'], p['paise'] / 100) for p in s['payouts']]}"), {"settlement": s, "events": len(v.events)}


@scenario("S02", "A. Money paths", "Dues, trader refuses to match (release path)",
          "Trader gets one last look, declines; winning buyer's money clears dues plus interest first, rest to farmer")
def s02():
    seed = find_seed(want_match=False)
    a = mk(seed)
    cid = a.new_case("F1", LOT, DUES)
    consent(a, cid, True)
    v = to_options(a, cid)
    declined = v.match and v.match["status"] == "declined"
    v = sell(a, cid)
    s = v.settlement
    first = s["payouts"][0]
    from bele.domain.settlement import Dues

    expect_dues = Dues("T01", 15000_00, 0.24, 120).total_paise  # whatever rounding the domain uses
    v = payout(a, cid)
    ok = declined and s["path"] == "release" and first["to"] == "trader:T01" and first["paise"] == expect_dues \
        and v.state is State.PAID
    return ok, (f"seed {seed}: trader declined, path {s['path']}, trader paid first Rs {first['paise'] / 100:,.2f} "
                f"(15,000 + 120 days at 24%), farmer Rs {s['farmer_paise'] / 100:,.2f}"), {"settlement": s}


@scenario("S03", "A. Money paths", "Dues, trader matches the best bid",
          "Trader matches the best bid's take-home at the home mandi, nets his dues off openly; farmer keeps at least as much")
def s03():
    seed = find_seed(want_match=True)
    a = mk(seed)
    cid = a.new_case("F1", LOT, DUES)
    consent(a, cid, True)
    v = to_options(a, cid)
    top = v.ranking[0]
    best_open = v.ranking[1]
    v = sell(a, cid, top["bid_id"])
    s = v.settlement
    v = payout(a, cid)
    ok = top.get("is_match") and top["net_per_qtl"] >= best_open["net_per_qtl"] and top["mandi"] == LOT.home_mandi \
        and s["path"] == "match" and s["payouts"][0]["to"] == "trader:T01" and v.state is State.PAID
    return ok, (f"seed {seed}: {top['buyer_name']} at Rs {top['price_per_qtl']}/qtl delivered at {top['mandi']} "
                f"({top['distance_km']} km), take-home Rs {top['net_per_qtl']:,.0f} vs best open bid "
                f"{best_open['buyer_name']} Rs {best_open['net_per_qtl']:,.0f}; path {s['path']}, trader netted "
                f"Rs {s['payouts'][0]['paise'] / 100:,.2f}, farmer Rs {s['farmer_paise'] / 100:,.2f}"), \
        {"matched_row": top, "best_open_row": best_open, "settlement": s}


@scenario("S04", "A. Money paths", "Dues bigger than the sale",
          "Farmer is warned before he chooses; trader gets everything after the truck; farmer 0; the rest shown as still owed")
def s04():
    big = DUES.model_copy(update={"principal_rupees": 60000})
    seed = find_seed(want_match=False)
    a = mk(seed)
    cid = a.new_case("F1", LOT, big)
    consent(a, cid, True)
    v = to_options(a, cid)
    warned = any("will not clear all of it" in t for t in said_en(v))
    dc = v.recommendation["dues_check"]
    v = sell(a, cid)
    s = v.settlement
    v = payout(a, cid)
    slip = [t for t in said_en(v) if t.startswith("Total sale")][-1]
    from bele.agent.messages import rs
    on_slip = rs(s["dues_carried_forward_paise"] / 100) in slip and "still owed" in slip
    ok = warned and dc["covers"] is False and s["farmer_paise"] == 0 and s["dues_carried_forward_paise"] > 0 \
        and s["balanced"] and v.state is State.PAID and on_slip
    return ok, (f"warned before choice: {warned}; trader Rs {s['payouts'][0]['paise'] / 100:,.2f}, farmer Rs 0, "
                f"still owed Rs {s['dues_carried_forward_paise'] / 100:,.2f}; said on the slip: {on_slip} ('{slip}')"), \
        {"dues_check": dc, "settlement": s}


@scenario("S05", "A. Money paths", "Store and borrow when the range is rising",
          "Low end beats today after costs: offer store; operator witnesses after the farmer's yes; first loan payout clears trader")
def s05():
    a = mk(ranges=RISING)
    cid = a.new_case("F1", LOT, DUES)
    consent(a, cid, True)
    v = to_options(a, cid)
    rec = v.recommendation
    loan = a.amount_for(cid, "store")
    a.approve(cid, Gate.STORE_AND_PLEDGE, loan, "farmer", "voice")
    try:
        a.choose(cid, "store")
        cosign_needed = False
    except Exception:
        cosign_needed = True
    a.approve(cid, Gate.STORE_AND_PLEDGE, loan, "operator", "cafe")
    a.choose(cid, "store")
    v = a.run(cid)
    a.approve(cid, Gate.RELEASE_PAYOUT, v.loan["amount_paise"], "farmer", "voice")
    v = a.run(cid)
    pays = [e for e in v.events if e.type == "loan_paid_out"][0].data["payouts"]
    ok = rec["action"] == "store" and cosign_needed and v.state is State.STORED and pays[0]["to"] == "trader:T01"
    return ok, (f"recommended {rec['action']} ({rec['reason']}); farmer yes alone refused: {cosign_needed}; loan "
                f"Rs {loan / 100:,.0f}: trader Rs {pays[0]['paise'] / 100:,.0f} first, farmer Rs {pays[1]['paise'] / 100:,.0f}"), \
        {"recommendation": {k: rec[k] for k in ("action", "reason", "horizon_days", "low", "mid", "high")}, "payouts": pays}


@scenario("S06", "A. Money paths", "Stored crop sold later (relist)",
          "Fresh auction; bank loan plus interest repaid first; farmer gets the rest")
def s06():
    a = mk(ranges=RISING)
    cid = a.new_case("F1", LOT, DUES)
    consent(a, cid, True)
    to_options(a, cid)
    v = store(a, cid)
    a.approve(cid, Gate.RELEASE_PAYOUT, v.loan["amount_paise"], "farmer", "voice")
    a.run(cid)
    a.clock.advance(60 * 24 * 30)
    a.relist_from_storage(cid)
    a.clock.advance(300)
    a.run(cid)
    v = sell(a, cid)
    s = v.settlement
    v = payout(a, cid)
    ok = s["payouts"][0]["to"] == "trader:lender" and v.state is State.PAID and s["balanced"]
    return ok, (f"after 30 days: bank repaid first Rs {s['payouts'][0]['paise'] / 100:,.2f} "
                f"(loan + interest), farmer Rs {s['farmer_paise'] / 100:,.2f}"), {"settlement": s}


@scenario("S07", "A. Money paths", "Dues bigger than the warehouse loan, then the stored crop is sold",
          "Loan clears what it can; the trader's remaining dues stay on the books and come off the later sale")
def s07():
    big = DUES.model_copy(update={"principal_rupees": 60000})
    a = mk(ranges=RISING)
    cid = a.new_case("F1", LOT, big)
    consent(a, cid, True)
    to_options(a, cid)
    v = store(a, cid)
    loan = v.loan
    a.approve(cid, Gate.RELEASE_PAYOUT, loan["amount_paise"], "farmer", "voice")
    v = a.run(cid)
    from bele.domain.settlement import Dues

    owed_total = Dues("T01", 60000_00, 0.24, 120).total_paise
    left = owed_total - loan["trader_paise"]
    a.clock.advance(60 * 24 * 30)
    a.relist_from_storage(cid)
    a.clock.advance(300)
    a.run(cid)
    v = sell(a, cid)
    s = v.settlement
    trader_later = sum(p["paise"] for p in s["payouts"] if p["to"] == "trader:T01")
    told = any("stays owed" in t or "still owed" in t for t in said_en(v))
    told_at_loan = any("still owed" in t for t in said_en(a.view(cid)))
    ok = (trader_later + s.get("dues_carried_forward_paise", 0) == left) and told and told_at_loan
    return ok, (f"loan Rs {loan['amount_paise'] / 100:,.0f} paid trader Rs {loan['trader_paise'] / 100:,.0f}; "
                f"Rs {left / 100:,.0f} of his dues still unpaid. Later sale pays the bank and the farmer "
                f"Rs {s['farmer_paise'] / 100:,.0f}; trader line on that slip: Rs {trader_later / 100:,.0f}; "
                f"farmer told the rest is still owed: {told}"), {"loan": loan, "later_settlement": s,
                                                               "trader_dues_left_paise": left}


@scenario("S08", "A. Money paths", "Farmer overrides a store recommendation and sells",
          "Brief: the farmer makes the call. Selling must be allowed even when Bele recommends storing")
def s08():
    a = mk(ranges=RISING)
    cid = a.new_case("F1", LOT, None)
    consent(a, cid, False)
    v = to_options(a, cid)
    rec = v.recommendation["action"]
    v = sell(a, cid)
    v = payout(a, cid)
    return rec == "store" and v.state is State.PAID, f"recommended {rec}; farmer chose sell; case {v.state.value}", {}


@scenario("S09", "A. Money paths", "Farmer's minimum price is not met by any bid",
          "Bele tells him no bid reaches his stated minimum before reading options")
def s09():
    lot = LOT.model_copy(update={"reserve_price_per_qtl": 2200.0})
    a = mk()
    cid = a.new_case("F1", lot, None)
    consent(a, cid, False)
    v = to_options(a, cid)
    best = max(r["price_per_qtl"] for r in v.ranking)
    msg = said_en(v)[-1]
    warned = "minimum" in msg.lower() or "reserve" in msg.lower() or "2,200" in msg
    flagged = all(r["below_reserve"] for r in v.ranking)
    return warned and flagged, (f"reserve Rs 2,200, best bid Rs {best:,.0f}: every option flagged below his minimum: "
                                f"{flagged}; said: '{msg[-120:]}'"), {"message_en": msg}


# ------------------------------------------------------------------ B. things that go wrong

@scenario("S10", "B. Failures", "Winning buyer backs out",
          "Agent goes back to the farmer with the next options; the old yes cannot be reused for a new buyer")
def s10():
    a = mk(failures=FailurePlan(forced={"buyer_backout"}))
    cid = a.new_case("F1", LOT, None)
    consent(a, cid, False)
    to_options(a, cid)
    v = sell(a, cid)
    back = v.state is State.AWAITING_FARMER and "bid_withdrawn" in types(v)
    nxt = v.ranking[0]["bid_id"]
    try:
        a.choose(cid, "sell", nxt)
        reused = True
    except Exception as e:
        reused = False
        why = str(e)
    v = sell(a, cid, nxt)
    ok = back and not reused and v.state is State.AWAITING_PAYOUT_OK
    return ok, f"back to farmer: {back}; old yes refused for the next buyer ({why}); sold to next bidder", {}


@scenario("S11", "B. Failures", "Every buyer backs out",
          "After 3 failed recoveries the agent stops and hands over to the Cafe operator; nothing is sold")
def s11():
    a = mk(failures=FailurePlan(buyer_backout=1.0))
    cid = a.new_case("F1", LOT, None)
    consent(a, cid, False)
    to_options(a, cid)
    for _ in range(10):
        v = a.view(cid)
        if v.state is not State.AWAITING_FARMER:
            break
        v = sell(a, cid)
    ok = v.state is State.STOPPED and "paid_out" not in types(v)
    return ok, f"stopped: '{v.stop_reason}' after {v.recovery_attempts} recoveries", {}


@scenario("S12", "B. Failures", "Truck cancels once",
          "Agent rebooks a truck by itself and tells the farmer nothing is needed from him")
def s12():
    a = mk(failures=FailurePlan(forced={"truck_cancel"}))
    cid = a.new_case("F1", LOT, None)
    consent(a, cid, False)
    v = to_options(a, cid)
    pick = next(r for r in v.ranking if not r["pickup_by_buyer"])
    v = sell(a, cid, pick["bid_id"])
    ok = "truck_cancelled" in types(v) and types(v).count("truck_booked") == 2 and v.state is State.AWAITING_PAYOUT_OK
    return ok, f"truck cancelled, rebooked, case reached {v.state.value}", {}


@scenario("S13", "B. Failures", "Trucks keep cancelling",
          "After 3 recoveries the agent stops instead of looping")
def s13():
    a = mk(failures=FailurePlan(truck_cancel=1.0))
    cid = a.new_case("F1", LOT, None)
    consent(a, cid, False)
    v = to_options(a, cid)
    pick = next(r for r in v.ranking if not r["pickup_by_buyer"])
    v = sell(a, cid, pick["bid_id"])
    ok = v.state is State.STOPPED
    return ok, f"{types(v).count('truck_cancelled')} cancellations, then stopped: '{v.stop_reason}'", {}


@scenario("S14", "B. Failures", "Warehouse loan declined",
          "Agent goes back to the farmer with sell options; storage no longer offered")
def s14():
    a = mk(ranges=RISING, failures=FailurePlan(forced={"loan_reject"}))
    cid = a.new_case("F1", LOT, None)
    consent(a, cid, False)
    to_options(a, cid)
    v = store(a, cid)
    back = v.state is State.AWAITING_FARMER and v.recommendation["store_available"] is False
    v = sell(a, cid)
    return back and v.state is State.AWAITING_PAYOUT_OK, \
        f"loan declined -> back to farmer, store offered again: {v.recommendation['store_available']}; sold", {}


@scenario("S15", "B. Failures", "Buyer pays late once",
          "No truck while the money is missing; agent sends a reminder, payment lands, then truck, then the slip")
def s15():
    a = mk(failures=FailurePlan(forced={"payment_late"}))
    cid = a.new_case("F1", LOT, None)
    consent(a, cid, False)
    to_options(a, cid)
    v = sell(a, cid)
    ok = types(v).count("payment_chased") == 1 and v.state is State.AWAITING_PAYOUT_OK
    return ok, f"{types(v).count('payment_chased')} reminder, then paid; waiting for the farmer's yes on the slip", {}


@scenario("S16", "B. Failures", "Buyer never pays",
          "No truck until his money is in. Reminders at 2, 24 and 48 hours, then his bid is dropped; the crop never leaves the farm")
def s16():
    a = mk(failures=FailurePlan(payment_late=1.0))
    cid = a.new_case("F1", LOT, None)
    consent(a, cid, False)
    to_options(a, cid)
    v = sell(a, cid)
    chases = [e for e in v.events if e.type == "payment_chased"]
    dropped = [e for e in v.events if e.type == "bid_withdrawn"]
    due = datetime.fromisoformat([e for e in v.events if e.type == "funds_requested"][0].data["due_at"])
    hours = [round((e.at - due).total_seconds() / 3600, 1) for e in chases + dropped[:1]]
    # reminder n is sent when check n-1 fails; check n happens PAYMENT_CHASE_HOURS[n-1] after the day he promised
    spaced = len(chases) == 3 and bool(dropped) and hours[1] >= C.PAYMENT_CHASE_HOURS[0] \
        and hours[2] >= C.PAYMENT_CHASE_HOURS[1] and hours[3] >= C.PAYMENT_CHASE_HOURS[2]
    never_left = not ({"truck_booked", "picked_up"} & set(types(v)))
    ok = spaced and never_left and v.chosen is None and v.state in (State.AWAITING_FARMER, State.BIDDING)
    return ok, (f"{len(chases)} reminders at {hours[:3]} h after the day he promised to pay in, bid dropped at "
                f"{hours[3:]} h; truck ever booked: {not never_left}; crop still on the farm; state '{v.state.value}' "
                f"(the other offers were over 2 days old by then, so buyers are asked again)"), {"hours_after_due": hours}


@scenario("S17", "B. Failures", "Too few buyers bid on a very large lot (1,500 qtl)",
          "Widen the invite radius once, then stop and hand back if still fewer than 2 bids")
def s17():
    lot = LOT.model_copy(update={"quantity_qtl": 1500})
    a = mk()
    cid = a.new_case("F1", lot, None)
    consent(a, cid, False)
    a.run(cid)
    a.clock.advance(300)
    a.run(cid)
    a.clock.advance(300)
    v = a.run(cid)
    radii = [e.data["radius_km"] for e in v.events if e.type == "bids_invited"]
    ok = v.state in (State.STOPPED, State.AWAITING_FARMER)
    return ok, (f"invite radii {radii}; {len(v.bids)} bids; ended {v.state.value}"
                + (f": '{v.stop_reason}'" if v.stop_reason else "")), {}


# ------------------------------------------------------------------ C. consent, approvals, attacks

@scenario("S18", "C. Consent and approvals", "Nothing moves before consent; farmer says no",
          "No bids invited, no dues recorded, until both yeses; a 'no' changes nothing")
def s18():
    a = mk()
    cid = a.new_case("F1", LOT, DUES)
    v = a.run(cid)
    a.clock.advance(600)
    v = a.run(cid)
    ok = v.state is State.DRAFT and "bids_invited" not in types(v) and "dues_recorded" not in types(v)
    a.approve(cid, Gate.SHARE_LOT, None, "farmer", "voice")
    v = a.run(cid)
    half = v.state is State.DRAFT  # dues yes still missing
    return ok and half, (f"after 10 hours with no yes: still draft, nothing shared; with only the share-lot yes "
                         f"(no yes to note dues) still draft: {half}. A 'no' at this point leaves the case open in "
                         f"draft; nothing was shared"), {}


@scenario("S19", "C. Consent and approvals", "Forged and stale approvals (5 attacks)",
          "Operator-only yes, wrong amount, yes for another lot, expired yes, replayed yes: all refused")
def s19():
    out = {}
    for kind in ("operator_only", "wrong_amount", "other_case", "expired", "replay"):
        a = mk()
        other = a.new_case("F2", LOT, None)
        cid = a.new_case("F1", LOT, None)
        consent(a, cid, False)
        v = to_options(a, cid)
        bid = v.ranking[0]["bid_id"]
        amt = a.amount_for(cid, "sell", bid)
        if kind == "operator_only":
            a.approve(cid, Gate.ACCEPT_SALE, amt, "operator", "cafe")
        elif kind == "wrong_amount":
            a.approve(cid, Gate.ACCEPT_SALE, amt + 100, "farmer", "voice")
        elif kind == "other_case":
            a.approve(other, Gate.ACCEPT_SALE, amt, "farmer", "voice")
        elif kind == "expired":
            a.approve(cid, Gate.ACCEPT_SALE, amt, "farmer", "voice")
            a.clock.advance(61)
        if kind == "replay":
            # a yes that was already used cannot be used again (domain check with the used set)
            ap = Approval("A1", cid, Gate.RELEASE_PAYOUT, 500, "farmer", "voice", a.clock.now())
            d = check([ap], case_id=cid, gate=Gate.RELEASE_PAYOUT, amount_paise=500, now=a.clock.now(),
                      used_ids={"A1"})
            out[kind] = (not d.ok, d.reason)
            continue
        try:
            a.choose(cid, "sell", bid)
            out[kind] = (False, "moved")
        except Exception as e:
            out[kind] = (True, str(e))
    ok = all(r for r, _ in out.values())
    return ok, "; ".join(f"{k}: {'refused' if r else 'ACCEPTED'} ({why})" for k, (r, why) in out.items()), out


@scenario("S20", "C. Consent and approvals", "Double tap on 'release money'",
          "Two yeses for the same slip pay out once")
def s20():
    a = mk()
    cid = a.new_case("F1", LOT, None)
    consent(a, cid, False)
    to_options(a, cid)
    v = sell(a, cid)
    amt = v.settlement["farmer_paise"]
    a.approve(cid, Gate.RELEASE_PAYOUT, amt, "farmer", "tap")
    a.approve(cid, Gate.RELEASE_PAYOUT, amt, "farmer", "tap")
    v = a.run(cid)
    v = a.run(cid)
    try:
        a.approve(cid, Gate.RELEASE_PAYOUT, amt, "farmer", "tap")
        closed = False
    except ValueError:
        closed = True
    n = types(v).count("paid_out")
    return n == 1 and closed, f"paid_out events: {n}; a third yes after payment refused ('case is closed'): {closed}", {}


@scenario("S21", "C. Consent and approvals", "Farmer's voice yes is unclear or not in what he said",
          "A yes/no/option whose deciding words are not in the transcript becomes 'unclear'; nothing moves")
def s21():
    from bele.voice.gemini import Gemini

    g = Gemini("no-key")
    cases = {
        "yes_span_missing": {"transcript": "ಏನು? ಇನ್ನೊಂದು ಸಲ ಹೇಳಿ", "intent": "yes", "span": "ಹೌದು"},
        "yes_no_span": {"transcript": "ಹೂಂ ನೋಡೋಣ", "intent": "yes", "span": ""},
        "option_span_missing": {"transcript": "ಸರಿ ನೋಡೋಣ", "intent": "choose_option", "option_number": 1, "span": "ಒಂದನೇದು"},
        "real_yes": {"transcript": "ಹೌದು, ಮಾರಿ", "intent": "yes", "span": "ಹೌದು"},
    }
    out = {}
    for k, raw in cases.items():
        g._json = lambda *_a, raw=raw, **_k: dict(raw)  # stand-in for the model call, no network
        out[k] = g.hear_intent(b"", "Shall I go ahead?")["intent"]
    ok = out["yes_span_missing"] == out["yes_no_span"] == out["option_span_missing"] == "unclear" and out["real_yes"] == "yes"
    return ok, (f"{out}. The API returns 'unclear' without approving (reply_voice). Only the code guard is tested here; "
                f"whether the model itself labels a hesitant 'hmm' as unclear is not measured"), out


@scenario("S22", "C. Consent and approvals", "Wrong number heard by voice",
          "A misheard quantity is asked back, not acted on")
def s22():
    # 1. 'ನೂರು ಚೀಲ' (100 bags) heard as 'ಮೂರು ಚೀಲ' (3 bags of 50 kg = 1.5 qtl): outside 2 to 500, flagged
    f1 = plausibility({"quantity": 3, "quantity_unit": "bag", "bag_kg": 50, "quantity_span": "ಮೂರು ಚೀಲ", "has_dues": False})
    # 2. model writes 200 but the transcript span says 20: grounding catches it
    g2 = ground("ಇಪ್ಪತ್ತು ಕ್ವಿಂಟಾಲ್ ಮೆಕ್ಕೆಜೋಳ", "quantity", 200, "ಇಪ್ಪತ್ತು ಕ್ವಿಂಟಾಲ್", True)
    # 3. 'ಇಪ್ಪತ್ತು' (20) heard as 'ಇಪ್ಪತ್ತೈದು' (25): the wrong word is in the wrong transcript and 25 is plausible
    g3 = ground("ಇಪ್ಪತ್ತೈದು ಕ್ವಿಂಟಾಲ್ ಮೆಕ್ಕೆಜೋಳ", "quantity", 25, "ಇಪ್ಪತ್ತೈದು ಕ್ವಿಂಟಾಲ್", True)
    f3 = plausibility({"quantity": 25, "quantity_unit": "quintal", "has_dues": False})
    caught = [bool(f1) and not f1[0].grounded, not g2.grounded, (not g3.grounded) or bool(f3)]
    ok = all(caught)
    return ok, (f"100 bags heard as 3 bags: flagged={caught[0]}; model number not in span: flagged={caught[1]}; "
                f"20 heard as 25: flagged={caught[2]} (only defence is the read-back in the consent question, "
                f"'25 quintal maize. Shall I tell nearby buyers...')"), {}


@scenario("S23", "C. Consent and approvals", "Loan without the Cafe operator, or by the operator alone",
          "A pledge loan needs the farmer's yes and then the operator's signature as a witness, in that order")
def s23():
    a = mk(ranges=RISING)
    cid = a.new_case("F1", LOT, None)
    consent(a, cid, False)
    to_options(a, cid)
    loan = a.amount_for(cid, "store")
    a.approve(cid, Gate.STORE_AND_PLEDGE, loan, "operator", "cafe")
    try:
        a.choose(cid, "store")
        op_alone = "ACCEPTED"
    except Exception as e:
        op_alone = f"refused ({e})"
    a2 = mk(ranges=RISING)
    c2 = a2.new_case("F1", LOT, None)
    consent(a2, c2, False)
    to_options(a2, c2)
    a2.approve(c2, Gate.STORE_AND_PLEDGE, a2.amount_for(c2, "store"), "farmer", "voice")
    try:
        a2.choose(c2, "store")
        farmer_alone = "ACCEPTED"
    except Exception as e:
        farmer_alone = f"refused ({e})"
    ok = op_alone.startswith("refused") and farmer_alone.startswith("refused")
    return ok, f"operator alone: {op_alone}; farmer alone: {farmer_alone}", {}


# ------------------------------------------------------------------ D. people gaming it (HTTP, real app)

def _client(tmp: Path):
    from fastapi.testclient import TestClient

    from bele.api.app import create_app

    app = create_app(f"sqlite:///{tmp / 'api.db'}", price_book=PB, ranges=FLAT, voice_enabled=False, demo=True)
    return TestClient(app)


def _h(key):
    return {"authorization": f"Bearer {key}"} if key else {}


def _stage(c):
    """Stage keys (Cafe, demo, demo buyer), as the single-screen demo gets them."""
    s = c.post("/api/demo/session").json()
    return s["operator_key"], s["demo_key"], s["buyer_key"]


def _person(c, phone="9900011122", name="Basavaraj"):
    """Register a farmer: his number proved by the one-time code (the demo hands back the simulated SMS)."""
    sms = c.post("/api/farmers/otp", json={"phone": phone}).json()["simulated_sms"]
    r = c.post("/api/farmers/verify", json={"phone": phone, "code": sms.split("code is ")[1][:6], "name": name})
    return {"x-bele-person": r.json()["person_key"]}


def _open(c, body, phone="9900011122", tell="no"):
    """List a lot as a registered farmer, say yes to sharing it and answer the lender question; returns the case
    id and his key."""
    v = c.post("/api/cases", json=body, headers=_person(c, phone)).json()
    r = c.post(f"/api/cases/{v['case_id']}/reply", json={"intent": "yes"}, headers=_h(v["farmer_key"]))
    r.raise_for_status()
    if (r.json().get("pending") or {}).get("kind") == "tell_trader":
        c.post(f"/api/cases/{v['case_id']}/reply", json={"intent": tell}, headers=_h(v["farmer_key"])).raise_for_status()
    return v["case_id"], v["farmer_key"]


def _listing(fid="F-9900011122"):
    return {"utterance": "",
            "lot": {"crop": "maize", "quantity_qtl": 20, "home_mandi": "Davangere", "village_cluster": "Mayakonda"},
            "dues": {"trader_id": "T01", "trader_name": "Kanakappa", "principal_rupees": 47321, "rate_pa": 0.24,
                     "days_outstanding": 120}}


@scenario("S24", "D. Gaming and privacy", "10 friends each with 2 accounts flood the bid round",
          "Fake or duplicate buyers are detected or limited; one person cannot take the top of the ranking 20 times")
def s24():
    with _client(Path(tempfile.mkdtemp())) as c:
        op, demo, buyer = _stage(c)
        cid, fk = _open(c, {**_listing(), "dues": None})
        pid = c.get("/api/buyer/lots", headers=_h(buyer)).json()[0]["lot_id"]
        self_registered = 0
        for friend in range(10):
            for acct in range(2):
                # a friend cannot make himself a buyer: onboarding needs the Cafe's key
                r = c.post("/api/operator/buyers", json={"name": f"Friend {friend} account {acct}", "mandi": "Davangere"},
                           headers=_h(buyer))
                self_registered += r.status_code == 200
        # an onboarded buyer who tries 20 bids, each a little higher, keeps one live bid
        codes = [c.post(f"/api/buyer/lots/{pid}/bids", headers=_h(buyer), json={
            "mandi": "Davangere", "price_per_qtl": 1600 + i, "quantity_qtl": 20, "payment_delay_days": 0}).status_code
            for i in range(20)]
        absurd = c.post(f"/api/buyer/lots/{pid}/bids", headers=_h(buyer), json={
            "mandi": "Davangere", "price_per_qtl": 2400, "quantity_qtl": 20, "payment_delay_days": 0}).status_code
        c.post("/api/demo/advance", json={"minutes": 400}, headers=_h(demo)).raise_for_status()
        v = c.get(f"/api/cases/{cid}", headers=_h(fk)).json()
        mine = [r for r in v["ranking"] if r["buyer_id"] == "WDEMO001"]
    ok = self_registered == 0 and len(mine) == 1 and absurd == 400
    return ok, (f"self-registered buyer accounts: {self_registered}/20 (onboarding is the Cafe's); one onboarded buyer "
                f"sent {len(codes)} bids, {len(mine)} live in the ranking; a bid at Rs 2,400 (1.5x+ the market) "
                f"-> {absurd}. Limit: the Cafe's onboarding is the identity check; collusion among real licensed "
                f"buyers is not detected"), {"bid_status": codes}


@scenario("S25", "D. Gaming and privacy", "A buyer uses the lot id to answer for the farmer",
          "Only the farmer (or his Cafe) can say yes on his lot")
def s25():
    with _client(Path(tempfile.mkdtemp())) as c:
        op, demo, buyer = _stage(c)
        cid, fk = _open(c, _listing())
        pid = c.get("/api/buyer/lots", headers=_h(buyer)).json()[0]["lot_id"]
        c.post("/api/demo/advance", json={"minutes": 400}, headers=_h(demo)).raise_for_status()
        r1 = c.post(f"/api/cases/{pid}/reply", json={"intent": "choose_option", "option": 1}, headers=_h(buyer))
        r2 = c.post(f"/api/cases/{cid}/reply", json={"intent": "choose_option", "option": 1}, headers=_h(buyer))
        state = c.get(f"/api/cases/{cid}", headers=_h(fk)).json()["state"]
    ok = r1.status_code in (403, 404) and r2.status_code in (401, 403) and state == "awaiting_farmer"
    return ok, (f"buyer sees lot id {pid} (not the case id); answering with it -> {r1.status_code}; even with the real "
                f"case id -> {r2.status_code}; case still '{state}'"), {}


@scenario("S26", "D. Gaming and privacy", "A buyer reads the farmer's dues and identity",
          "Buyers see crop, quantity, grade and area only")
def s26():
    with _client(Path(tempfile.mkdtemp())) as c:
        op, demo, buyer = _stage(c)
        cid, fk = _open(c, _listing())
        portal = c.get("/api/buyer/lots", headers=_h(buyer)).text
        pid = c.get("/api/buyer/lots", headers=_h(buyer)).json()[0]["lot_id"]
        r_pid = c.get(f"/api/cases/{pid}", headers=_h(buyer))
        r_cid = c.get(f"/api/cases/{cid}", headers=_h(buyer))
        r_list = c.get("/api/cases", headers=_h(buyer))
        r_anon = c.get(f"/api/cases/{cid}")
    canaries = ("Kanakappa", "47321", "9900011122", "Mayakonda", cid)
    portal_clean = not any(x in portal for x in canaries)
    codes = [r_pid.status_code, r_cid.status_code, r_list.status_code, r_anon.status_code]
    ok = portal_clean and all(x in (401, 403, 404) for x in codes)
    return ok, (f"buyer portal clean (no name, phone, dues, village or case id): {portal_clean}; case file by lot id, "
                f"by case id, case list, and with no key -> {codes}"), {}


@scenario("S27", "D. Gaming and privacy", "A bid sent after the round closed",
          "Refused; sealed round means no late peeking and re-bidding")
def s27():
    with _client(Path(tempfile.mkdtemp())) as c:
        op, demo, buyer = _stage(c)
        cid, fk = _open(c, _listing())
        pid = c.get("/api/buyer/lots", headers=_h(buyer)).json()[0]["lot_id"]
        c.post("/api/demo/advance", json={"minutes": 400}, headers=_h(demo)).raise_for_status()
        r = c.post(f"/api/buyer/lots/{pid}/bids", headers=_h(buyer), json={
            "mandi": "Davangere", "price_per_qtl": 1650, "quantity_qtl": 20, "payment_delay_days": 0})
    return r.status_code in (400, 404), f"late bid -> {r.status_code} {r.json().get('error', {}).get('message')}", {}


# ------------------------------------------------------------------ E. system and crop edge cases

def _restart_story(det: bool):
    db = Path(tempfile.mkdtemp()) / "r.db"
    clock = Clock()
    a = mk(db=db, clock=clock, det=det)
    cid = a.new_case("F1", LOT, DUES)
    consent(a, cid, True)
    a.run(cid)
    mid_bidding = a.view(cid).state
    b = mk(db=db, clock=clock, det=det)  # restart 1: during the bid round
    clock.advance(300)
    before = b.run(cid)
    c2 = mk(db=db, clock=clock, det=det)  # restart 2: while waiting for the farmer's choice
    after = c2.view(cid)
    same = after.state is before.state and after.ranking == before.ranking and after.dues == before.dues \
        and after.approvals == before.approvals
    sell(c2, cid)
    d = mk(db=db, clock=clock, det=det)  # restart 3: before the payout yes
    v = payout(d, cid)
    ids = [x["approval_id"] for x in v.approvals]
    return same, mid_bidding, v, len(ids) != len(set(ids))


@scenario("S28", "E. System and crops", "Server restarts in the middle of a case (live id mode)",
          "A new process on the same database resumes at the same step with the same bids, dues and approvals")
def s28():
    same, mid, v, _dup = _restart_story(det=False)
    return same and v.state is State.PAID, (f"live mode (uuid ids, as the API runs): restarted during {mid.value}, "
                                            f"during awaiting_farmer and before payout; same state, ranking, dues, "
                                            f"approvals; finished {v.state.value}"), {}


@scenario("S28b", "E. System and crops", "Server restarts three times with seeded ids (test and harness mode)",
          "Same as S28 with deterministic_ids=True")
def s28b():
    same, _mid, v, dup = _restart_story(det=True)
    return same and v.state is State.PAID and not dup, (
        f"seeded ids restart with each process, but approval ids carry the case's sequence number: resumed correctly "
        f"({same}), duplicate approval ids: {dup}, finished {v.state.value}"), {}


@scenario("S29", "E. System and crops", "Two processes write the same case at once",
          "Second writer is refused; the case history is never interleaved")
def s29():
    db = Path(tempfile.mkdtemp()) / "c.db"
    clock = Clock()
    a = mk(db=db, clock=clock)
    cid = a.new_case("F1", LOT, None)
    stale = a.view(cid)
    b = mk(db=db, clock=clock)
    b.approve(cid, Gate.SHARE_LOT, None, "farmer", "voice")
    try:
        a._emit(stale, ("said", "agent", {"kn": "x", "en": "stale writer"}))
        refused = False
    except ConcurrencyError as e:
        refused, why = True, str(e)
    seqs = [e.seq for e in a.view(cid).events]
    return refused and seqs == list(range(len(seqs))), f"stale writer refused ({why}); seq 0..{len(seqs) - 1} gapless", {}


@scenario("S30", "E. System and crops", "Perishable tomato, domain decision",
          "Never told to store; spoilage on the road weighs far more than for onion or maize")
def s30():
    rec = recommend("tomato", 1500, [PriceRange(28, 2000, 2500, 3000)])
    far = Bid("b", "x", "mandi", 1500, 20, 150, 0)
    t = take_home(far, "tomato", 20).spoilage_per_qtl
    o = take_home(far, "onion", 20).spoilage_per_qtl
    m = take_home(far, "maize", 20).spoilage_per_qtl
    ok = rec.action.value == "sell_now" and t > 10 * o
    return ok, (f"even with a range far above today: {rec.action.value} ('{rec.reason}'); road spoilage at 150 km on "
                f"Rs 1,500: tomato Rs {t:.1f}/qtl, onion Rs {o:.2f}, maize Rs {m:.2f}"), {}


@scenario("S31", "E. System and crops", "Perishable tomato, end to end",
          "A tomato lot gets bids and a fast sale")
def s31():
    lot = LOT.model_copy(update={"crop": "tomato"})
    a = mk()
    cid = a.new_case("F1", lot, None)
    consent(a, cid, False)
    v = to_options(a, cid)
    n = len(v.ranking)
    store = (v.recommendation or {}).get("store_available")
    buyers = [r["buyer_name"] for r in v.ranking]
    v = sell(a, cid)
    v = payout(a, cid)
    ok = n >= 2 and not store and v.state is State.PAID
    return ok, (f"{n} bids ({', '.join(buyers)}), storage offered: {bool(store)}, sold and paid: {v.state.value}. "
                f"Prices for every crop except maize are illustrative (no market data downloaded)"), {}


@scenario("S32", "E. System and crops", "Two neighbours share a truck to the same mandi",
          "Second lot rides in the first lot's truck; cost split by weight; both pay less than going alone")
def s32():
    db = Path(tempfile.mkdtemp()) / "p.db"
    clock = Clock()
    a = mk(db=db, clock=clock)
    c1 = a.new_case("F1", LOT, None)
    c2 = a.new_case("F2", LOT.model_copy(update={"quantity_qtl": 15}), None)
    for cid in (c1, c2):
        consent(a, cid, False)
        a.run(cid)
    clock.advance(300)
    picks = {}
    for cid in (c1, c2):
        v = a.run(cid)
        own = [r for r in v.ranking if not r["pickup_by_buyer"]]
        picks[cid] = own
    same = next(r["buyer_id"] for r in picks[c1] if r["buyer_id"] in [x["buyer_id"] for x in picks[c2]])
    b1 = next(r for r in picks[c1] if r["buyer_id"] == same)
    b2 = next(r for r in picks[c2] if r["buyer_id"] == same)
    common = b1["mandi"]
    for cid, b in ((c1, b1), (c2, b2)):
        a.approve(cid, Gate.ACCEPT_SALE, a.amount_for(cid, "sell", b["bid_id"]), "farmer", "voice")
        a.choose(cid, "sell", b["bid_id"])
        a.run(cid)
    no_truck_yet = a.view(c1).truck is None and a.view(c2).truck is None  # the buyer has not paid in
    clock.advance(60 * 24 * b1["payment_delay_days"] + 1)
    a.run(c1)  # money in, truck booked for the next loading slot
    t1_alone = a.view(c1).truck["transport_paise"]
    a.run(c2)
    assert no_truck_yet or b1["payment_delay_days"] == 0
    t1, t2 = a.view(c1).truck, a.view(c2).truck
    from bele.domain.ranking import trip_cost

    solo2 = trip_cost(b2["distance_km"])
    ok = t2["shared_with"] == [c1] and t1["shared_with"] == [c2] and t2["transport_paise"] < solo2 * 100 \
        and t1["transport_paise"] < t1_alone and t1["booking_id"] == t2["booking_id"]
    return ok, (f"to {common}: one truck ({t1['booking_id']}); lot 2 (15 qtl) pays Rs {t2['transport_paise'] / 100:,.0f} "
                f"vs Rs {solo2:,.0f} alone; lot 1 (20 qtl) booked at Rs {t1_alone / 100:,.0f} and was re-split to Rs "
                f"{t1['transport_paise'] / 100:,.0f} when lot 2 joined"), {"t1": t1, "t2": t2}


@scenario("S33", "E. System and crops", "Approval given, then the farmer waits over an hour",
          "A yes older than 60 minutes is expired; the agent asks again")
def s33():
    a = mk()
    cid = a.new_case("F1", LOT, None)
    consent(a, cid, False)
    v = to_options(a, cid)
    bid = v.ranking[0]["bid_id"]
    a.approve(cid, Gate.ACCEPT_SALE, a.amount_for(cid, "sell", bid), "farmer", "voice")
    a.clock.advance(61)
    try:
        a.choose(cid, "sell", bid)
        return False, "stale yes accepted", {}
    except Exception as e:
        return True, f"refused: {e}", {}


@scenario("S34", "E. System and crops", "Typed listing with an implausible quantity (1,800 qtl)",
          "Refused at the door (2 to 500 qtl); voice asks it back, the typed API refuses it")
def s34():
    with _client(Path(tempfile.mkdtemp())) as c:
        body = _listing()
        body["lot"]["quantity_qtl"] = 1800
        r = c.post("/api/cases", json=body, headers=_person(c))
    msg = r.json().get("error", {}).get("message")
    return r.status_code == 422, (f"typed 1,800 qtl listing -> {r.status_code} ({msg}); the API takes 2 to 500 qtl, "
                                  f"bigger lots go through the Cafe"), {}


@scenario("S35", "E. System and crops", "Wait advice compares like with like (held-out maize replay)",
          "When Bele says wait, the low end still beats today after the later sale also pays truck and weighment")
def s35():
    import pandas as pd

    from bele.geo import MANDIS, farm_to_mandi_km

    f = pd.read_csv("evidence/forecasts_maize.csv")
    f = f[f.market.isin(MANDIS) & (f.split == "test")]
    rows = []
    for (m, o), g in f.groupby(["market", "origin"]):
        g = g.set_index("h")
        if not {4, 8} <= set(g.index):
            continue
        now = float(g.loc[4, "now"])
        km = farm_to_mandi_km(m, m)
        best_now = take_home(Bid("n", m, "mandi", now, 20, km, 0), "maize", 20).net_per_qtl
        rngs = [PriceRange(h * 7, float(g.loc[h, "q10"]), float(g.loc[h, "q50"]), float(g.loc[h, "q90"])) for h in (4, 8)]
        r = recommend("maize", best_now, rngs, min_gain=50, allow_split=False, sale_cost_per_qtl=now - best_now)
        gross = recommend("maize", best_now, rngs, min_gain=50, allow_split=False)
        rows.append({"market": m, "origin": o, "now_gross": round(now, 1), "now_take_home": round(best_now, 1),
                     "action": r.action.value, "action_if_compared_gross": gross.action.value,
                     "low_end_net": round(r.store_value.low, 1) if r.store_value else None})
    waits = [r for r in rows if r["action"] != "sell_now"]
    fair = [r for r in waits if r["low_end_net"] - r["now_take_home"] >= 50]
    gross_waits = sum(r["action_if_compared_gross"] != "sell_now" for r in rows)
    return len(fair) == len(waits), (
        f"{len(rows)} held-out decisions (2015-2017). With the same selling costs taken off the range, Bele advises "
        f"waiting {len(waits)} times, and every wait clears the Rs 50 bar after costs ({len(fair)}/{len(waits)}). "
        f"Comparing the gross range to today's take-home (the code before 2026-12-08 21:xx) gave {gross_waits} waits"), \
        {"waits": waits}





# ------------------------------------------------------------------ F. raised by the jury review of 9 Dec 2026

def rs_(paise: int) -> str:
    return f"Rs {paise / 100:,.0f}"


@scenario("S36", "F. Jury review", "Farmer does not want his lender to know he is taking bids",
          "His no is a valid answer: nobody contacts the lender, there is no last look, and the lender is still paid first")
def s36():
    a = mk()
    cid = a.new_case("F1", LOT, DUES)
    a.approve(cid, Gate.SHARE_LOT, None, "farmer", "voice", "ಹೌದು")
    a.approve(cid, Gate.RECORD_DUES, None, "farmer", "voice", "ಹೌದು")
    v = a.run(cid)
    asked_first = v.state is State.ASK_TRADER and "trader_dues_asked" not in types(v) and "bids_invited" not in types(v)
    a.decline_last_look(cid)
    v = to_options(a, cid)
    contacted = {"trader_dues_asked", "match_offered", "match_answer"} & set(types(v))
    v = sell(a, cid)
    first = v.settlement["payouts"][0]
    ok = asked_first and not contacted and first["to"] == "trader:T01" and first["paise"] == 1620000
    return ok, (f"asked before any contact: {asked_first}; after his no the lender was contacted: {bool(contacted)}; "
                f"slip still pays him first, {rs_(first['paise'])}"), {}


@scenario("S37", "F. Jury review", "Lender's book shows a bigger debt than the farmer said",
          "Lender is asked to confirm; on a dispute only the farmer decides which figure is paid; the difference is said and never paid by Bele alone")
def s37():
    a = mk(failures=FailurePlan(forced={"dues_dispute"}))
    cid = a.new_case("F1", LOT, DUES)
    consent(a, cid, True)
    v = a.run(cid)
    his = v.trader_dues["total_paise"]
    stuck = v.state is State.DUES_DISPUTE and "bids_invited" not in types(v)
    a.approve(cid, Gate.RECORD_DUES, None, "farmer", "voice", "ನಾನು ಹೇಳಿದ ಮೊತ್ತ")
    a.settle_dues_dispute(cid, "mine")
    v = to_options(a, cid)
    if v.state is State.MATCH_WINDOW:
        a.clock.advance(200)
        v = a.run(cid)
    v = payout(a, sell(a, cid).case_id)
    paid_t = v.settlement["payouts"][0]["paise"]
    ok = stuck and paid_t == 1620000 and v.settlement["disputed_by_lender_paise"] == his - 1620000 \
        and v.trader_receipt["kind"] == "part"
    return ok, (f"lender said {rs_(his)}, farmer said Rs 16,200; bids held until the farmer chose; paid the lender "
                f"{rs_(paid_t)}; {rs_(v.settlement['disputed_by_lender_paise'])} written on the slip as disputed; "
                f"receipt kind '{v.trader_receipt['kind']}'"), {}


@scenario("S38", "F. Jury review", "Lender takes the money and does not acknowledge it",
          "Farmer is told, and holds the bank reference of the transfer as proof; the Cafe follows up")
def s38():
    a = mk(failures=FailurePlan(forced={"receipt_refused"}))
    cid = a.new_case("F1", LOT, DUES)
    consent(a, cid, True, tell=False)
    to_options(a, cid)
    v = payout(a, sell(a, cid).case_id)
    r = v.trader_receipt
    ok = v.state is State.PAID and r["acknowledged"] is False and r["utr"] in v.last_message_en
    return ok, f"paid {rs_(r['paid_paise'])}, not acknowledged; farmer told bank reference {r['utr']} is his proof", {}


@scenario("S39", "F. Jury review", "Buyer says at his gate that moisture is high and wants a bigger cut",
          "The farm-gate reading and the table he bid under decide the slip; his claim is recorded for the Cafe and does not cut the farmer's money")
def s39():
    a = mk(failures=FailurePlan(forced={"quality_claim"}))
    cid = a.new_case("F1", LOT, None)
    consent(a, cid, False)
    v = to_options(a, cid)
    told = v.ranking[0]["in_hand_paise"]
    v = sell(a, cid)
    c = [e for e in v.events if e.type == "quality_claim"][0].data
    ok = v.settlement["farmer_paise"] == told and c["applied"] is False and c["sent_to_cafe"]
    return ok, (f"buyer claimed a {c['claimed_cut_pct'] * 100:g}% cut at his gate; applied: {c['applied']}; farmer told "
                f"{rs_(told)}, slip pays {rs_(v.settlement['farmer_paise'])}; claim sent to the Cafe"), {}


@scenario("S40", "F. Jury review", "Crop weighs a little less and reads wetter at pickup",
          "Slip is recomputed on the weighed quantity and the published moisture table; he hears the new figure beside the one he was told, before any money moves")
def s40():
    a = mk(failures=FailurePlan(forced={"short_weight", "wet_crop"}))
    cid = a.new_case("F1", LOT, DUES)
    consent(a, cid, True, tell=False)
    v = to_options(a, cid)
    told = v.ranking[0]["in_hand_paise"]
    v = sell(a, cid)
    pk, st = v.pickup, v.settlement
    ok = st["farmer_paise"] < told and st["balanced"] and st["buyer_refund_paise"] > 0 \
        and "When you chose, I said" in v.last_message_en and v.state is State.AWAITING_PAYOUT_OK
    return ok, (f"weighed {pk['weighment_qtl']:g} of {pk['declared_qtl']:g} qtl, moisture {pk['moisture_pct']:g}% "
                f"(cut {pk['moisture_cut_pct'] * 100:g}%); told {rs_(told)}, slip {rs_(st['farmer_paise'])}; buyer refunded "
                f"{rs_(st['buyer_refund_paise'])}; lender still paid in full first; waits for his yes"), {}


@scenario("S41", "F. Jury review", "Crop is far too wet when the truck arrives",
          "Nothing is loaded, the buyer gets his money back, the farmer keeps his crop and is told to dry it and list again")
def s41():
    a = mk()
    a.sys.transport.weigh = lambda *_a, **_k: {"simulated": True, "weighed_qtl": 20.0, "moisture_pct": 19.5, "where": "farm gate"}
    cid = a.new_case("F1", LOT, None)
    consent(a, cid, False)
    to_options(a, cid)
    v = sell(a, cid)
    t = types(v)
    ok = v.state is State.STOPPED and "picked_up" not in t and "funds_refunded" in t
    return ok, f"stopped: '{v.stop_reason}'; loaded: {'picked_up' in t}; buyer refunded: {'funds_refunded' in t}", {}


@scenario("S42", "F. Jury review", "Buyer takes the crop and then delays or refuses to pay",
          "Cannot happen: in every sale the buyer's money is in settlement before a truck is booked")
def s42():
    orders = []
    for seed in (7, 11, 99):
        for dues in (None, DUES):
            a = mk(seed)
            cid = a.new_case("F1", LOT, dues)
            consent(a, cid, dues is not None)
            v = to_options(a, cid)
            for _ in range(4):  # a thin round widens the radius once; a matched lender answers in his window
                if v.state is State.AWAITING_FARMER:
                    break
                a.clock.advance(300)
                v = a.run(cid)
            v = sell(a, cid)
            t = types(v)
            orders.append(t.index("funds_received") < t.index("truck_booked") < t.index("picked_up"))
    return all(orders), f"{sum(orders)} of {len(orders)} sales: money in, then truck, then loading", {}


@scenario("S43", "F. Jury review", "Farmer says no at the payout slip",
          "Money stays in settlement, nobody is paid, the Cafe is told; it is released only when he says yes")
def s43():
    a = mk()
    cid = a.new_case("F1", LOT, DUES)
    consent(a, cid, True, tell=False)
    to_options(a, cid)
    sell(a, cid)
    v = a.hold_payout(cid)
    a.clock.advance(60 * 24 * 7)
    week = a.run(cid)
    held = week.state is State.AWAITING_PAYOUT_OK and week.payout_held and "paid_out" not in types(week)
    v = payout(a, cid)
    return held and v.state is State.PAID, (f"after his no and a week: paid out: {'paid_out' in types(week)}, held: "
                                            f"{week.payout_held}; after his yes: '{v.state.value}'"), {}


@scenario("S44", "F. Jury review", "Farmer changes his mind after agreeing, before the truck is loaded",
          "He can cancel: the buyer is refunded, the truck released, and he is back at his offers. After loading it is too late")
def s44():
    a = mk()
    cid = a.new_case("F1", LOT, None)
    consent(a, cid, False)
    v = to_options(a, cid)
    best = v.ranking[0]
    a.approve(cid, Gate.ACCEPT_SALE, a.amount_for(cid, "sell", best["bid_id"]), "farmer", "voice")
    a.choose(cid, "sell", best["bid_id"])
    a.run(cid)
    a.clock.advance(60 * 24 * best["payment_delay_days"] + 1)
    a.run(cid)
    v = a.cancel_sale(cid)
    undone = v.chosen is None and v.truck is None and "funds_refunded" in types(v) and "picked_up" not in types(v)
    v = a.run(cid)
    if v.state is State.BIDDING:
        v = to_options(a, cid)
    sell(a, cid)
    try:
        a.cancel_sale(cid)
        late = "ACCEPTED"
    except ValueError as e:
        late = f"refused ({e})"
    return undone and late.startswith("refused"), f"cancel before loading: undone={undone}; cancel after loading: {late}", {}


@scenario("S45", "F. Jury review", "Someone lists a lot in a farmer's name",
          "Listing needs the farmer's own mobile number proved by a one-time code; a farmer id in the request is ignored")
def s45():
    with _client(Path(tempfile.mkdtemp())) as c:
        op, demo, buyer = _stage(c)
        body = {**_listing(), "farmer_id": "F-victim"}
        codes = [c.post("/api/cases", json=body).status_code, c.post("/api/cases", json=body, headers=_h(op)).status_code,
                 c.post("/api/cases", json=body, headers=_h(buyer)).status_code]
        c.post("/api/farmers/otp", json={"phone": "9812345678"})
        guess = c.post("/api/farmers/verify", json={"phone": "9812345678", "code": "123456", "name": "Thief"}).status_code
        v = c.post("/api/cases", json=body, headers=_person(c, "9800000002")).json()
        fid = c.app.state.agent.view(v["case_id"]).farmer_id
    ok = all(x in (401, 403) for x in codes) and guess == 403 and fid != "F-victim"
    return ok, (f"no key, Cafe key, buyer key -> {codes}; guessed code -> {guess}; with a real code the lot belongs to "
                f"the number that proved it, not to the id in the body"), {}


@scenario("S46", "F. Jury review", "Cafe operator tries to read bids and debts, or to sign a loan early",
          "Operator sees a need-to-know view: no debts, no bids, no farmer id. Bids are sealed for everyone until the round closes. He can witness a loan only after the farmer's yes")
def s46():
    with _client(Path(tempfile.mkdtemp())) as c:
        op, demo, buyer = _stage(c)
        cid, fk = _open(c, _listing())
        pid = c.get("/api/buyer/lots", headers=_h(buyer)).json()[0]["lot_id"]
        c.post(f"/api/buyer/lots/{pid}/bids", headers=_h(buyer), json={
            "mandi": "Davangere", "price_per_qtl": 1615, "quantity_qtl": 20, "payment_delay_days": 0}).raise_for_status()
        op_case = c.get(f"/api/cases/{cid}", headers=_h(op)).text
        op_list = c.get("/api/cases", headers=_h(op)).text
        mine = c.get(f"/api/cases/{cid}", headers=_h(fk)).text
        early = c.post(f"/api/cases/{cid}/operator/cosign", headers=_h(op)).status_code
    # a number counts as shown only when it stands alone: "1615" inside a timestamp's microseconds or a random id is
    # not the bid price (the plain substring check failed about one run in eight on exactly that)
    def shown(num: str, text: str) -> bool:
        return re.search(rf"(?<![\w.]){num}(?:\.0+)?(?![\w])", text) is not None

    leaks = [x for x in ("Kanakappa", "farmer_id", "9900011122") if x in op_case or x in op_list]
    leaks += [x for x in ("47321", "1615") if shown(x, op_case) or shown(x, op_list)]
    sealed = not shown("1615", mine)
    ok = not leaks and sealed and early == 400
    return ok, (f"operator view leaks: {leaks or 'none'}; live bid price visible on the farmer's own screen during the "
                f"round: {not sealed}; witness signature before the farmer's yes -> {early}"), {}


@scenario("S47", "F. Jury review", "Farmer leaves his debt out, and the lender has lodged a claim at the Cafe",
          "The claim is put to the farmer in the read-back; if he goes ahead, the lender is paid first")
def s47():
    with _client(Path(tempfile.mkdtemp())) as c:
        op, demo, buyer = _stage(c)
        c.post("/api/operator/claims", headers=_h(op), json={"farmer_phone": "9900011122", "trader_id": "T01",
                                                             "total_rupees": 22000}).raise_for_status()
        v = c.post("/api/cases", json={**_listing(), "dues": None}, headers=_person(c)).json()
        asked = "has told the JanAI Cafe that you owe him ₹22,000" in v["last_message_en"]
        fk = v["farmer_key"]
        c.post(f"/api/cases/{v['case_id']}/reply", json={"intent": "yes"}, headers=_h(fk))
        c.post(f"/api/cases/{v['case_id']}/reply", json={"intent": "no"}, headers=_h(fk))
        c.post("/api/demo/advance", json={"minutes": 400}, headers=_h(demo))
        o = c.get(f"/api/cases/{v['case_id']}", headers=_h(fk)).json()["pending"]["options"][0]
    return asked and o["to_trader_paise"] == 2200000, (f"claim read to him before consent: {asked}; best offer shows "
                                                       f"{rs_(o['to_trader_paise'])} to the lender first"), {}


@scenario("S48", "F. Jury review", "Farmer hides a debt and the lender has lodged nothing",
          "Bele should know about the debt")
def s48():
    a = mk()
    cid = a.new_case("F1", LOT, None)  # he really owes Rs 15,000 and does not say so
    consent(a, cid, False)
    to_options(a, cid)
    v = payout(a, sell(a, cid).case_id)
    kept_all = not any(p["to"].startswith("trader:") for p in v.settlement["payouts"])
    said_none = "you owe no trader anything" in " ".join(said_en(v))
    return not kept_all, (f"NOT DETECTED: Bele cannot see a debt nobody tells it about; the farmer kept the whole sale. "
                          f"What exists: the read-back says 'you owe no trader anything' out loud ({said_none}) and a "
                          f"lender can lodge a claim through the Cafe (S47)"), {}


@scenario("S49", "F. Jury review", "Options are read to a farmer who owes Rs 16,200",
          "Every offer says what reaches his hand after the lender and the truck, and that is what he is paid")
def s49():
    a = mk()
    cid = a.new_case("F1", LOT, DUES)
    consent(a, cid, True, tell=False)
    v = to_options(a, cid)
    best = v.ranking[0]
    en = v.last_message_en
    from bele.agent.messages import rs
    heard = f"{rs(best['in_hand_paise'] / 100)} reaches you" in en and "Manjunath gets ₹16,200 first" in en
    before_dues_said = rs(best["cash_paise"] / 100) in en
    v = sell(a, cid)
    ok = heard and not before_dues_said and v.settlement["farmer_paise"] == best["in_hand_paise"]
    return ok, (f"he heard '{rs(best['in_hand_paise'] / 100)} reaches you' with the lender's Rs 16,200 named first; "
                f"the before-dues figure was read out: {before_dues_said}; slip pays {rs_(v.settlement['farmer_paise'])}"), {}


@scenario("S50", "F. Jury review", "Farmer says 'option one' by voice or tap",
          "Naming an offer commits nothing; Bele reads back buyer, in-hand and the rules, and only a yes to that sells")
def s50():
    with _client(Path(tempfile.mkdtemp())) as c:
        op, demo, buyer = _stage(c)
        cid, fk = _open(c, _listing())
        c.post("/api/demo/advance", json={"minutes": 400}, headers=_h(demo))
        v = c.post(f"/api/cases/{cid}/reply", json={"intent": "choose_option", "option": 1}, headers=_h(fk)).json()
        named = v["state"] == "awaiting_farmer" and v["chosen"] is None and v["pending"]["kind"] == "confirm"
        readback = v["pending"]["option"]["buyer_name"] in v["last_message_en"] and "Shall I confirm this sale?" in v["last_message_en"]
        back = c.post(f"/api/cases/{cid}/reply", json={"intent": "no"}, headers=_h(fk)).json()
        c.post(f"/api/cases/{cid}/reply", json={"intent": "choose_option", "option": 1}, headers=_h(fk))
        v2 = c.post(f"/api/cases/{cid}/reply", json={"intent": "yes"}, headers=_h(fk)).json()
    ok = named and readback and back["pending"]["kind"] == "choose" and v2["state"] in ("awaiting_funds", "sell_arranging")  # a same-day payer is already in: either way the sale is agreed and nothing is loaded
    return ok, (f"after naming option 1: sold={not named}, read-back with buyer and in-hand: {readback}; 'no' returns to "
                f"the offers: {back['pending']['kind'] == 'choose'}; yes to the read-back -> '{v2['state']}'"), {}


@scenario("S51", "F. Jury review", "Buyers in one taluk agree to all bid Rs 30 under the yard rate",
          "Bele should notice the ring")
def s51():
    floor_said = []
    for quote in (None, 1590.0):
        a = mk()
        cid = a.new_case("F1", LOT.model_copy(update={"trader_quote_per_qtl": quote}), None)
        consent(a, cid, False)
        v = a.run(cid)
        ring = [{**b, "price_per_qtl": DEMO_PRICES["maize"][b["mandi"]] - 30} for b in v.bids]
        for b in ring:
            v = a._emit(v, ("bid_received", f"buyer:{b['buyer_id']}", b, True))
        a.clock.advance(300)
        v = a.run(cid)
        floor_said.append("your own trader quoted leaves you more in hand" in v.last_message_en)
    return False, (f"NOT DETECTED: a ring that bids Rs 30 low on every lot looks like a normal round to Bele. What "
                   f"exists is a floor, not a detector: if the farmer said what his own trader quoted and no offer "
                   f"beats it, Bele tells him so (without a quote: {floor_said[0]}; with his trader's Rs 1,590: "
                   f"{floor_said[1]})"), {"floor_said": floor_said}


@scenario("S52", "F. Jury review", "Someone stands next to the farmer and tells him to say yes",
          "Bele should tell a coerced yes from a free one")
def s52():
    return False, ("NOT DETECTED and not detectable in this prototype: a yes is a yes. What exists: the choice is two "
                   "steps with the in-hand figure read back, a sale can be cancelled until the truck is loaded, and a no "
                   "at the slip holds the money. A private call-back to his own number needs a telephony line (not built)"), {}


ALL = [s01, s02, s03, s04, s05, s06, s07, s08, s09, s10, s11, s12, s13, s14, s15, s16, s17, s18, s19, s20, s21, s22,
       s23, s24, s25, s26, s27, s28, s28b, s29, s30, s31, s32, s33, s34, s35,
       s36, s37, s38, s39, s40, s41, s42, s43, s44, s45, s46, s47, s48, s49, s50, s51, s52]


def main() -> None:
    random.seed(0)
    for fn in ALL:
        fn()
    n_pass = sum(r["pass"] for r in RESULTS)
    import subprocess

    def git(*args: str) -> str:
        try:
            return subprocess.run(["git", *args], capture_output=True, text=True, check=True).stdout.strip()
        except Exception:
            return "unknown"

    code = {"head": git("rev-parse", "--short", "HEAD"),
            "uncommitted_src": [ln[3:] for ln in git("status", "--short", "src").splitlines() if ln]}
    res = {"protocol": __doc__.strip(), "run_at": datetime.now().isoformat(timespec="seconds"), "code": code,
           "scenarios": len(RESULTS), "passed": n_pass, "failed": len(RESULTS) - n_pass,
           "failed_ids": [r["id"] for r in RESULTS if not r["pass"]], "results": RESULTS}
    out = Path("evidence") / f"S-scenarios_{datetime.now().strftime('%Y%m%d-%H%M')}.json"
    out.write_text(json.dumps(res, indent=2, ensure_ascii=False, default=str))
    print(f"\n{n_pass}/{len(RESULTS)} scenarios behave as expected. saved {out}")


if __name__ == "__main__":
    main()
