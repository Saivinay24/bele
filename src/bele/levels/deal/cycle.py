"""Truck by truck: a deal-locked lot of more than one truck, sold to a registered buyer (final spec section 19).

The rule: load n is paid in full, THEN its truck is booked, it is weighed and loaded at the farm gate, and it reaches
the buyer; only then is load n+1 due. The loads not yet paid are committed by his earnest deposit.

How it sits on the engine (agent/orchestrator.py is not re-written): the case stays in AWAITING_FUNDS while the loads
cycle, and the engine's `funds_gate` hook calls `step()` here on every step. Each load's truck, weighment and delivery are
events on the case file (`deal_load_*`). When the LAST load is weighed, the engine's own `funds_received`, `truck_booked`
and `picked_up` are written once, for the whole lot: the total weighed, the weight-averaged moisture cut, and the trucks'
hire added up. The engine then draws the one slip with `settle()` (unedited) on that total, as for any lot.

A load unpaid by its due time and the engine's reminders: the engine's buyer recovery runs (`on_buyer_gone`), as it
does when he walks away (POST /walk). Then: his deposit goes to the farmer; a load he paid that has not left the farm
goes back to him; the loads already loaded stay sold and are settled on their weighed quantity (`part()`, its own slip,
paid out on the farmer's yes through POST /api/deal/cases/{cid}/part/yes); the lot and any dues still owed are cut
down to what is left, and the remaining offers (the standby first) are put to the farmer for that quantity, his yes
still needed.

Simulated: the trucks (the standby simulated transporter), the weighbridge and moisture meter, and the delivery (a load
reaches the buyer params.LOAD_TRANSIT_HOURS after loading). A registered transporter does not see these per-load
bookings; the last one is the engine's booking.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from bele import constants as C
from bele.agent import messages as MSG
from bele.agent.case import CaseView, DuesIn
from bele.agent.orchestrator import _paise, _whole_rupees_paise
from bele.domain.pooling import LotLeg, pool
from bele.domain.settlement import Path, settle
from bele.levels.deal import params as P


def load_events(v: CaseView, fr_seq: int) -> dict[int, dict]:
    """What happened to each load of the sale asked for by funds_requested `fr_seq`, from the case file."""
    out: dict[int, dict] = {}
    for e in v.events:
        if not e.type.startswith("deal_load_") or e.data.get("fr_seq") != fr_seq:
            continue
        x = out.setdefault(int(e.data["n"]), {"cancels": 0})
        if e.type == "deal_load_truck_booked":
            x["truck"] = e.data
        elif e.type == "deal_load_truck_cancelled":
            x.pop("truck", None)
            x["cancels"] += 1
        elif e.type == "deal_load_picked_up":
            x["pickup"] = e.data
        elif e.type == "deal_load_delivered":
            x["delivered"] = e.at.isoformat()
        elif e.type == "deal_load_due":
            x["due"] = {"due_at": e.data["due_at"], "seq": e.seq}
        elif e.type == "deal_load_refused":
            x["refused"] = e.data
    return out


def chases_since(v: CaseView, seq: int) -> int:
    return sum(1 for e in v.events if e.type == "payment_chased" and e.seq > seq)


def _wait(v: CaseView) -> dict:
    return {"paid": False, "view": v}


def totals(picked: list[dict]) -> dict:
    """The weighed total of loaded loads, and the moisture cut averaged by weight, so that price x (1 - cut) x total is
    the sum of each load's own price x (1 - its cut) x its weight (to the 4th decimal of the cut)."""
    weighed = round(sum(float(p["weighment_qtl"]) for p in picked), 3)
    declared = round(sum(float(p["declared_qtl"]) for p in picked), 3)
    cut = round(sum(float(p["moisture_cut_pct"]) * float(p["weighment_qtl"]) for p in picked) / weighed, 4) \
        if weighed else 0.0
    ms = [(p["moisture_pct"], float(p["weighment_qtl"])) for p in picked if p.get("moisture_pct") is not None]
    moist = round(sum(m * w for m, w in ms) / sum(w for _m, w in ms), 1) if ms and sum(w for _m, w in ms) else None
    return {"weighed": weighed, "declared": declared, "cut": cut, "moisture": moist,
            "base": picked[0].get("moisture_base_pct") if picked else None}


