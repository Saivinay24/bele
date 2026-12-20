"""The deal lock (final spec section 19, docs/levels/DEAL.md, contract docs/levels/DEAL_CONTRACT.md).

Switch: BELE_DEAL_LOCK=1 or create_app(deal_lock=True). OFF by default: then no hook is set on the agent or the app, the
deal routes answer "off", and every sale is byte for byte what it was. With it ON, for every lot listed from the moment
it was switched on:
  * a registered buyer asks for a field visit, the farmer says yes or no, the buyer marks it done; only then may he bid;
  * his bid is binding and carries an earnest deposit; it enters the sealed round only once the deposit is paid into
    the sale's virtual account (POST /api/deal/pay); a replaced bid tops up or part-releases;
  * the simulated buyers' visits and deposits are simulated and labelled so;
  * the chosen registered buyer's pay-in comes ONLY through POST /api/deal/pay, every load in full (no part payment);
    the moment it is in, the case moves (funds received, truck booked); unpaid by the due time and the reminders, the
    engine's own buyer recovery runs;
  * walking away (POST /walk, not paying, or cancelling after paying through the held-payments cancel): his deposit goes
    to the farmer (ledger line, a sentence in his language), and the standby is put to the farmer (his yes still needed);
  * a double-entry ledger per sale (ledger.py), read by both sides.

Multi-load lots (more than constants.TRUCK_CAPACITY_QTL) go truck by truck (cycle.py): load n is paid in full, then
its truck is booked, it is weighed and loaded, and it reaches the buyer; only then is load n+1 due. A buyer who stops
part way loses his deposit to the farmer; the loads already loaded stay sold on their own slip (paid on the farmer's
yes, POST /api/deal/cases/{cid}/part/yes), and the remaining offers are put to him for what is left.

Rules, not AI: no language model is called anywhere in this level. Every figure is computed here or in the engine.
"""

from __future__ import annotations

import hashlib
import json
import math
import uuid
from datetime import timedelta
from typing import Any

from fastapi import HTTPException, Query, Request  # module level: postponed annotations
from pydantic import BaseModel, Field

from bele import constants as C
from bele.agent import messages as MSG
from bele.agent.case import CaseView, State, line_payload
from bele.lang import en_messages
from bele.lang import get as get_lang
from bele.levels.deal import cycle
from bele.levels.deal import ledger as L
from bele.levels.deal import params as P
from bele.levels.deal import planning
from bele.levels.deal.store import DealStore

GETS = {"buyer": {"/api/deal/buyer", "/api/deal/methods", "/api/deal/quote"},
        "farmer": {"/api/deal/case/{cid}", "/api/deal/methods", "/api/farmer/outlook", "/api/farmer/prices"},
        "transporter": {"/api/deal/methods"}, "operator": {"/api/deal/methods"}}
GET_QUERY = {"/api/deal/methods": {"amount_paise": "15000000"},
             "/api/deal/quote": {"lot_id": "LNONE0000", "price_per_qtl": "2000", "quantity_qtl": "20"},
             "/api/farmer/outlook": {"crop": "maize"},
             "/api/farmer/prices": {"crop": "maize", "quantity_qtl": "20"}}
GET_ALSO_OK: dict[str, list[int]] = {"/api/deal/quote": [404]}  # the matrix asks about a lot that does not exist,
# and with the switch off the quote answers DEAL_LOCK_OFF

SIM_NOTE = ("Simulated bank: the virtual account, every credit, refund and release are simulated in software. No money "
            "moves. In production a licensed escrow partner (a bank, or an RBI-authorised payment aggregator with "
            "scheduled-bank escrow) holds the money; Bele never does.")
MULTI_LOAD_NOTE = ("This lot is more than one truck. It goes truck by truck: each load is paid in full, then its truck "
                   "comes, it is weighed and loaded at the farm gate, and it reaches the buyer; only then is the next "
                   "load due. The loads not yet paid are committed by the deposit. One slip at the end, on the total "
                   "weighed.")


class PayIn(BaseModel):
    reference: str = Field(min_length=4, max_length=60)
    method: str = Field(min_length=2, max_length=20)
    amount_paise: int = Field(gt=0, le=10**12)


class AnswerIn(BaseModel):
    allow: bool


class PartYesIn(BaseModel):
    amount_paise: int = Field(gt=0, le=10**12)


def _err(status: int, code: str, message: str, **extra) -> HTTPException:
    return HTTPException(status, {"code": code, "message": message, **extra})


def _rs(paise: int) -> str:
    """Indian grouping without the currency sign: every text here names the currency once, "Rs 2,00,000" or
    "2,00,000 rupees" (MSG.rs adds the rupee sign itself)."""
    return MSG.rs(paise / 100).replace("₹", "")


