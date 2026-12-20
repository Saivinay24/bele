"""The four Cafe flows: what code gathers (facts), what each step asks, how each answer is checked, and the code rule
that answers when a model does not or is refused.

Facts are need-to-know only, because they leave the server for a model provider: lots as L1, L2 (never a case id,
farmer id, name, phone, debt or bid price), buyers as B1, B2 (never an account or identity field). Code maps the
references back after the checks.

  morning_run    prices -> triage -> plan lines        every open lot at this Cafe, ranked, one action each
  sell_or_hold   storage read -> call script            stored lots, the sell-or-store rule on today's price
  recovery       diagnose -> next step                  one stuck sale: what broke and what the Cafe can do
  ring_note      read the pattern -> review note        one ring flag, written up for the person reviewing it
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from bele.agent.case import TERMINAL, CaseView, State
from bele.levels.flows import params as P
from bele.levels.flows.engine import Step, facts_text, text_problems

READABLE = {
    State.DRAFT: "lot heard, waiting for the farmer's yes", State.ASK_TRADER: "waiting for the farmer: may the lender be told",
    State.DUES_DISPUTE: "lender's figure differs, farmer to decide", State.BIDDING: "sealed bid round open",
    State.MATCH_WINDOW: "lender's last look", State.AWAITING_FARMER: "offers read out, waiting for the farmer's choice",
    State.WEIGHING: "weigh first: buyer and farmer at the field, weighbridge, both type the net weight",
    State.AWAITING_FUNDS: "sale agreed, waiting for the buyer's money", State.SELL_ARRANGING: "money in, truck booked",
    State.SETTLING: "weighed, slip being drawn up", State.AWAITING_PAYOUT_OK: "slip read out, waiting for the farmer's yes",
    State.STORE_ARRANGING: "warehouse and loan in progress", State.AWAITING_LOAN_PAYOUT_OK: "loan slip waiting for his yes",
    State.STORED: "crop in the warehouse", State.PAID: "paid", State.STOPPED: "stopped, handed back to a person"}
WAITING_ON_FARMER = {State.DRAFT, State.ASK_TRADER, State.DUES_DISPUTE, State.AWAITING_FARMER, State.AWAITING_PAYOUT_OK,
                     State.AWAITING_LOAN_PAYOUT_OK}
# what each action does when the operator taps it (web/src/CafeFlows.tsx); all endpoints existed before this level
ACTIONS = {"cosign": "sign as witness of the loan (only after the farmer's own yes)",
           "relist": "put the stored crop in front of buyers again (the sale still needs his yes)",
           "call_farmer": "add the farmer to the Cafe's call list",
           "run_recovery": "run the recovery flow on this sale",
           "open_case": "open the lot on the Cafe desk", "none": "nothing today"}
ENGLISH = "Write plain English for the JanAI Cafe operator, short sentences, no Indian script."


def _hours(now: datetime, then: datetime) -> int:
    if (now.tzinfo is None) != (then.tzinfo is None):
        now, then = now.replace(tzinfo=None), then.replace(tzinfo=None)
    return max(0, int((now - then).total_seconds() // 3600))


def needs_cafe(ctx: Any, v: CaseView) -> str | None:
    """Exactly what the Cafe desk shows as "needs you" (api/app.py needs_cafe, handed to the levels as ctx.needs_cafe)."""
    return ctx.needs_cafe(v)


class Prices:
    """Today's price and its 30-day average per crop and mandi, from the retention level's sources, with dates."""

    def __init__(self, ctx: Any) -> None:
        self.ctx, self.cache = ctx, {}

    def get(self, crop: str, mandi: str) -> dict | None:
        k = (crop, mandi)
        if k not in self.cache:
            from bele.levels.retention.prices import price_today, thirty_day_average

            eng = self.ctx.agent.store.engine
            today = price_today(eng, self.ctx.price_book, crop, mandi)
            avg = thirty_day_average(eng, self.ctx.data, crop, mandi, 30, 8) if today else None
            out = None
            if today:
                change = None
                if avg and avg["average_per_qtl"]:
                    change = round((today["per_qtl"] - avg["average_per_qtl"]) / avg["average_per_qtl"] * 100, 1)
                trend = ("unknown" if change is None else "up" if change >= P.TREND_PCT
                         else "down" if change <= -P.TREND_PCT else "flat")
                out = {"crop": crop, "mandi": mandi, "per_qtl": round(today["per_qtl"]),
                       "as_of": today["as_of"], "avg_30d_per_qtl": round(avg["average_per_qtl"]) if avg else None,
                       "change_pct": change, "trend": trend, "avg_window_days": 30, "source": today["used"]}
            self.cache[k] = out
        return self.cache[k]


def store_signal(ctx: Any, v: CaseView, price: dict | None) -> dict | None:
    """domain/decision.recommend on today's price for a stored lot (the retention level's storage rule)."""
    if not price or ctx.ranges is None:
        return None
    fr = ctx.ranges.ranges(v.lot.crop, v.lot.home_mandi)
    if not fr:
        return None
    from bele.domain.decision import recommend

    rec = recommend(v.lot.crop, price["per_qtl"], fr[0])
    sv = rec.store_value
    return {"rule_says": {"sell_now": "sell_window", "store": "hold", "split": "split"}.get(rec.action.value,
                                                                                          rec.action.value),
            "horizon_days": rec.horizon_days, "store_low_per_qtl": round(sv.low) if sv else None,
            "store_mid_per_qtl": round(sv.mid) if sv else None}


def lot_facts(ctx: Any, views: list[CaseView], now: datetime, only: set[State] | None = None):
    """(facts, ref -> case id, ref -> allowed actions) for the open lots."""
    prices = Prices(ctx)
    lots, refmap, allowed = [], {}, {}
    open_views = [v for v in views if v.lot and (v.state not in TERMINAL or v.state is State.STOPPED)]
    if only is not None:
        open_views = [v for v in open_views if v.state in only]
    for i, v in enumerate(open_views, 1):
        ref = f"L{i}"
        last = v.events[-1].at if v.events else now
        hours = _hours(now, last)
        need = needs_cafe(ctx, v)
        price = prices.get(v.lot.crop, v.lot.home_mandi)
        signal = store_signal(ctx, v, price) if v.state is State.STORED else None
        acts = ["none"]
        if need == "witness the loan":
            acts = ["cosign", "open_case"]
        elif need:
            acts = ["call_farmer", "open_case"]
        elif v.state is State.STORED:
            acts = (["relist", "call_farmer", "none"] if signal and signal["rule_says"] in ("sell_window", "split")
                    else ["none", "call_farmer"])
        elif v.state in WAITING_ON_FARMER and hours >= P.STALE_FARMER_HOURS:
            acts = ["call_farmer", "none"]
        elif (v.state is State.AWAITING_FUNDS and hours >= P.STALE_FUNDS_HOURS) or \
                (v.state is State.SELL_ARRANGING and hours >= P.STALE_TRUCK_HOURS):
            acts = ["run_recovery", "call_farmer", "none"]
        lots.append({"ref": ref, "crop": v.lot.crop, "quantity_qtl": v.lot.quantity_qtl, "mandi": v.lot.home_mandi,
                     "stage": READABLE.get(v.state, v.state.value), "hours_in_stage": hours,
                     "needs_cafe": need, "allowed_actions": acts, "farmer_language": v.lang,
                     **({"storage": signal} if signal else {})})
        refmap[ref], allowed[ref] = v.case_id, acts
    # the prices behind lots that need something first, then the busiest crop and mandi; at most PRICE_ROWS, so the
    # analyst writes every line it is given (with 15 rows a live model skipped one and was refused)
    weight: dict = {}
    for lot in lots:
        k = (lot["crop"], lot["mandi"])
        weight[k] = weight.get(k, 0) + (100 if lot["allowed_actions"] != ["none"] else 1)
    price_rows = sorted((p for p in prices.cache.values() if p), key=lambda p: -weight.get((p["crop"], p["mandi"]), 0))
    price_rows = price_rows[:P.PRICE_ROWS]
    # only lots with something to do go to the agents; the rest are one count (smaller prompts, faster answers:
    # measured 9 s for a triage over 33 lots). A stored lot always goes, the sell-or-hold flow reads every one.
    acting = [x for x in lots if x["allowed_actions"] != ["none"] or "storage" in x]
    return ({"lots": acting, "lots_moving_on_their_own": len(lots) - len(acting), "prices": price_rows,
             "actions": {a: ACTIONS[a] for a in ACTIONS}}, refmap, allowed)


# ------------------------------------------------------------------ shared checks

def _refs(state: dict) -> set[str]:
    return {x["ref"] for x in state["facts"].get("lots", [])} | {x["ref"] for x in state["facts"].get("buyers", [])}


def _texts(items: list, key: str, state: dict, **kw) -> list[str]:
    out = []
    for it in items:
        for p in text_problems(it.get(key, ""), state["facts"], _refs(state), **kw):
            out.append(f"{it.get('ref', '?')}: {p}")
    return out


# ------------------------------------------------------------------ flow 1: the Cafe morning run

PRICE_NOTES = {"type": "OBJECT", "required": ["notes"], "properties": {"notes": {"type": "ARRAY", "items": {
    "type": "OBJECT", "required": ["crop", "mandi", "trend", "line"], "properties": {
        "crop": {"type": "STRING"}, "mandi": {"type": "STRING"},
        "trend": {"type": "STRING", "enum": ["up", "down", "flat", "unknown"]}, "line": {"type": "STRING"}}}}}}
TRIAGE = {"type": "OBJECT", "required": ["items"], "properties": {"items": {"type": "ARRAY", "items": {
    "type": "OBJECT", "required": ["ref", "action", "priority", "why"], "properties": {
        "ref": {"type": "STRING"}, "action": {"type": "STRING", "enum": list(ACTIONS)},
        "priority": {"type": "INTEGER"}, "why": {"type": "STRING"}}}}}}
PLAN = {"type": "OBJECT", "required": ["headline", "lines"], "properties": {
    "headline": {"type": "STRING"}, "lines": {"type": "ARRAY", "items": {
        "type": "OBJECT", "required": ["ref", "text"], "properties": {"ref": {"type": "STRING"}, "text": {"type": "STRING"}}}}}}


def _price_prompt(s: dict) -> str:
    return (f"You are the price analyst of a village JanAI Cafe. For each price row below write one line the operator "
            f"can read out: the crop, the mandi, today's modal price per quintal and how it sits against its 30-day "
            f"average. Copy `trend` exactly as given. Say the date the price is from. {ENGLISH} Never predict.\n"
            f"Facts: {facts_text({'prices': s['facts']['prices']})}")


def _price_check(d: dict, s: dict) -> list[str]:
    rows = {(p["crop"], p["mandi"]): p for p in s["facts"]["prices"]}
    p: list[str] = []
    seen = set()
    for n in d["notes"]:
        k = (n["crop"], n["mandi"])
        if k not in rows:
            p.append(f"price row not in the facts: {k}")
        elif n["trend"] != rows[k]["trend"]:
            p.append(f"{k}: trend {n['trend']} but the figures say {rows[k]['trend']}")
        seen.add(k)
        p += [f"{k}: {x}" for x in text_problems(n["line"], s["facts"], set(), limit=220)]
    if seen != set(rows):
        p.append("not every price row has a line")
    return p


def _price_rule(s: dict) -> dict:
    notes = []
    for r in s["facts"]["prices"]:
        line = f"{r['crop'].title()} at {r['mandi']}: Rs {r['per_qtl']:,} per quintal ({r['as_of'] or 'date not known'})"
        if r["change_pct"] is not None:
            line += f", {abs(r['change_pct']):g}% {'above' if r['change_pct'] >= 0 else 'below'} its 30-day average"
        notes.append({"crop": r["crop"], "mandi": r["mandi"], "trend": r["trend"], "line": line + "."})
    return {"notes": notes}


def _triage_prompt(s: dict) -> str:
    return (f"You are the case triager of a village JanAI Cafe. Look at every open lot and the price notes. Pick ONE "
            f"action per lot from that lot's own `allowed_actions` (nothing else), and a priority: 1 = today first, "
            f"2 = today, 3 = can wait. A lot with `needs_cafe` set is always priority 1. When the buyer's money or the "
            f"truck is late and run_recovery is offered, prefer run_recovery: it finds out what broke. Leave out lots whose only "
            f"sensible action is none. `why` is one short sentence from the facts. {ENGLISH}\n"
            f"Price notes: {facts_text(s['prices'])}\nFacts: {facts_text(s['facts'])}")


def _triage_check(d: dict, s: dict) -> list[str]:
    lots = {x["ref"]: x for x in s["facts"]["lots"]}
    p: list[str] = []
    refs = [i["ref"] for i in d["items"]]
    if len(refs) != len(set(refs)):
        p.append("a lot appears twice")
    for i in d["items"]:
        lot = lots.get(i["ref"])
        if lot is None:
            p.append(f"unknown lot {i['ref']}")
            continue
        if i["action"] not in lot["allowed_actions"]:
            p.append(f"{i['ref']}: action {i['action']} was not offered for this lot")
        if i["priority"] not in (1, 2, 3):
            p.append(f"{i['ref']}: priority must be 1, 2 or 3")
        if lot["needs_cafe"] and i["priority"] != 1:
            p.append(f"{i['ref']}: needs the Cafe, so priority 1")
    for ref, lot in lots.items():
        if lot["needs_cafe"] and ref not in refs:
            p.append(f"{ref}: needs the Cafe but was left out")
    return p + _texts(d["items"], "why", s, limit=200)


def _triage_rule(s: dict) -> dict:
    items = []
    for lot in s["facts"]["lots"]:
        a = lot["allowed_actions"][0]
        if a == "none":
            continue
        pr = 1 if lot["needs_cafe"] else 2
        why = lot["needs_cafe"] or (f"{lot['stage']} for {lot['hours_in_stage']} hours" if a != "relist"
                                    else "the sell-or-store rule says this is a selling window")
        items.append({"ref": lot["ref"], "action": a, "priority": pr, "why": why[0].upper() + why[1:] + "."})
    return {"items": sorted(items, key=lambda x: x["priority"])}


def _plan_prompt(s: dict) -> str:
    return (f"You write the JanAI Cafe operator's plan for today. A headline of at most 12 words with no date and no "
            f"figure, then exactly one line "
            f"per triage item (same refs, same order), each line saying what to do and the reason, at most 30 words. "
            f"{ENGLISH}\nTriage: {facts_text(s['triage'])}\nFacts: {facts_text(s['facts'])}")


def _plan_check(d: dict, s: dict) -> list[str]:
    want = [i["ref"] for i in s["triage"]["items"]]
    got = [x["ref"] for x in d["lines"]]
    p = [] if got == want else [f"lines must follow the triage refs {want}, got {got}"]
    p += [f"headline: {x}" for x in text_problems(d["headline"], s["facts"], _refs(s), limit=100)]
    return p + _texts(d["lines"], "text", s, limit=240)


def _plan_rule(s: dict) -> dict:
    lots = {x["ref"]: x for x in s["facts"]["lots"]}
    n = len(s["triage"]["items"])
    lines = []
    for i in s["triage"]["items"]:
        lot = lots[i["ref"]]
        lines.append({"ref": i["ref"], "text": f"{ACTIONS[i['action']].capitalize()}: {lot['crop']}, "
                                               f"{lot['quantity_qtl']:g} quintal at {lot['mandi']}. {i['why']}"})
    return {"headline": f"{n} lot{'s' if n != 1 else ''} to act on today" if n else "Nothing needs the Cafe today",
            "lines": lines}


MORNING = [
    Step("price analyst: today's prices against the 30-day average", "flow_prices", "flow_price_notes", "prices",
         PRICE_NOTES, _price_prompt, _price_check, _price_rule),
    Step("case triager: one offered action per lot, ranked", "flow_triage", "flow_triage", "triage", TRIAGE,
         _triage_prompt, _triage_check, _triage_rule),
    Step("plan writer: the operator's lines for today", "flow_writer", "flow_plan_lines", "plan", PLAN,
         _plan_prompt, _plan_check, _plan_rule),
]


# ------------------------------------------------------------------ flow 2: sell or hold, for stored crop

HOLD_READ = {"type": "OBJECT", "required": ["reads"], "properties": {"reads": {"type": "ARRAY", "items": {
    "type": "OBJECT", "required": ["ref", "rule_says", "note"], "properties": {
        "ref": {"type": "STRING"}, "rule_says": {"type": "STRING", "enum": ["sell_window", "hold", "split", "no_signal"]},
        "note": {"type": "STRING"}}}}}}
SCRIPT = {"type": "OBJECT", "required": ["scripts"], "properties": {"scripts": {"type": "ARRAY", "items": {
    "type": "OBJECT", "required": ["ref", "points"], "properties": {
        "ref": {"type": "STRING"}, "points": {"type": "ARRAY", "items": {"type": "STRING"}}}}}}}


def _rule_says(lot: dict) -> str:
    return (lot.get("storage") or {}).get("rule_says") or "no_signal"


def _hold_prompt(s: dict) -> str:
    return (f"You read stored crop for a JanAI Cafe. For each lot copy `storage.rule_says` (or no_signal when it is "
            f"missing) and write a note of at most 2 sentences: today's price against what storage is worth by the "
            f"rule, from the facts only. {ENGLISH} Never predict; the rule's range is a range, not a promise.\n"
            f"Facts: {facts_text(s['facts'])}")


def _hold_check(d: dict, s: dict) -> list[str]:
    lots = {x["ref"]: x for x in s["facts"]["lots"]}
    p = []
    if {r["ref"] for r in d["reads"]} != set(lots):
        p.append("one read per stored lot")
    for r in d["reads"]:
        if r["ref"] in lots and r["rule_says"] != _rule_says(lots[r["ref"]]):
            p.append(f"{r['ref']}: says {r['rule_says']}, the rule says {_rule_says(lots[r['ref']])}")
    return p + _texts(d["reads"], "note", s, limit=260)


def _hold_rule(s: dict) -> dict:
    reads = []
    prices = {(p["crop"], p["mandi"]): p for p in s["facts"]["prices"]}
    for lot in s["facts"]["lots"]:
        st, pr = lot.get("storage") or {}, prices.get((lot["crop"], lot["mandi"]))
        rs = _rule_says(lot)
        if pr and st.get("store_low_per_qtl") is not None:
            note = (f"Today Rs {pr['per_qtl']:,} a quintal; by the rule, storing is worth Rs {st['store_low_per_qtl']:,} "
                    f"to {st['store_mid_per_qtl']:,} over {st['horizon_days']} days.")
        else:
            note = "No forecast range for this crop and mandi, so the rule gives no signal."
        reads.append({"ref": lot["ref"], "rule_says": rs, "note": note})
    return {"reads": reads}


def _script_prompt(s: dict) -> str:
    return (f"For each stored lot write 2 or 3 talking points the JanAI Cafe operator can use when calling the farmer: "
            f"what the rule says, that the choice is his, and that a re-list only asks buyers again and still needs "
            f"his yes. {ENGLISH} No figure that is not in the facts.\nReads: {facts_text(s['reads'])}\n"
            f"Facts: {facts_text(s['facts'])}")


def _script_check(d: dict, s: dict) -> list[str]:
    want = {x["ref"] for x in s["facts"]["lots"]}
    p = [] if {x["ref"] for x in d["scripts"]} == want else ["one script per stored lot"]
    for sc in d["scripts"]:
        if not 1 <= len(sc["points"]) <= 4:
            p.append(f"{sc['ref']}: 1 to 4 points")
        for pt in sc["points"]:
            p += [f"{sc['ref']}: {x}" for x in text_problems(pt, s["facts"], _refs(s), limit=200)]
    return p


def _script_rule(s: dict) -> dict:
    scripts = []
    for r in s["reads"]["reads"]:
        say = {"sell_window": "The rule says today's price is a selling window.",
               "split": "The rule says selling part now and storing part is reasonable.",
               "hold": "The rule says storing is still worth more than selling today.",
               "no_signal": "The rule has no signal for this crop today."}[r["rule_says"]]
        scripts.append({"ref": r["ref"], "points": [say, "The choice is his alone.",
                                                    "A re-list only asks buyers again; nothing is sold without his yes."]})
    return {"scripts": scripts}


SELL_OR_HOLD = [
    Step("storage reader: the sell-or-store rule on today's price", "flow_prices", "flow_hold_read", "reads",
         HOLD_READ, _hold_prompt, _hold_check, _hold_rule),
    Step("call script: what to tell the farmer", "flow_writer", "flow_call_script", "scripts", SCRIPT,
         _script_prompt, _script_check, _script_rule),
]


# ------------------------------------------------------------------ flow 3: recovery of one stuck sale

CAUSES = {State.AWAITING_FUNDS: ["buyer_slow_to_pay", "buyer_gone", "too_early_to_tell"],
          State.SELL_ARRANGING: ["truck_late", "truck_no_show", "too_early_to_tell"],
          State.STOPPED: ["handed_back_to_a_person"],
          State.SETTLING: ["slip_waiting", "too_early_to_tell"],
          State.WEIGHING: ["buyer_not_at_field", "weights_disagree", "too_early_to_tell"]}
for _s in WAITING_ON_FARMER:
    CAUSES[_s] = ["farmer_not_answering", "farmer_unsure", "too_early_to_tell"]
STEPS = {"wait": "wait: Bele's own timers are still running",
         "call_farmer": "call the farmer and explain where the sale stands",
         "call_buyer": "call the buyer about the money (Bele promotes the next bid by itself if he is gone)",
         "call_transporter": "call the transporter about the pickup",
         "open_case": "open the lot and read its steps"}
NEXT = {State.AWAITING_FUNDS: ["call_buyer", "wait", "call_farmer"],
        State.SELL_ARRANGING: ["call_transporter", "wait", "call_farmer"],
        State.STOPPED: ["call_farmer", "open_case"], State.SETTLING: ["wait", "open_case"],
        State.WEIGHING: ["call_buyer", "call_farmer", "wait"]}
for _s in WAITING_ON_FARMER:
    NEXT[_s] = ["call_farmer", "wait"]
SAFE_EVENTS = 40  # event types are code names (bids_invited, funds_in, ...); their data is never sent


def recovery_facts(ctx: Any, v: CaseView, now: datetime) -> dict:
    last = v.events[-1].at if v.events else now
    chosen = (v.chosen or {}).get("bid_id")
    standby = sum(1 for r in v.ranking if r.get("bid_id") != chosen) if v.ranking else 0
    return {"lots": [{"ref": "L1", "crop": v.lot.crop if v.lot else None,
                      "quantity_qtl": v.lot.quantity_qtl if v.lot else None,
                      "stage": READABLE.get(v.state, v.state.value), "hours_in_stage": _hours(now, last),
                      "needs_cafe": needs_cafe(ctx, v)}],
            "timeline": [{"event": e.type, "hours_ago": _hours(now, e.at), "by": e.actor.split(":")[0]}
                         for e in v.events[-P.TIMELINE_EVENTS:]],
            "counts": {"recovery_attempts": v.recovery_attempts, "payment_chases": v.payment_chases,
                       "standby_bids": standby, "truck_booked": bool(v.truck), "picked_up": v.picked_up_at is not None},
            "possible_causes": CAUSES.get(v.state, ["nothing_stuck"]),
            "possible_steps": {k: STEPS[k] for k in NEXT.get(v.state, ["wait", "open_case"])}}


DIAGNOSE = {"type": "OBJECT", "required": ["cause", "evidence"], "properties": {
    "cause": {"type": "STRING"}, "evidence": {"type": "ARRAY", "items": {"type": "STRING"}}}}
NEXT_STEP = {"type": "OBJECT", "required": ["step", "why", "say_to_farmer"], "properties": {
    "step": {"type": "STRING"}, "why": {"type": "STRING"}, "say_to_farmer": {"type": "STRING"}}}


def _diag_prompt(s: dict) -> str:
    return (f"You diagnose one stuck sale for the JanAI Cafe. Pick the cause from `possible_causes` only, and give 1 to "
            f"3 pieces of evidence, each a short sentence from the timeline and counts. {ENGLISH}\n"
            f"Facts: {facts_text(s['facts'])}")


def _diag_check(d: dict, s: dict) -> list[str]:
    p = [] if d["cause"] in s["facts"]["possible_causes"] else [f"cause {d['cause']} was not offered"]
    if not 1 <= len(d["evidence"]) <= 3:
        p.append("1 to 3 pieces of evidence")
    for e in d["evidence"]:
        p += text_problems(e, s["facts"], {"L1"}, limit=200)
    return p


def _diag_rule(s: dict) -> dict:
    f, lot = s["facts"], s["facts"]["lots"][0]
    causes, h = f["possible_causes"], lot["hours_in_stage"]
    c = causes[0] if (h >= P.STALE_FARMER_HOURS or len(causes) == 1) else causes[-1]
    if "buyer_gone" in causes and f["counts"]["payment_chases"] >= 2:
        c = "buyer_gone"
    if "truck_no_show" in causes and h >= P.STALE_TRUCK_HOURS:
        c = "truck_no_show"
    return {"cause": c, "evidence": [f"{lot['stage'].capitalize()} for {h} hours.",
                                     f"Payment chases so far: {f['counts']['payment_chases']}."]}


def _next_prompt(s: dict) -> str:
    return (f"Pick the Cafe's next step for this stuck sale from `possible_steps` only. `why` is one sentence. "
            f"`say_to_farmer` is one or two plain English sentences the operator can put in his own words when calling "
            f"the farmer: where the sale stands, and that nothing changes without his yes. {ENGLISH}\n"
            f"Diagnosis: {facts_text(s['diagnosis'])}\nFacts: {facts_text(s['facts'])}")


def _next_check(d: dict, s: dict) -> list[str]:
    p = [] if d["step"] in s["facts"]["possible_steps"] else [f"step {d['step']} was not offered"]
    return (p + [f"why: {x}" for x in text_problems(d["why"], s["facts"], {"L1"}, limit=200)]
            + [f"say_to_farmer: {x}" for x in text_problems(d["say_to_farmer"], s["facts"], {"L1"}, limit=240)])


def _next_rule(s: dict) -> dict:
    step = next(iter(s["facts"]["possible_steps"]))
    return {"step": step, "why": s["facts"]["possible_steps"][step].capitalize() + ".",
            "say_to_farmer": f"Your sale is at this stage: {s['facts']['lots'][0]['stage']}. Nothing changes without "
                             f"your yes."}


RECOVERY = [
    Step("diagnosis: what broke, from the timeline", "flow_recovery", "flow_diagnose", "diagnosis", DIAGNOSE,
         _diag_prompt, _diag_check, _diag_rule),
    Step("next step: what the Cafe can do now", "flow_recovery", "flow_next_step", "next", NEXT_STEP,
         _next_prompt, _next_check, _next_rule),
]


# ------------------------------------------------------------------ flow 4: a write-up of one ring flag

RING_WORDS = ("fraud", "guilty", "cheat", "criminal", "block", "ban ", "banned", "blacklist", "drop the", "remove the",
              "suspend", "proven", "proves")
RING_READ = {"type": "OBJECT", "required": ["plain", "evidence"], "properties": {
    "plain": {"type": "STRING"}, "evidence": {"type": "ARRAY", "items": {"type": "STRING"}}}}
RING_NOTE = {"type": "OBJECT", "required": ["note", "questions", "suggest"], "properties": {
    "note": {"type": "STRING"}, "questions": {"type": "ARRAY", "items": {"type": "STRING"}},
    "suggest": {"type": "STRING", "enum": ["look_closer", "likely_innocent", "wait_for_more_rounds"]}}}


def ring_facts(flag: dict, rule: str) -> tuple[dict, dict]:
    """(facts, B-ref -> buyer name). Buyer ids and names stay on the server."""
    names = {}
    buyers = []
    for i, b in enumerate(flag["buyers"], 1):
        ref = f"B{i}"
        names[ref] = b.get("name") or b.get("buyer_id") or ref
        buyers.append({"ref": ref})
    ev = flag.get("evidence") or {}
    return {"pattern": flag["pattern"], "rule": rule, "buyers": buyers, "lots_count": len(flag.get("lots") or []),
            "measures": ev}, names


def _rr_prompt(s: dict) -> str:
    return (f"You help a person at a JanAI Cafe review a ring-pattern flag over closed bid rounds. A flag is a pattern "
            f"for a human to look at, never proof, and it never blocks anyone. Say in one or two sentences what the "
            f"pattern means here (`plain`), and give 1 to 3 pieces of evidence from the measures, naming buyers only "
            f"as B1, B2. {ENGLISH}\nFacts: {facts_text(s['facts'])}")


def _rr_check(d: dict, s: dict) -> list[str]:
    p = text_problems(d["plain"], s["facts"], _refs(s), RING_WORDS, limit=260)
    if not 1 <= len(d["evidence"]) <= 3:
        p.append("1 to 3 pieces of evidence")
    for e in d["evidence"]:
        p += text_problems(e, s["facts"], _refs(s), RING_WORDS, limit=200)
    return p


def _rr_rule(s: dict) -> dict:
    f = s["facts"]
    who = ", ".join(b["ref"] for b in f["buyers"])
    return {"plain": f"Pattern {f['pattern'].replace('_', ' ')} across {f['lots_count']} lots, buyers {who}.",
            "evidence": [f["rule"][:190]]}


def _rn_prompt(s: dict) -> str:
    return (f"Write the review note (at most 180 characters) a Cafe person could save on this flag, 1 to 3 questions "
            f"to ask before deciding, and a suggestion: look_closer, likely_innocent or wait_for_more_rounds. The "
            f"person decides; you only suggest. {ENGLISH}\nRead: {facts_text(s['read'])}\nFacts: {facts_text(s['facts'])}")


def _rn_check(d: dict, s: dict) -> list[str]:
    p = text_problems(d["note"], s["facts"], _refs(s), RING_WORDS, limit=180)
    if not 1 <= len(d["questions"]) <= 3:
        p.append("1 to 3 questions")
    for q in d["questions"]:
        p += text_problems(q, s["facts"], _refs(s), RING_WORDS, limit=200)
    return p


def _rn_rule(s: dict) -> dict:
    return {"note": s["read"]["plain"][:180], "questions": ["Do these buyers trade together outside Bele?",
                                                            "Did the farmers on these lots say anything about the bids?"],
            "suggest": "look_closer"}


RING = [
    Step("pattern reader: what the flag means", "flow_rings", "flow_ring_read", "read", RING_READ, _rr_prompt,
         _rr_check, _rr_rule),
    Step("note writer: the reviewer's note and questions", "flow_rings", "flow_ring_note", "note", RING_NOTE,
         _rn_prompt, _rn_check, _rn_rule),
]