def step(deal: Any, v: CaseView, bid: dict) -> dict:
    """One step of the load cycle, called from the engine's funds_gate. Returns {"view": ...} after moving a load (or
    to wait), or {"paid": False, "due_at", "chases"} for the load now due, so the engine's reminders and recovery run
    on that load's due time."""
    agent, now = deal.agent, deal.clock.now()
    ls = deal.loads(v)
    fr_seq, of = ls[0]["fr_seq"], ls[0]["of"]
    ev = load_events(v, fr_seq)
    for x in ls:
        n, e = x["n"], ev.get(x["n"], {"cancels": 0})
        if e.get("delivered"):
            continue
        if "pickup" in e:  # on its way to the buyer (only a load before the last: the last one ends the cycle)
            if now < datetime.fromisoformat(e["pickup"]["at"]) + timedelta(hours=P.LOAD_TRANSIT_HOURS):
                return _wait(v)
            return {"paid": False, "view": delivered(deal, v, bid, x, ls)}
        if "truck" in e:
            if now < datetime.fromisoformat(e["truck"]["pickup_at"]):
                return _wait(v)
            return {"paid": False, "view": load_up(deal, v, bid, x, ls, e)}
        if not x["paid"]:
            seq = fr_seq if n == 1 else e["due"]["seq"]
            return {"paid": False, "due_at": x["due_at"], "chases": chases_since(v, seq)}
        return {"paid": False, "view": book(deal, v, bid, x, e)}
    return _wait(v)


def book(deal: Any, v: CaseView, bid: dict, x: dict, e: dict) -> CaseView:
    agent, now = deal.agent, deal.clock.now()
    q = x["quantity_qtl"]
    pickup_at = now + timedelta(hours=C.PICKUP_LEAD_HOURS)
    if bid["pickup_by_buyer"]:
        tb = {"booking_id": f"BUYER-PICKUP-{x['n']}", "vehicle": "buyer's own truck"}
        cost = 0
    else:
        tb = agent.sys.transport.book(v.case_id, bid["mandi"], q, 100 * x["n"] + e["cancels"])
        trucks = pool([LotLeg(v.case_id, v.lot.village_cluster, bid["mandi"], q, bid["distance_km"])])
        cost = _whole_rupees_paise(sum(t.share(v.case_id) for t in trucks))
    data = {"fr_seq": x["fr_seq"], "bid_id": bid["bid_id"], "n": x["n"], "of": x["of"], "quantity_qtl": q,
            "booking_id": tb["booking_id"], "vehicle": tb["vehicle"], "transport_paise": cost,
            "distance_km": bid["distance_km"], "pickup_at": pickup_at.isoformat()}
    return agent._emit(v, ("deal_load_truck_booked", "system:transport", data, True),
                       agent._say(v, MSG.at(v.lang).funds_in(bid["buyer_name"])),
                       agent._say(v, MSG.at(v.lang).truck_booked(tb["vehicle"], 0, pickup_at)))


def load_up(deal: Any, v: CaseView, bid: dict, x: dict, ls: list[dict], e: dict) -> CaseView:
    """At the loading slot: the truck is there (or cancelled and rebooked), the load is weighed and its moisture read
    at the farm gate, in front of the farmer, before loading; the engine's own limits decide whether it loads."""
    agent = deal.agent
    tr = e["truck"]
    if not tr["booking_id"].startswith("BUYER-PICKUP"):
        st = agent.sys.transport.status(v.case_id, tr["booking_id"])
        if not st["ok"]:
            v = agent._emit(v, ("deal_load_truck_cancelled", "system:transport",
                                {"fr_seq": x["fr_seq"], "bid_id": bid["bid_id"], "n": x["n"], "reason": st["reason"]},
                                True))
            v = book(deal, v, bid, x, {"cancels": e["cancels"] + 1})
            return agent._emit(v, agent._say(v, MSG.at(v.lang).truck_rebooked()))
    q = x["quantity_qtl"]
    w = agent.sys.transport.weigh(v.case_id, v.lot.crop, q, v.lot.moisture_pct)
    base, reject = C.MOISTURE_BASE_PCT.get(v.lot.crop), C.MOISTURE_REJECT_PCT.get(v.lot.crop)
    m = w.get("moisture_pct")
    if m is not None and reject is not None and m > reject:
        return refused(deal, v, bid, x, ls, w, f"load {x['n']} read {m:g}% moisture at pickup, above the "
                                               f"{reject:g}% limit")
    if w["weighed_qtl"] < q * (1 - C.WEIGH_TOLERANCE_PCT):
        return refused(deal, v, bid, x, ls, w, f"load {x['n']} weighed {w['weighed_qtl']:g} quintal against "
                                               f"{q:g} said")
    cut = round(max(0.0, m - base) * C.MOISTURE_CUT_PER_POINT, 4) if (m is not None and base is not None) else 0.0
    pk = {"fr_seq": x["fr_seq"], "bid_id": bid["bid_id"], "n": x["n"], "of": x["of"],
          "weighment_qtl": min(w["weighed_qtl"], q), "declared_qtl": q, "moisture_pct": m, "moisture_base_pct": base,
          "moisture_cut_pct": cut, "where": w["where"], "sample_id": f"S-{v.case_id}-{x['n']}",
          "at": deal.clock.now().isoformat()}
    v = agent._emit(v, ("deal_load_picked_up", "system:transport", pk, True))
    if x["n"] < x["of"]:
        return v
    return last_loaded(deal, v, bid, x)