def method_rows(amount: int, sale_total: int | None = None) -> list[dict]:
    """Which rails can carry `amount` paise for one payment, by the limits in params.py. `sale_total`, when given, is
    the whole sale's value: cash is refused for a sale of Rs 2 lakh or more even if one deposit is below it (limb (c)
    of section 269ST, "one event or occasion")."""
    ban = (f"cash of Rs {_rs(P.CASH_BAN_PAISE)} or more cannot be received for one sale: section 269ST of the "
           "Income-tax Act 1961 (section 186 of the Income-tax Act 2025)")
    cash_banned = amount >= P.CASH_BAN_PAISE or (sale_total is not None and sale_total >= P.CASH_BAN_PAISE)
    # every row also carries its limit and its refusal as a code with the figures (paise), so a screen in another
    # language words them from its own table; the English sentences stay as they were
    out = [{"method": "neft", "label": P.LABELS["neft"], "available": True,
            "limit_note": "no RBI limit; your bank may set its own", "limit_code": "neft", "limit_paise": []}]
    rt = amount >= P.RTGS_MIN_PAISE
    out.append({"method": "rtgs", "label": P.LABELS["rtgs"], "available": rt,
                **({} if rt else {"reason": f"RTGS is for Rs {_rs(P.RTGS_MIN_PAISE)} or more (RBI)",
                                  "reason_code": "rtgs_min", "reason_paise": P.RTGS_MIN_PAISE}),
                "limit_note": f"minimum Rs {_rs(P.RTGS_MIN_PAISE)}, no upper limit (RBI RTGS FAQ)",
                "limit_code": "rtgs", "limit_paise": [P.RTGS_MIN_PAISE]})
    im = amount <= P.IMPS_MAX_PAISE
    out.append({"method": "imps", "label": P.LABELS["imps"], "available": im,
                **({} if im else {"reason": f"IMPS carries at most Rs {_rs(P.IMPS_MAX_PAISE)} a payment (RBI)",
                                  "reason_code": "imps_max", "reason_paise": P.IMPS_MAX_PAISE}),
                "limit_note": f"at most Rs {_rs(P.IMPS_MAX_PAISE)} a payment (RBI, 8 Oct 2021); your bank may set less",
                "limit_code": "imps", "limit_paise": [P.IMPS_MAX_PAISE]})
    for m, cap, who in (("cash_branch", P.CASH_BRANCH_MAX_PAISE, "at a bank branch"),
                        ("cash_bc", P.CASH_BC_MAX_PAISE, "at a banking correspondent")):
        reason = ban if cash_banned else (f"cash {who} into another person's account is at most Rs {_rs(cap)} a "
                                          "deposit (RBI Domestic Money Transfer Directions 2026)" if amount > cap else None)
        code = {"reason_code": "cash_ban", "reason_paise": P.CASH_BAN_PAISE} if cash_banned else (
            {"reason_code": "cash_cap", "reason_paise": cap} if amount > cap else {})
        out.append({"method": m, "label": P.LABELS[m], "available": reason is None,
                    **({"reason": reason, **code} if reason else {}),
                    "limit_note": f"below Rs {_rs(P.CASH_BAN_PAISE)} for the whole sale (section 269ST / 186), and at "
                                  f"most Rs {_rs(cap)} a deposit {who}",
                    "limit_code": "cash", "limit_paise": [P.CASH_BAN_PAISE, cap]})
    out.append({"method": "upi", "label": P.LABELS["upi"], "available": False,
                "reason": (f"UPI person to person stops at Rs {_rs(P.UPI_P2P_MAX_PAISE)} a payment (RBI, 9 Apr 2025), "
                           "below most lots; not offered in this prototype"),
                "reason_code": "upi", "reason_paise": P.UPI_P2P_MAX_PAISE,
                "limit_note": f"Rs {_rs(P.UPI_P2P_MAX_PAISE)} a payment, person to person",
                "limit_code": "upi", "limit_paise": [P.UPI_P2P_MAX_PAISE]})
    return out


def load_plan(quantity_qtl: float, amount_paise: int) -> list[tuple[int, int, float, int]]:
    """(n, of, quintals, paise) for each load: ceil(quantity / truck capacity) loads, full trucks first; the amounts are
    the sale split by weight, the last load taking the remainder so they add up to the paise exactly."""
    of = max(1, math.ceil(quantity_qtl / C.TRUCK_CAPACITY_QTL - 1e-9))
    out, left_q, left_a = [], float(quantity_qtl), int(amount_paise)
    for n in range(1, of + 1):
        q = round(min(C.TRUCK_CAPACITY_QTL, left_q), 3) if n < of else round(left_q, 3)
        a = int(round(amount_paise * q / quantity_qtl)) if n < of else left_a
        out.append((n, of, q, a))
        left_q, left_a = left_q - q, left_a - a
    return out


