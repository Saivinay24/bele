"""S-scenarios: every realistic case a farmer, trader, buyer or attacker could bring, run against the real agent.

Each scenario builds a fresh agent on its own SQLite file (deterministic ids, fixed clock, the same simulated
adapters the harness uses, fixed price ranges so no model is loaded), drives one story end to end, and records
what Bele actually did next to what it should do. A scenario that shows a real gap is recorded as FAIL; this
script does not change any product code. HTTP scenarios use FastAPI's TestClient on the real app factory.

Usage: uv run python eval/scenarios.py      (writes evidence/S-scenarios_<YYYYMMDD-HHMM>.json)
"""

from __future__ import annotations

import json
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


def consent(a: Agent, cid: str, dues: bool) -> None:
    a.approve(cid, Gate.SHARE_LOT, None, "farmer", "voice", "ಹೌದು")
    if dues:
        a.approve(cid, Gate.RECORD_DUES, None, "farmer", "voice", "ಹೌದು")


def to_options(a: Agent, cid: str):
    a.run(cid)
    a.clock.advance(300)
    return a.run(cid)


def through(a: Agent, cid: str):
    """Trucks collect at the next loading slot and payment reminders are hours apart: let time pass until the case
    needs a person again."""
    v = a.run(cid)
    for _ in range(30):
        if v.state not in (State.SELL_ARRANGING, State.SETTLING):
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
          "Low end beats today after costs: offer store; operator co-sign needed; first loan payout clears trader")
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
          "Agent sends a reminder, payment lands, slip is read")
def s15():
    a = mk(failures=FailurePlan(forced={"payment_late"}))
    cid = a.new_case("F1", LOT, None)
    consent(a, cid, False)
    to_options(a, cid)
    v = sell(a, cid)
    ok = types(v).count("payment_chased") == 1 and v.state is State.AWAITING_PAYOUT_OK
    return ok, f"{types(v).count('payment_chased')} reminder, then paid; waiting for the farmer's yes on the slip", {}


@scenario("S16", "B. Failures", "Buyer never pays",
          "Reminders at 2, 24 and 48 hours (PAYMENT_CHASE_HOURS), then the Cafe operator escalates")
def s16():
    a = mk(failures=FailurePlan(payment_late=1.0))
    cid = a.new_case("F1", LOT, None)
    consent(a, cid, False)
    to_options(a, cid)
    v = sell(a, cid)
    chases = [e for e in v.events if e.type == "payment_chased"]
    stop = [e for e in v.events if e.type == "stopped"]
    hours = [round((e.at - v.picked_up_at).total_seconds() / 3600, 1) for e in chases + stop]
    # reminder n is sent when check n-1 fails; check n happens PAYMENT_CHASE_HOURS[n-1] after pickup
    spaced = len(chases) == 3 and bool(stop) and hours[1] >= C.PAYMENT_CHASE_HOURS[0] \
        and hours[2] >= C.PAYMENT_CHASE_HOURS[1] and hours[3] >= C.PAYMENT_CHASE_HOURS[2]
    ok = v.state is State.STOPPED and spaced
    return ok, (f"{len(chases)} reminders at {hours[:3]} h after pickup, escalated to the Cafe at {hours[3:]} h: "
                f"'{v.stop_reason}'"), {"hours_after_pickup": hours}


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
                         f"(no yes to note dues) still draft: {half}. Note: there is no cancel event, so a 'no' leaves "
                         f"the case open in draft"), {}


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
          "A pledge loan needs both the farmer's yes and the operator's co-sign")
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


def _open(c, body):
    """List a lot as the farmer and say yes to sharing it; returns the case id and his key."""
    v = c.post("/api/cases", json=body).json()
    c.post(f"/api/cases/{v['case_id']}/reply", json={"intent": "yes"}, headers=_h(v["farmer_key"])).raise_for_status()
    return v["case_id"], v["farmer_key"]


def _listing(fid="F-9900011122"):
    return {"farmer_id": fid, "utterance": "",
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
    common = next(m for m in [r["mandi"] for r in picks[c1]] if m in [r["mandi"] for r in picks[c2]])
    b1 = next(r for r in picks[c1] if r["mandi"] == common)
    b2 = next(r for r in picks[c2] if r["mandi"] == common)
    a.approve(c1, Gate.ACCEPT_SALE, a.amount_for(c1, "sell", b1["bid_id"]), "farmer", "voice")
    a.choose(c1, "sell", b1["bid_id"])
    a.step(c1)  # truck booked for the next loading slot
    t1_alone = a.view(c1).truck["transport_paise"]
    a.approve(c2, Gate.ACCEPT_SALE, a.amount_for(c2, "sell", b2["bid_id"]), "farmer", "voice")
    a.choose(c2, "sell", b2["bid_id"])
    a.step(c2)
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
        r = c.post("/api/cases", json=body)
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


ALL = [s01, s02, s03, s04, s05, s06, s07, s08, s09, s10, s11, s12, s13, s14, s15, s16, s17, s18, s19, s20, s21, s22,
       s23, s24, s25, s26, s27, s28, s28b, s29, s30, s31, s32, s33, s34, s35]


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