def last_loaded(deal: Any, v: CaseView, bid: dict, x: dict) -> CaseView:
    """The last load is on its truck: the engine's money-in, truck and pickup are written once for the whole lot, and
    the engine draws the one slip on the total weighed."""
    agent = deal.agent
    ev = load_events(v, x["fr_seq"])
    picked = [ev[n]["pickup"] for n in sorted(ev) if "pickup" in ev[n]]
    t = totals(picked)
    hire = sum(int(ev[n]["truck"]["transport_paise"]) for n in sorted(ev) if "truck" in ev[n])
    last = ev[x["n"]]["truck"]
    pay = deal.store.payment(x["reference"])
    return agent._emit(
        v,
        ("funds_received", f"buyer:{bid['buyer_id']}", {"utr": pay["utr"] if pay else None,
                                                        "amount_paise": int(v.funds["amount_paise"]),
                                                        "loads": x["of"]}, True),
        ("truck_booked", "system:transport", {
            "simulated": True, "booking_id": last["booking_id"], "destination": bid["mandi"],
            "load_qtl": t["declared"], "vehicle": last["vehicle"], "transport_paise": hire, "shared_with": [],
            "distance_km": bid["distance_km"], "pickup_at": last["pickup_at"], "loads": x["of"],
            "note": f"{x['of']} trucks, one per load; the hire is the {x['of']} trucks added up"}, True),
        ("picked_up", "system:transport", {
            "weighment_qtl": t["weighed"], "declared_qtl": t["declared"], "moisture_pct": t["moisture"],
            "moisture_base_pct": t["base"], "moisture_cut_pct": t["cut"],
            "where": f"farm gate, load by load ({x['of']} loads; simulated weighbridge and moisture meter)",
            "sample_id": f"S-{v.case_id}", "loads": x["of"]}, True))


def delivered(deal: Any, v: CaseView, bid: dict, x: dict, ls: list[dict]) -> CaseView:
    """A load before the last has reached the buyer (simulated): the next load is due, his promised payment delay
    counted from now (and never sooner than params.NEXT_LOAD_MIN_HOURS)."""
    agent = deal.agent
    due = deal.clock.now() + max(timedelta(days=float(bid["payment_delay_days"])),
                                 timedelta(hours=P.NEXT_LOAD_MIN_HOURS))
    nxt = ls[x["n"]]
    return agent._emit(v, ("deal_load_delivered", "system:transport",
                           {"fr_seq": x["fr_seq"], "bid_id": bid["bid_id"], "n": x["n"], "of": x["of"]}, True),
                       ("deal_load_due", "agent", {"fr_seq": x["fr_seq"], "bid_id": bid["bid_id"], "n": nxt["n"],
                                                   "of": x["of"], "due_at": due.isoformat(),
                                                   "amount_paise": nxt["amount_paise"]}),
                       deal.tell(v, "buyer_deal_load_done", b=bid["buyer_name"], n=x["n"], of=x["of"],
                                 q=f"{nxt['quantity_qtl']:g}", at=due.strftime("%d %b %Y %H:%M")))


def refused(deal: Any, v: CaseView, bid: dict, x: dict, ls: list[dict], w: dict, reason: str) -> CaseView:
    """A load the farm-gate reading refuses: it is not loaded and its payment goes back to the buyer (no fault of his:
    his deposit comes back when the case stops). Loads already loaded stay sold, settled on their weight. The rest of
    the crop stays with the farmer and the lot goes to the Cafe to be listed again, as the engine does for one truck."""
    agent = deal.agent
    v = agent._emit(v, ("deal_load_refused", "system:transport", {"fr_seq": x["fr_seq"], "bid_id": bid["bid_id"],
                                                                   "n": x["n"], "of": x["of"], **w, "reason": reason},
                        True),
                    ("funds_refunded", "system:settlement", {"amount_paise": x["amount_paise"],
                                                             "to": f"buyer:{bid['buyer_id']}", "load": x["n"]}, True))
    moved = [y for y in ls if y["picked"]]
    if moved:
        v = agent._emit(v, *part(deal, v, bid, moved))
    return agent._stop(v, f"{reason}; the rest of the lot has to be listed again with the weighed quantity")