class Deal:
    def __init__(self, ctx: Any, on: bool) -> None:
        self.ctx, self.on = ctx, on
        self.agent, self.server, self.keys, self.clock, self.lock = ctx.agent, ctx.server, ctx.keys, ctx.clock, ctx.lock
        self.store = DealStore(ctx.agent.store.engine)
        self.before: set[str] = set()
        if on:  # lots listed from the first switch-on are under the deal lock; nothing is written while it is off.
            # The lots that already existed then are recorded by id (the clock has whole seconds, so a time would not
            # separate a lot listed in the same second)
            s = self.server.get("deal_lock_before")
            if s is None:
                s = json.dumps(sorted(c for c, _f, _at in self.agent.store.list_cases()))
                self.server.put("deal_lock_before", s)
            self.before = set(json.loads(s))

    # ------------------------------------------------------------------ plumbing
    def locked(self, v: CaseView) -> bool:
        return bool(self.on and v.case_id not in self.before)

    def registered(self, buyer_id: str) -> bool:
        return self.server.buyer(buyer_id) is not None

    @staticmethod
    def earnest(price: float, qty: float) -> int:
        return L.earnest_for(price, qty, P.EARNEST_PCT, P.EARNEST_MIN_PAISE)

    def replay(self, v: CaseView) -> L.Replay:
        rows = {r["bid_id"]: r for r in self.store.deposits(v.case_id) if r["state"] == "paid"}
        return L.replay(v, rows, self.store.payments(v.case_id), self.earnest)

    def pid(self, cid: str) -> str:
        return self.keys.public_lot_id(cid)

    def case_of(self, pid: str) -> CaseView | None:
        for cid, _f, _at in self.agent.store.list_cases():
            if self.pid(cid) == pid:
                return self.agent.view(cid)
        return None

    def account(self, pid: str) -> dict:
        n = int(hashlib.sha256(f"bele-va:{pid}".encode()).hexdigest()[:15], 16) % 10**13
        return {"account_no": f"9{n:013d}", "ifsc": P.VA_IFSC, "beneficiary": f"Bele sale {pid}",
                "bank": P.BANK["partner"], "simulated": True}

    @staticmethod
    def visits(v: CaseView) -> dict[str, dict]:
        out: dict[str, dict] = {}
        for e in v.events:
            d = e.data
            if e.type == "deal_visit_requested":
                out[d["visit_id"]] = {**d, "status": "requested", "asked_at": e.at.isoformat()}
            elif e.type == "deal_visit_answered" and d["visit_id"] in out:
                out[d["visit_id"]]["status"] = "allowed" if d["allow"] else "refused"
            elif e.type == "deal_visit_done" and d["visit_id"] in out:
                out[d["visit_id"]]["status"] = "done"
        return out

    @staticmethod
    def chosen_bid(v: CaseView) -> dict | None:
        if not v.chosen or v.chosen.get("action") != "sell":
            return None
        return next((r for r in v.ranking if r["bid_id"] == v.chosen["bid_id"]), None)

    def cycles(self, v: CaseView, bid: dict | None) -> bool:
        """Truck by truck (cycle.py): a deal-locked lot of more than one truck, sold to a registered buyer."""
        if bid is None or bid.get("is_match") or not self.locked(v) or not self.registered(bid["buyer_id"]):
            return False
        if getattr(self.agent, "weigh_first", False):
            return False  # weigh first: he pays once, on the weight both agreed, after seeing all of it weighed
        return math.ceil(float(bid["quantity_qtl"]) / C.TRUCK_CAPACITY_QTL - 1e-9) > 1

    def loads(self, v: CaseView, buyer_id: str | None = None) -> list[dict]:
        """The loads of a sale, from the pay-in the engine asked for: the chosen sale, or with `buyer_id` the latest sale
        asked of that buyer (so a buyer who walked away still sees the loads he took). Empty before the farmer's yes."""
        if buyer_id is None:
            bid = self.chosen_bid(v)
            if bid is None:
                return []
            fr = next((e for e in reversed(v.events) if e.type == "funds_requested"
                       and e.data["bid_id"] == bid["bid_id"]), None)
        else:
            fr = next((e for e in reversed(v.events) if e.type == "funds_requested" and e.data["buyer_id"] == buyer_id),
                      None)
            bid = None if fr is None else next((r for e in reversed(v.events)
                                                if e.type == "ranked" and e.seq < fr.seq for r in e.data["ranking"] if r["bid_id"] == fr.data["bid_id"]), None)
        if fr is None or bid is None:
            return []
        live = (self.chosen_bid(v) or {}).get("bid_id") == bid["bid_id"]
        pid, received = self.pid(v.case_id), live and bool((v.funds or {}).get("received"))
        picked = live and bool((v.truck or {}).get("picked_up"))
        delivered_all = live and v.settlement is not None and picked
        cyc = self.cycles(v, bid)
        ev = cycle.load_events(v, fr.seq) if cyc else {}
        out: list[dict] = []
        for n, of, q, a in load_plan(float(fr.data.get("quantity_qtl") or bid["quantity_qtl"]), int(fr.data["amount_paise"])):
            ref = f"LD-{pid}-{fr.seq}-{n}"
            p = self.store.payment(ref)
            e = ev.get(n, {})
            due_at = fr.data.get("due_at") if n == 1 else (e.get("due") or {}).get("due_at")
            if not cyc:
                if delivered_all:
                    state = "delivered"
                elif picked:
                    state = "picked_up"
                elif received and v.truck:
                    state = "truck_booked"
                elif p is not None or received:
                    state = "paid"
                elif live and v.state is State.AWAITING_FUNDS:
                    state = "due"
                else:
                    state = "not_due"
                is_picked = picked
            else:
                is_picked = "pickup" in e
                if e.get("delivered") or (n == of and is_picked and delivered_all):
                    state = "delivered"
                elif is_picked:
                    state = "picked_up"
                elif "truck" in e:
                    state = "truck_booked"
                elif p is not None:
                    state = "paid"
                elif live and v.state is State.AWAITING_FUNDS and (n == 1 or ev.get(n - 1, {}).get("delivered")) \
                        and "refused" not in e:
                    state = "due"
                else:
                    state = "not_due"
            out.append({"n": n, "of": of, "quantity_qtl": q, "amount_paise": a, "reference": ref, "state": state,
                        "due_at": due_at if state == "due" else None,
                        "paid": p is not None or received, "paid_at": p["at"] if p else None,
                        "utr": p["utr"] if p else ((v.funds or {}).get("utr") if received else None),
                        "picked": is_picked, "refunded": "refused" in e,
                        "truck_booked_for": (e.get("truck") or {}).get("pickup_at"),
                        "weighed_qtl": (e.get("pickup") or {}).get("weighment_qtl"),
                        "buyer_id": bid["buyer_id"], "fr_seq": fr.seq, "cycle": cyc})
        return out

    def parts(self, v: CaseView) -> list[dict]:
        """Loads a buyer took before his sale stopped short, each settled on its own slip, and whether the farmer's yes
        has paid it out."""
        out: list[dict] = []
        for e in v.events:
            if e.type == "deal_part_settled":
                out.append({**e.data, "seq": e.seq, "at": e.at.isoformat(), "state": "awaiting_yes"})
            elif e.type == "deal_part_paid_out":
                for x in out:
                    if x["seq"] == e.data["part_seq"]:
                        x["state"], x["paid_at"] = "paid", e.at.isoformat()
        return out

    def tell(self, v: CaseView, key: str, **fill: Any) -> tuple[str, str, dict]:
        local = {k: (MSG.names(x, v.lang) if k == "b" else x) for k, x in fill.items()}
        return ("said", "agent", line_payload(v.lang, get_lang(v.lang).messages[key].format(**local),
                                              en_messages()[key].format(**fill), deal=key))

    # ------------------------------------------------------------------ hooks on the agent
    def funds_gate(self, v: CaseView, bid: dict, k: int) -> dict | None:
        """The agent's hook in _on_awaiting_funds. None: the simulated buyer pays as before. For a registered buyer on
        a deal-locked lot: paid only when he paid in full through POST /api/deal/pay. A lot of more than one truck goes
        truck by truck (cycle.py): each load paid, trucked, weighed and delivered before the next is due."""
        if not self.locked(v) or bid.get("is_match") or not self.registered(bid["buyer_id"]):
            return None
        if self.cycles(v, bid):
            return cycle.step(self, v, bid)
        ls = self.loads(v)
        if ls and all(x["paid"] for x in ls):
            return {"paid": True, "utr": ls[-1]["utr"], "simulated": False}
        return {"paid": False, "reason": "not every load is paid in full yet"}

    def on_buyer_gone(self, agent: Any, v: CaseView, bid: dict, what: str) -> CaseView:
        """Called at the start of the engine's buyer recovery (walked away, did not pay, backed out, cancelled after
        paying): his deposit goes to the farmer, and loads he paid that never left the farm go back to him. Loads
        already loaded (truck by truck) stay sold: they are settled on their weight, and the lot, the dues and the
        remaining offers are cut down to what is left before the engine puts those offers to the farmer."""
        if not self.locked(v):
            return v
        b = bid["buyer_id"]
        held = self.replay(v).hold.get(b, 0)
        mine = self.loads(v) if (self.chosen_bid(v) or {}).get("bid_id") == bid["bid_id"] else []
        partial = 0
        if v.funds and not v.funds.get("received"):
            partial = sum(x["amount_paise"] for x in mine if x["paid"] and not x["picked"] and not x["refunded"])
        moved = [x for x in mine if x["cycle"] and x["picked"]]
        if held <= 0 and partial <= 0 and not moved:
            return v
        sim = not self.registered(b)
        items: list = [("deal_forfeited", "agent", {"buyer_id": b, "buyer_name": bid["buyer_name"],
                                                    "bid_id": bid["bid_id"], "deposit_paise": held, "to": "farmer",
                                                    "why": what, "loads_refunded_paise": partial,
                                                    "loads_kept": [x["n"] for x in moved]}, sim)]
        if held > 0:
            items.append(self.tell(v, "buyer_deal_forfeit", b=bid["buyer_name"], amount=_rs(held)))
        v = agent._emit(v, *items)
        if moved:
            items = cycle.part(self, v, bid, moved)
            v = agent._emit(v, *items)
            v = cycle.remainder(self, v, items[0][2])
        return v

    def farmer_cancel(self, cid: str) -> None:
        """Before the engine's cancel_sale (app.state.deal_cancel). Truck by truck, the engine's rule "undo until the
        truck is loaded" means until the FIRST load is loaded; loads paid and not loaded go back to the buyer (the
        engine refunds only money it marked received, which a lot going truck by truck has not yet)."""
        v = self.agent.view(cid)
        bid = self.chosen_bid(v)
        if not self.cycles(v, bid) or v.state is not State.AWAITING_FUNDS:
            return
        ls = self.loads(v)
        if any(x["picked"] for x in ls):
            raise ValueError("a load of this sale is already loaded: the sale stands")
        back = sum(x["amount_paise"] for x in ls if x["paid"] and not x["refunded"])
        if back:
            self.agent._emit(v, ("funds_refunded", "system:settlement", {"amount_paise": back,
                                                                         "to": f"buyer:{bid['buyer_id']}",
                                                                         "loads": [x["n"] for x in ls if x["paid"]]},
                                 True))

    # ------------------------------------------------------------------ the binding bid (app.state.deal_bid)
    def bid(self, v: CaseView, buyer_id: str, bid: dict, replaced: bool) -> dict:
        short = bid["bid_id"].split("-w-")[1]
        if not self.locked(v):  # a lot listed before the switch: the bid goes in exactly as before
            with self.lock:
                self.agent._emit(self.agent.view(v.case_id), ("bid_received", f"buyer:{buyer_id}", bid, False))
            return {"ok": True, "bid_id": short, "sealed": True, "replaced_your_earlier_bid": replaced}
        with self.lock:
            v = self.agent.view(v.case_id)
            if not any(x["buyer_id"] == buyer_id and x["status"] == "done" for x in self.visits(v).values()):
                raise _err(409, "VISIT_FIRST", "visit the field first: ask for a visit, and after the farmer allows it "
                                               "and you have seen the crop, mark it done")
            dep = self.earnest(bid["price_per_qtl"], bid["quantity_qtl"])
            held = self.replay(v).hold.get(buyer_id, 0)
            had_due = any(r["state"] == "due" for r in self.store.deposits(v.case_id, buyer_id))
            self.store.void_due(v.case_id, buyer_id)
            due = max(0, dep - held)
            ref = f"ED-{self.pid(v.case_id)}-{uuid.uuid4().hex[:6].upper()}"
            bid = {**bid, "binding": True}
            now = self.clock.now()
            self.store.add_deposit(ref, v.case_id, buyer_id, bid, dep, due, "due" if due else "paid", now)
            if not due:  # his deposit already held covers this bid: in the round now, any excess goes back
                self.store.set_deposit(ref, "paid", now)
                self.agent._emit(v, ("bid_received", f"buyer:{buyer_id}", bid, False))
        return {"ok": True, "bid_id": short, "sealed": True, "replaced_your_earlier_bid": replaced or had_due,
                "binding": True, "in_round": not due,
                "deposit": {"reference": ref, "amount_paise": due, "due": bool(due),
                            "virtual_account": self.account(self.pid(v.case_id)), "deposit_paise": dep,
                            "already_held_paise": held, "released_paise": max(0, held - dep),
                            "due_by": v.bid_round_closes_at.isoformat() if v.bid_round_closes_at else None},
                "bank": P.BANK}

    # ------------------------------------------------------------------ what each side reads
    def line_out(self, x: L.Line, me: str | None, names: dict[str, str], lang: str | None) -> dict:
        def label(acct: str) -> str:
            kind, _, rest = acct.partition(":")
            if kind == "buyer":
                return "you" if me and rest == me else names.get(rest, "buyer")
            return {"earnest": "deposit held in the sale account", "va": "the sale account", "farmer": "the farmer",
                    "payout": f"paid out to {rest}"}.get(kind, kind)

        out = {"at": x.at.isoformat(), "what": x.kind, "amount_paise": x.amount, "from": label(x.src),
               "to": label(x.dst), "note": ", ".join(s for s in (x.why.replace("_", " ") if x.why else "",
                                                                f"ref {x.ref}" if x.ref else "",
                                                                f"load {x.n}" if x.n else "",
                                                                "simulated" if x.simulated else "") if s),
               "simulated": x.simulated}
        if lang is not None:
            key = {"deposit_in": "buyer_deal_led_deposit_in", "deposit_back": "buyer_deal_led_deposit_back",
                   "deposit_forfeit": "buyer_deal_led_forfeit", "paid_in": "buyer_deal_led_paid_in",
                   "refund": "buyer_deal_led_refund", "payout": "buyer_deal_led_payout"}[x.kind]
            name = names.get(x.buyer_id or "", "buyer")
            fill = {"b": name, "amount": _rs(x.amount)}
            if x.kind == "payout":
                fill = {"amount": _rs(x.amount)}
            local = {**fill, **({"b": MSG.names(name, lang)} if "b" in fill else {})}
            out["text"] = get_lang(lang).messages[key].format(**local)
            out["en"] = en_messages()[key].format(**fill)
        return out

    @staticmethod
    def names(v: CaseView) -> dict[str, str]:
        out: dict[str, str] = {}
        for e in v.events:
            if e.type == "bid_received":
                out[e.data["buyer_id"]] = e.data["buyer_name"]
        return out

    def buyer_row(self, v: CaseView, me: str) -> dict:
        pid = self.pid(v.case_id)
        mine = [x for x in self.visits(v).values() if x["buyer_id"] == me]
        vis = mine[-1] if mine else None
        rows = [r for r in self.store.deposits(v.case_id, me) if r["state"] != "void"]
        last = rows[-1] if rows else None
        rp = self.replay(v)
        held, lost = rp.hold.get(me, 0), rp.forfeited.get(me, 0)
        open_ = v.state is State.BIDDING
        due_row = last if last and last["state"] == "due" and open_ else None
        chosen = self.chosen_bid(v)
        won = bool(chosen and chosen["buyer_id"] == me)
        if lost:
            status = "forfeited"
        elif won:
            status = "won"
        elif rp.standby == me and held:
            status = "standby"
        elif due_row:
            status = "deposit_due"
        elif held:
            status = "in_round"
        else:
            status = "released"
        bid = None if last is None else {"price_per_qtl": last["bid"]["price_per_qtl"],
                                         "quantity_qtl": last["bid"]["quantity_qtl"], "binding": True, "status": status}
        deposit = None
        if last is not None:
            state = ("to_farmer" if lost and not held else "held" if held else "due" if due_row else "released")
            amount = held if held else lost if state == "to_farmer" else (last["due_paise"] if due_row
                                                                         else last["deposit_paise"])
            deposit = {"reference": last["ref"], "amount_paise": amount, "state": state}
        keys = ("n", "of", "quantity_qtl", "amount_paise", "reference", "state", "due_at", "utr", "weighed_qtl")
        loads = [{k: x[k] for k in keys} for x in (self.loads(v) if won else self.loads(v, me))]
        nxt = None
        if due_row:
            nxt = {"what": "pay_deposit", "reference": due_row["ref"], "amount_paise": due_row["due_paise"],
                   "due_at": v.bid_round_closes_at.isoformat() if v.bid_round_closes_at else None}
        elif won and v.state is State.AWAITING_FUNDS:
            x = next((x for x in self.loads(v) if x["state"] == "due"), None)
            if x:
                nxt = {"what": "pay_load", "reference": x["reference"], "amount_paise": x["amount_paise"],
                       "due_at": x["due_at"]}
        elif status in ("in_round", "won", "standby") and v.state not in (State.PAID, State.STOPPED):
            nxt = {"what": "wait", "reference": None, "amount_paise": None, "due_at": None}
        walkable = won and (v.state is State.AWAITING_FUNDS or (
            v.state is State.SELL_ARRANGING and not (v.truck or {}).get("picked_up")
            and not (v.truck or {}).get("shared_with")))
        lines = [self.line_out(x, me, {}, None) for x in rp.lines if x.buyer_id == me and x.kind != "payout"]
        return {"lot_id": pid, "crop": v.lot.crop, "quantity_qtl": v.lot.quantity_qtl, "area": f"near {v.lot.home_mandi}",
                "visit": None if vis is None else {
                    "visit_id": vis["visit_id"], "status": vis["status"],
                    "village_cluster": v.lot.village_cluster if vis["status"] in ("allowed", "done") else None},
                "bid": bid, "deposit": deposit, "loads": loads, "next": nxt, "virtual_account": self.account(pid),
                "can_walk": walkable, "walk_costs_paise": held if walkable else 0,
                "multi_load": (MULTI_LOAD_NOTE if loads and loads[0]["of"] > 1 else None),
                "parts": [{k: x[k] for k in ("loads", "of", "weighed_qtl", "gross_paise", "paid_in_paise",
                                             "buyer_refund_paise", "state")}
                          for x in self.parts(v) if x["buyer_id"] == me],
                "ledger": sorted(lines, key=lambda r: r["at"], reverse=True), "bank": P.BANK,
                "_touched": max(([vis["asked_at"]] if vis else []) + [r["created_at"] for r in rows], default="")}

    def case_view(self, v: CaseView) -> dict:
        pid = self.pid(v.case_id)
        if not self.locked(v):
            return {"deal_lock": False, "public_lot_id": pid, "note": "this lot is not under the deal lock"}
        rp = self.replay(v)
        names = self.names(v)
        for x in self.visits(v).values():
            names.setdefault(x["buyer_id"], x["buyer_name"])
        open_ = v.state is State.BIDDING
        visits = [{"visit_id": x["visit_id"], "buyer_name": x["buyer_name"], "buyer_kind": x["buyer_kind"],
                   "status": x["status"], "simulated": False} for x in self.visits(v).values()]
        seen: set[str] = set()
        for e in v.events:
            if e.type == "bid_received" and e.simulated and e.data["buyer_id"] not in seen:
                seen.add(e.data["buyer_id"])
                visits.append({"visit_id": None, "buyer_name": e.data["buyer_name"], "buyer_kind": e.data["buyer_kind"],
                               "status": "done", "simulated": True})
        chosen = self.chosen_bid(v)
        buyer = None
        if chosen is not None and not chosen.get("is_match"):
            b = chosen["buyer_id"]
            lost = rp.forfeited.get(b, 0)
            buyer = {"name": chosen["buyer_name"], "deposit_paise": rp.hold.get(b, 0) or lost,
                     "deposit_state": "to_you" if lost else "held" if rp.hold.get(b, 0) else "released"}
        standby = None
        if rp.standby and not open_:
            standby = {"name": names.get(rp.standby, "buyer"), "held": rp.hold.get(rp.standby, 0) > 0}
        loads = [] if open_ else [{k: x[k] for k in ("n", "of", "quantity_qtl", "amount_paise", "state", "paid_at",
                                                     "weighed_qtl")} for x in self.loads(v)]
        parts = [{"buyer_name": x["buyer_name"], "loads": x["loads"], "of": x["of"], "weighed_qtl": x["weighed_qtl"],
                  "gross_paise": x["gross_paise"], "payouts": x["payouts"], "farmer_paise": x["farmer_paise"],
                  "dues_carried_forward_paise": x["dues_carried_forward_paise"], "state": x["state"],
                  "settled_at": x["at"]} for x in self.parts(v)]
        bal = rp.balances()
        lines = [] if open_ else [self.line_out(x, None, names, v.lang) for x in rp.lines]
        return {"deal_lock": True, "public_lot_id": pid, "virtual_account": self.account(pid), "visits": visits,
                "deposits_held": sum(1 for a in rp.hold.values() if a > 0), "buyer": buyer, "standby": standby,
                "loads": loads, "multi_load": MULTI_LOAD_NOTE if loads and loads[0]["of"] > 1 else None, "parts": parts,
                "forfeits_to_you_paise": bal.get(f"farmer:{v.case_id}", 0),
                "ledger": sorted(lines, key=lambda r: r["at"]), "lang": v.lang, "bank": P.BANK,
                "simulated_note": SIM_NOTE}


def mount(app: Any, ctx: Any) -> None:
    on = bool(getattr(ctx, "deal_lock", False))
    deal = Deal(ctx, on)
    app.state.deal = deal
    if on:  # the only places the engine is touched, and only with the switch on
        ctx.agent.funds_gate = deal.funds_gate
        ctx.agent.on_buyer_gone = deal.on_buyer_gone
        app.state.deal_bid = deal.bid
        app.state.deal_cancel = deal.farmer_cancel
    agent, lock, clock = ctx.agent, ctx.lock, ctx.clock

    def need_on() -> None:
        if not on:
            raise _err(404, "DEAL_LOCK_OFF", "the deal lock is off (BELE_DEAL_LOCK=1 turns it on)")

    def open_lot(pid: str) -> CaseView:
        v = deal.case_of(pid)
        if v is None or v.state is not State.BIDDING or not v.lot:
            raise _err(404, "NOT_FOUND", "no lot open for bids with this id")
        if not deal.locked(v):
            raise _err(409, "NOT_LOCKED", "this lot was listed before the deal lock was switched on")
        return v

    # ------------------------------------------------------------------ prototype: a person and the short round
    HUMAN_STEP_MINUTES, HUMAN_BID_MINUTES = 5.0, 1.0
    """[ours] Prototype only. A registered buyer who asks for a visit, or marks it done, keeps the sealed round open at
    least 5 more minutes (the one minute round would close on him); once his deposit is paid and his bid is in, the
    round closes one minute later, on a person's lot and on a sample farmer's 7 day lot alike."""

    def move_close(cid: str, minutes: float, why: str, exactly: bool = False) -> None:
        if not getattr(agent, "bid_round_minutes", None) or getattr(agent, "seeding", False):
            return  # not the prototype (the round is the engine's own), or the seed writing its sample bids
        v = agent.view(cid)
        if v.state is not State.BIDDING or v.bid_round_closes_at is None:
            return
        to = ctx.clock.now() + timedelta(minutes=minutes)
        if exactly or to > v.bid_round_closes_at:
            agent._emit(v, ("round_rescheduled", "agent", {"closes_at": to.isoformat(timespec="seconds"), "why": why,
                                                           "was": v.bid_round_closes_at.isoformat()}))

    # ------------------------------------------------------------------ field visit
    def seeded_farmers() -> set[str]:
        try:
            return set(json.loads(ctx.server.get("seed_farmers") or "[]"))
        except Exception:  # noqa: BLE001
            return set()

    @app.post("/api/deal/lots/{lot_id}/visit")
    def ask_visit(lot_id: str, request: Request):
        me, b = ctx.registered_buyer(request)
        need_on()
        with lock:
            v = open_lot(lot_id)
            if any(x["buyer_id"] == me for x in deal.visits(v).values()):
                raise _err(409, "ALREADY_ASKED", "you have already asked to visit this lot")
            vid = "V" + uuid.uuid4().hex[:9].upper()
            agent._emit(v, ("deal_visit_requested", f"buyer:{me}", {"visit_id": vid, "buyer_id": me,
                                                                   "buyer_name": b["name"], "buyer_kind": b["kind"]}),
                        deal.tell(v, "buyer_deal_visit_asked", b=b["name"]))
            move_close(v.case_id, HUMAN_STEP_MINUTES, "a registered buyer asked for a field visit")
            # prototype only: a lot of one of the seeded sample farmers (bele/seed.py) has nobody to tap "allow", so a
            # buyer trying the app alone would wait for ever. The sample farmer's yes is written by the prototype and
            # marked simulated. A lot listed by a person is never answered for him.
            if getattr(ctx, "demo_on", False) and v.farmer_id in seeded_farmers():
                agent._emit(agent.view(v.case_id), ("deal_visit_answered", "farmer",
                                                    {"visit_id": vid, "allow": True, "by": "prototype sample farmer"}, True))
                return {"visit_id": vid, "status": "allowed", "simulated": True}
        return {"visit_id": vid, "status": "requested"}

    @app.post("/api/deal/cases/{cid}/visits/{visit_id}/answer")
    def answer_visit(cid: str, visit_id: str, body: AnswerIn, request: Request):
        ctx.need(request, "farmer", case_id=cid)
        need_on()
        with lock:
            v = ctx.get(cid)
            x = deal.visits(v).get(visit_id)
            if x is None:
                raise _err(404, "NOT_FOUND", "no visit with this id on your lot")
            if x["status"] != "requested":
                raise _err(409, "ALREADY_ANSWERED", f"this visit is already {x['status']}")
            agent._emit(v, ("deal_visit_answered", "farmer", {"visit_id": visit_id, "allow": body.allow}))
            move_close(cid, HUMAN_STEP_MINUTES, "the farmer answered a field visit")
        return {"status": "allowed" if body.allow else "refused"}

    @app.post("/api/deal/lots/{lot_id}/visit/done")
    def visit_done(lot_id: str, request: Request):
        me, _b = ctx.registered_buyer(request)
        need_on()
        with lock:
            v = open_lot(lot_id)
            x = next((x for x in deal.visits(v).values() if x["buyer_id"] == me), None)
            if x is None or x["status"] not in ("allowed", "done"):
                raise _err(409, "NOT_ALLOWED", "the farmer has not allowed a visit by you"
                           if x else "ask for a visit first")
            if x["status"] == "allowed":
                agent._emit(v, ("deal_visit_done", f"buyer:{me}", {"visit_id": x["visit_id"]}))
                move_close(v.case_id, HUMAN_STEP_MINUTES, "a registered buyer has seen the crop")
        return {"status": "done"}

    # ------------------------------------------------------------------ the simulated bank
    def sale_total_of(reference: str, me: str | None) -> tuple[int, int] | None:
        """(amount due, the sale's total) for a deposit or load reference of this buyer: the figures /api/deal/pay
        checks a method against, so the list and the payment never disagree. None: not his reference."""
        if reference.startswith("ED-"):
            row = deal.store.deposit(reference)
            if row is None or row["buyer_id"] != me:
                return None
            return int(row["due_paise"]), int(round(row["bid"]["price_per_qtl"] * row["bid"]["quantity_qtl"] * 100))
        parts = reference.split("-")
        if len(parts) != 4 or parts[0] != "LD":
            return None
        v = deal.case_of(parts[1])
        ls = deal.loads(v) if v is not None and deal.locked(v) else []
        x = next((x for x in ls if x["reference"] == reference), None)
        if x is None or x["buyer_id"] != me:
            return None
        return int(x["amount_paise"]), sum(y["amount_paise"] for y in ls)

    @app.get("/api/deal/methods")
    def methods(request: Request, amount_paise: int | None = Query(None, gt=0, le=10**12),
                reference: str | None = Query(None, min_length=4, max_length=60)):
        """Which rails can carry a payment. With `reference` (a deposit or load reference of the calling buyer), the
        amount and the whole sale's total come from it and the answer is exactly what /api/deal/pay will accept."""
        w = ctx.need(request, "farmer", "buyer", "transporter", "operator", "person")
        if reference is not None:
            me = w[1] if w and w[0] == "buyer" else None
            with lock:
                got = sale_total_of(reference, me)
            if got is None:
                raise _err(404, "NOT_FOUND", "no payment of yours with this reference")
            amount, total = got
            return {"amount_paise": amount, "sale_total_paise": total, "reference": reference,
                    "methods": method_rows(amount, total), "bank": P.BANK}
        if amount_paise is None:
            raise _err(422, "INVALID_INPUT", "amount_paise or reference is needed")
        return {"amount_paise": amount_paise, "methods": method_rows(amount_paise), "bank": P.BANK,
                "note": "without a reference the whole sale's total is not known: cash may still be refused at "
                        "payment for a sale of Rs " + _rs(P.CASH_BAN_PAISE) + " or more (section 269ST)"}

    @app.get("/api/deal/quote")
    def quote(request: Request, lot_id: str = Query(min_length=3, max_length=40),
              price_per_qtl: float = Query(gt=0, le=10**6), quantity_qtl: float = Query(gt=0, le=10**5, multiple_of=0.001),
              mandi: str | None = Query(default=None, max_length=40)):
        """Before a bid: the earnest deposit it would carry (the same function the bid uses) and the loads it would
        be paid in, truck by truck."""
        ctx.registered_buyer(request)
        need_on()
        with lock:
            v = deal.case_of(lot_id)
            if v is None or not v.lot or not deal.locked(v):
                raise _err(404, "NOT_FOUND", "no deal-locked lot with this id")
            qty = min(float(quantity_qtl), float(v.lot.quantity_qtl))
            if mandi is not None:
                # with the delivery mandi, the bid's own checks first: no deposit is quoted on a bid that would be refused
                if quantity_qtl > v.lot.quantity_qtl:
                    raise ValueError(f"the lot is {v.lot.quantity_qtl:g} quintal; bid for that much or less")
                check = getattr(app.state, "bid_price_check", None)
                if check is not None:
                    check(v.lot.crop, mandi, price_per_qtl)
        amount = int(round(price_per_qtl * qty * 100))
        return {"lot_id": lot_id, "price_per_qtl": price_per_qtl, "quantity_qtl": qty,
                "deposit_paise": deal.earnest(price_per_qtl, qty),
                "rule": f"{P.EARNEST_PCT * 100:g}% of the bid value (price x quantity), at least Rs "
                        f"{_rs(P.EARNEST_MIN_PAISE)}; paid into the sale's account before the bid enters the round",
                "loads": [{"n": n, "of": of, "quantity_qtl": q, "amount_paise": a}
                          for n, of, q, a in load_plan(qty, amount)],
                "note": "the loads are the sale value before any dues the farmer's lender nets off; the exact figure "
                        "of each load is set at the farmer's yes", "bank": P.BANK}

    def check_method(method: str, amount: int, sale_total: int) -> None:
        row = next((r for r in method_rows(amount, sale_total) if r["method"] == method), None)
        if row is None:
            raise _err(422, "INVALID_INPUT", f"method: one of {', '.join(P.METHODS)}")
        if not row["available"]:
            raise _err(422, "METHOD_LIMIT", row["reason"], method=method)

    @app.post("/api/deal/pay")
    def pay(body: PayIn, request: Request):
        me, _b = ctx.registered_buyer(request)
        need_on()
        utr = "SIMDEAL" + uuid.uuid4().hex[:10].upper()
        with lock:
            now = clock.now()
            if body.reference.startswith("ED-"):
                row = deal.store.deposit(body.reference)
                if row is None or row["buyer_id"] != me:
                    raise _err(404, "NOT_FOUND", "no deposit of yours with this reference")
                if row["state"] == "paid":
                    raise _err(409, "ALREADY_PAID", "this deposit is already paid")
                if row["state"] != "due":
                    raise _err(409, "REPLACED", "this bid was replaced by a newer one; pay that one's reference")
                if body.amount_paise != row["due_paise"]:
                    raise _err(422, "PART_PAYMENT", f"pay exactly Rs {_rs(row['due_paise'])} for this deposit, no more "
                                                    "and no less", amount_due_paise=row["due_paise"])
                check_method(body.method, body.amount_paise,
                             int(round(row["bid"]["price_per_qtl"] * row["bid"]["quantity_qtl"] * 100)))
                v = agent.view(row["case_id"])
                if v.state is not State.BIDDING or (v.bid_round_closes_at and now >= v.bid_round_closes_at):
                    raise _err(409, "ROUND_CLOSED", "the bid round has closed; this deposit was not taken")
                deal.store.set_deposit(body.reference, "paid", now, body.method, utr)
                agent._emit(v, ("bid_received", f"buyer:{me}", row["bid"], False))
                move_close(v.case_id, HUMAN_BID_MINUTES, "a registered buyer's binding bid is in", exactly=True)
                return {"paid": True, "utr": utr, "bank": P.BANK, "reference": body.reference,
                        "what": "deposit", "bid_in_round": True}
            parts = body.reference.split("-")
            if len(parts) != 4 or parts[0] != "LD":
                raise _err(404, "NOT_FOUND", "no payment of yours with this reference")
            v = deal.case_of(parts[1])
            ls = deal.loads(v) if v is not None and deal.locked(v) else []
            x = next((x for x in ls if x["reference"] == body.reference), None)
            if x is None or x["buyer_id"] != me:
                raise _err(404, "NOT_FOUND", "no payment of yours with this reference")
            if x["paid"]:
                raise _err(409, "ALREADY_PAID", "this load is already paid")
            if v.state is not State.AWAITING_FUNDS or x["state"] != "due":
                raise _err(409, "NOT_DUE", f"load {x['n']} of {x['of']} is not due yet: each load falls due when the "
                                           "one before it has reached you" if x["n"] > 1 else
                           "nothing is due on this lot now")
            if body.amount_paise != x["amount_paise"]:
                raise _err(422, "PART_PAYMENT", f"load {x['n']} of {x['of']} is Rs {_rs(x['amount_paise'])}: pay it in "
                                                "full, in one payment; no part payment, no balance later",
                           amount_due_paise=x["amount_paise"])
            check_method(body.method, body.amount_paise, sum(y["amount_paise"] for y in ls))
            deal.store.add_payment(body.reference, v.case_id, me, x["fr_seq"], x["n"], x["amount_paise"], body.method,
                                   utr, now, v.events[-1].seq)
            v = ctx.run(v.case_id)  # the money is in: the case moves now (that load's truck is booked)
            now_ = next((y for y in deal.loads(v) if y["reference"] == body.reference), x) \
                if deal.chosen_bid(v) is not None else x
        return {"paid": True, "utr": utr, "bank": P.BANK, "reference": body.reference, "what": "load", "n": x["n"],
                "of": x["of"], "lot_moving": bool((v.funds or {}).get("received")) or now_["state"] == "truck_booked",
                "load_state": now_["state"]}

    # ------------------------------------------------------------------ walking away
    @app.post("/api/deal/lots/{lot_id}/walk")
    def walk(lot_id: str, request: Request):
        me, _b = ctx.registered_buyer(request)
        need_on()
        with lock:
            v = deal.case_of(lot_id)
            bid = deal.chosen_bid(v) if v is not None and deal.locked(v) else None
            if bid is None or bid["buyer_id"] != me:
                raise _err(404, "NOT_FOUND", "no lot of yours with this id")
            if v.state in (State.WEIGHING, State.AWAITING_FUNDS):
                agent._recover_buyer(v, bid, "the buyer walked away before paying", what="buyer_walked")
            elif v.state is State.SELL_ARRANGING and not (v.truck or {}).get("picked_up"):
                if (v.truck or {}).get("shared_with"):
                    raise _err(409, "NOT_NOW", "this truck is shared with a neighbour; call the JanAI Cafe")
                agent.buyer_cancel(v.case_id, 0, MSG.at(v.lang).buyer_backed_out(bid["buyer_name"]))
            else:
                raise _err(409, "NOT_NOW", "the crop is already loaded: the sale stands")
            v = ctx.run(v.case_id)
            lost = next((e.data for e in reversed(v.events) if e.type == "deal_forfeited" and e.data["buyer_id"] == me),
                        {})
            kept = next((x for x in reversed(deal.parts(v)) if x["buyer_id"] == me), None)
        return {"forfeited_paise": int(lost.get("deposit_paise") or 0), "to": "farmer",
                "refunded_paise": int(lost.get("loads_refunded_paise") or 0), "lot_id": lot_id, "bank": P.BANK,
                "loads_kept": None if kept is None else {"loads": kept["loads"], "weighed_qtl": kept["weighed_qtl"],
                                                          "settled_paise": kept["gross_paise"],
                                                          "refund_paise": kept["buyer_refund_paise"]}}

    # ------------------------------------------------------------------ the part a buyer took before stopping
    @app.post("/api/deal/cases/{cid}/part/yes")
    def part_yes(cid: str, body: PartYesIn, request: Request):
        """The farmer's yes to the slip of the loads a buyer took before his sale stopped short: the exact figure he
        heard, then it is paid out (lender first, as the slip says). Works whatever became of the rest of the lot."""
        ctx.need(request, "farmer", case_id=cid)
        need_on()
        with lock:
            v = ctx.get(cid)
            x = next((x for x in deal.parts(v) if x["state"] == "awaiting_yes"), None)
            if x is None:
                raise _err(404, "NOT_FOUND", "no part sale waiting for your yes on this lot")
            if body.amount_paise != x["farmer_paise"]:
                raise _err(422, "AMOUNT_MISMATCH", f"the slip pays you Rs {_rs(x['farmer_paise'])}; say yes to that figure",
                           amount_paise=x["farmer_paise"])
            to_trader = sum(p["paise"] for p in x["payouts"] if p["to"].startswith("trader:"))
            said = MSG.at(v.lang).paid(x["farmer_paise"] / 100, v.dues.trader_name if (to_trader and v.dues) else None,
                                       to_trader / 100, None)
            agent._emit(v, ("deal_part_yes", "farmer", {"part_seq": x["seq"], "amount_paise": x["farmer_paise"]}),
                        ("deal_part_paid_out", "system:settlement", {"part_seq": x["seq"], "payouts": x["payouts"],
                                                                     "buyer_id": x["buyer_id"],
                                                                     "buyer_refund_paise": x["buyer_refund_paise"]},
                         True), agent._say(v, said), agent._sms(v, said))
        return {"paid": True, "farmer_paise": x["farmer_paise"], "payouts": x["payouts"], "bank": P.BANK}

    # ------------------------------------------------------------------ the two views
    @app.get("/api/deal/buyer")
    def buyer_view(request: Request):
        me, _b = ctx.registered_buyer(request)
        if not on:
            return []
        out = []
        for cid, _f, _at in agent.store.list_cases():
            v = agent.view(cid)
            if not v.lot or not deal.locked(v):
                continue
            touched = any(x["buyer_id"] == me for x in deal.visits(v).values()) or deal.store.deposits(cid, me) \
                or (deal.chosen_bid(v) or {}).get("buyer_id") == me
            if touched:
                row = deal.buyer_row(v, me)
                # the sample farmer's answers on this lot were written by the prototype (app.py stand-in): say so
                row["farmer_simulated"] = any(e.type == "stand_in" for e in v.events) or any(
                    e.type == "deal_visit_answered" and e.simulated for e in v.events)
                # his bid is in the sealed round: when it closes (the lot's own listing already tells every buyer),
                # so "in the sealed round, nothing due" is not a wait with no end in sight
                row["round_closes_at"] = (v.bid_round_closes_at.isoformat(timespec="seconds")
                                          if (row["bid"] or {}).get("status") == "in_round"
                                          and v.state is State.BIDDING and v.bid_round_closes_at else None)
                out.append(row)
        out.sort(key=lambda r: r.pop("_touched"), reverse=True)
        return out

    @app.get("/api/deal/case/{cid}")
    def farmer_view(cid: str, request: Request):
        ctx.need(request, "farmer", case_id=cid)
        v = ctx.run(cid)
        out = deal.case_view(v)

        def local(x: Any) -> None:
            # every buyer named on his screen also in his script, beside the name of record (as his offers carry it)
            if isinstance(x, dict):
                if isinstance(x.get("buyer_name"), str):
                    x["buyer_name_local"] = MSG.names(x["buyer_name"], v.lang)
                for y in x.values():
                    local(y)
            elif isinstance(x, list):
                for y in x:
                    local(y)

        local(out)
        return out

    planning.mount(app, ctx)