def part(deal: Any, v: CaseView, bid: dict, moved: list[dict]) -> list:
    """The loads a buyer took before the sale stopped short, settled on their weighed quantity with `settle()`, dues
    first (as the engine does). Paid out on the farmer's yes (POST /api/deal/cases/{cid}/part/yes)."""
    agent = deal.agent
    ev = load_events(v, moved[0]["fr_seq"])
    picked = [ev[y["n"]]["pickup"] for y in moved]
    t = totals(picked)
    hire = sum(int(ev[y["n"]]["truck"]["transport_paise"]) for y in moved if "truck" in ev[y["n"]])
    dues = agent._dues_for_settlement(v)
    s = settle(path=Path.RELEASE, buyer_id=bid["buyer_id"], price_per_qtl_paise=_paise(bid["price_per_qtl"] * (1 - t["cut"])),
               quantity_qtl=t["weighed"], transport_paise=hire, dues=dues, allow_partial_dues=True, whole_rupees=True)
    payouts = [{"to": p.to, "paise": p.paise, "reason": p.reason} for p in s.payouts]
    tr = sum(p.paise for p in s.payouts if p.to.startswith("trader:"))
    paid_in = sum(int(y["amount_paise"]) for y in moved)
    who = v.dues.trader_name if v.dues and dues and dues.total_paise else None
    data = {"fr_seq": moved[0]["fr_seq"], "bid_id": bid["bid_id"], "buyer_id": bid["buyer_id"],
            "buyer_name": bid["buyer_name"], "loads": [y["n"] for y in moved], "of": moved[0]["of"],
            "weighed_qtl": t["weighed"], "declared_qtl": t["declared"], "moisture_cut_pct": t["cut"],
            "transport_paise": hire, "gross_paise": s.gross_paise, "paid_in_paise": paid_in,
            "buyer_refund_paise": max(0, paid_in - s.gross_paise), "payouts": payouts, "farmer_paise": s.farmer_paise,
            "dues_total_paise": dues.total_paise if dues else 0, "dues_paid_paise": tr,
            "dues_carried_forward_paise": s.dues_carried_forward_paise,
            "balanced": sum(p["paise"] for p in payouts) == s.gross_paise}
    slip = MSG.at(v.lang).settlement_slip(s.gross_paise / 100, who, tr / 100, hire / 100, s.farmer_paise / 100,
                                          dues_total=(dues.total_paise / 100) if dues else 0.0,
                                          still_owed=s.dues_carried_forward_paise / 100, weighed_qtl=t["weighed"],
                                          declared_qtl=t["declared"], moisture_cut_pct=t["cut"],
                                          told_in_hand=s.farmer_paise / 100, payee=v.payee_name)
    return [("deal_part_settled", "agent", data), agent._say(v, slip),
            deal.tell(v, "buyer_deal_part_settled", b=bid["buyer_name"], q=f"{t['declared']:g}",
                      amount=MSG.rs(s.farmer_paise / 100).replace("₹", ""))]


def remainder(deal: Any, v: CaseView, part_data: dict) -> CaseView:
    """After part of the lot was sold: the lot is what is left, the dues are what that part did not clear (a fixed
    figure, no further interest computed by Bele), and the offers are ranked again for that quantity, so the farmer
    hears what each remaining offer puts in his hand now."""
    agent = deal.agent
    left = round(float(v.lot.quantity_qtl) - float(part_data["declared_qtl"]), 3)
    why = f"{part_data['declared_qtl']:g} quintal sold to {part_data['buyer_name']} before he stopped"
    items: list = [("lot_corrected", "agent", {"lot": v.lot.model_copy(update={"quantity_qtl": left}).model_dump(),
                                               "why": why, "by": "deal_lock"})]
    if v.dues and part_data["dues_total_paise"]:
        carried = int(part_data["dues_carried_forward_paise"])
        items.append(("dues_recorded", "agent", {"dues": DuesIn(
            trader_id=v.dues.trader_id, trader_name=v.dues.trader_name, principal_rupees=carried / 100, rate_pa=0.0,
            days_outstanding=0, agreed_total_rupees=carried / 100, source=v.dues.source).model_dump(),
            "why": f"what the {part_data['declared_qtl']:g} quintal sold did not clear", "by": "deal_lock"}))
    v = agent._emit(v, *items)
    return agent._emit(v, ("ranked", "agent", {"ranking": agent._rank(v), "why": f"{left:g} quintal left"}))
