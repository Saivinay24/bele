"""The transporter's screen and the buyer's won lots: the truck our sale already books, now with its own screen.

A job is one truck booking (one booking id, never the buyer's own vehicle) whose buyer money is already in
settlement and which is not loaded yet; a village load is one job with several legs. Every booking is still made
by the standby simulated transporter exactly as before. A transporter the Cafe has registered sees the open jobs
near his base mandi and may accept one (the booking is then his, on every lot that shares it), decline it (hidden
from his board, nothing else), or cancel one he holds before loading (the same recovery and rebook path as a
cancelled simulated truck). His schedule is an overlap check of fixed blocks (domain/schedule.py), not an optimiser.

What he sees: pickup village cluster, nearest mandi, destination mandi, crop, quintals per lot, how many lots, the
loading slot, the distance and his hire. Never: a case id, farmer id, farmer or payee name, phone, the sale price,
any bid, the sale value, dues, a lender, the buyer's name (a lender is the buyer on some lots, so the buyer's name
could reveal a debt), or anything said to the farmer. The job id is a keyed hash of the booking id and opens
nothing else.

A buyer's won lots carry his own bid, what he pays in and how delivery is going, and the village cluster: the farmer
chose him, so from the confirm onward he is told where to collect (D1); null again if that sale is cancelled. Never the
farmer's name, phone, dues, lender, other bids or the case id.
"""

from __future__ import annotations

import json
import unicodedata
import uuid
from datetime import datetime
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from pydantic import BaseModel, Field, field_validator

from bele import constants as C
from bele.agent.case import CaseView, State
from bele.api.market import harvest_date
from bele.domain.schedule import block, first_clash
from bele.geo import MANDIS, road_km

BUYER_PICKUP = "BUYER-PICKUP"
SIMULATED_NOTE = ("Every truck is booked first with the standby simulated transporter; a job you accept becomes "
                  "yours. Weighing, moisture reading and payout are simulated.")
# a stint on a booking ends with one of these when the lot leaves it without loading (sale undone, lot stopped)
LEFT_BOOKING = {"truck_released", "sale_cancelled", "stopped", "pickup_refused", "back_to_farmer"}


class TransporterIn(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    mandi: str
    vehicle: str = Field(default="7 t LCV", min_length=2, max_length=40)
    capacity_qtl: float = Field(default=C.TRUCK_CAPACITY_QTL, gt=0, le=1000)

    @field_validator("name", "vehicle")
    @classmethod
    def _text(cls, v: str) -> str:
        # a name in an Indian script carries vowel signs and viramas, which are marks (Mn, Mc), not letters: isalnum()
        # alone refused every Kannada, Telugu or Hindi name
        if not all(ch.isalnum() or unicodedata.category(ch) in ("Mn", "Mc") or ch in " .,'()&-\u200c\u200d" for ch in v):
            raise ValueError("letters, numbers, spaces and . , ' ( ) & - only")
        return v.strip()

    @field_validator("mandi")
    @classmethod
    def _mandi(cls, v: str) -> str:
        if v not in MANDIS:
            raise ValueError("unknown mandi")
        return v


class HereIn(BaseModel):
    """Weigh first: the buyer, or the man he sent, is at the farmer's field."""
    rep_name: str | None = Field(None, max_length=60)
    rep_phone: str | None = Field(None, pattern=r"^[6-9]\d{9}$")


class WeightIn(BaseModel):
    """Weigh first: the net weight read off the weighbridge slip, in quintals."""
    net_qtl: float = Field(gt=0, le=100000)

def stints(v: CaseView) -> list[dict]:
    """Each truck booking this lot has been on, in order, from its own events: the booking's data (hire re-split
    when a neighbour joined), who held it, and how it ended (cancelled, left, loaded, paid)."""
    out: list[dict] = []
    cur: dict | None = None
    for e in v.events:
        t, d = e.type, e.data
        if t == "truck_booked":
            cur = None
            if d.get("booking_id") != BUYER_PICKUP:
                cur = {"case": v, "booking_id": d["booking_id"], "data": dict(d), "transporter_id": d.get("transporter_id"),
                       "end": None, "picked": None, "paid_paise": None}
                out.append(cur)
        elif cur is None:
            continue
        elif t == "truck_shared":
            cur["data"].update(transport_paise=d["transport_paise"], shared_with=d["shared_with"])
        elif t == "truck_accepted" and d.get("booking_id") == cur["booking_id"]:
            cur["transporter_id"] = d["transporter_id"]
        elif t == "truck_cancelled":
            cur["end"] = {"kind": "cancelled", "actor": e.actor, "at": e.at}
            cur = None
        elif t == "picked_up":
            cur["picked"] = {"weighed_qtl": d.get("weighment_qtl"), "at": e.at}
        elif t == "paid_out":
            cur["paid_paise"] = sum(p["paise"] for p in d.get("payouts", []) if p["to"] == "transporter")
            cur = None
        elif t in LEFT_BOOKING or (t == "bids_invited"):
            if cur["picked"] is None:
                cur["end"] = {"kind": "left", "actor": e.actor, "at": e.at}
            cur = None
    return out


def live(s: dict) -> bool:
    v: CaseView = s["case"]
    return s["end"] is None and s["picked"] is None and v.state is State.SELL_ARRANGING \
        and (v.truck or {}).get("booking_id") == s["booking_id"]


def mount_transport(app: FastAPI, ns: Any) -> None:
    agent, server, keys, clock, lock, need = ns.agent, ns.server, ns.keys, ns.clock, ns.lock, ns.need

    def job_id(booking_id: str) -> str:
        return "J" + keys._sig(f"job:{booking_id}")[:10].upper()

    def bookings() -> dict[str, list[dict]]:
        """Every truck booking any lot has been on, by booking id, with each lot's stint on it."""
        out: dict[str, list[dict]] = {}
        for cid, _f, _at in agent.store.list_cases():
            for s in stints(agent.view(cid)):
                out.setdefault(s["booking_id"], []).append(s)
        return out

    def by_job_id() -> dict[str, tuple[str, list[dict]]]:
        return {job_id(b): (b, ss) for b, ss in bookings().items()}

    def registered(request: Request) -> tuple[str, dict]:
        _, tid = need(request, "transporter")
        t = server.transporter(tid)
        if t is None:
            raise HTTPException(403, {"code": "FORBIDDEN", "message": "transporter not registered"})
        return tid, t

    def held_blocks(tid: str, books: dict[str, list[dict]]) -> list[tuple[str, tuple[datetime, datetime]]]:
        """His accepted jobs that are still to load, newest slot first being irrelevant: one block each."""
        held = []
        for b, ss in books.items():
            mine = [s for s in ss if live(s) and s["transporter_id"] == tid]
            if mine:
                held.append((job_id(b), block(datetime.fromisoformat(mine[0]["data"]["pickup_at"]))))
        return sorted(held, key=lambda h: h[1][0])

    def _sample_farmers() -> set:
        try:
            return set(json.loads(server.get("seed_farmers") or "[]"))
        except Exception:  # noqa: BLE001
            return set()

    def job_out(b: str, legs: list[dict], tid: str, *, status: str, clash: str | None = None,
                cancelled: dict | None = None) -> dict:
        first = legs[0]
        lot = first["case"].lot
        start, end = block(datetime.fromisoformat(first["data"]["pickup_at"]))
        counted = [s for s in legs if s["end"] is None]  # the lots he is paid for: not cancelled, not left
        picked = [s for s in legs if s["picked"]]
        paid = sum(s["paid_paise"] or 0 for s in counted)
        expected = sum(int(s["data"].get("transport_paise", 0)) for s in counted)
        is_paid = bool(counted) and all(s["paid_paise"] is not None for s in counted) and paid == expected
        # held payments (levels/escrow): money secured from the moment the freight is carved out of the pay-in
        money = esc.job_money(b, legs, tid) if (esc := getattr(app.state, "escrow", None)) else None
        if money and money.get("held_payments"):
            # his hire sits in its own hold and leaves it only on his drop proof and the buyer's confirm. The farmer's
            # slip names the truck line the moment the farmer releases his own money, which may be before the drop:
            # the job is paid when the ledger has released the hire, not when the slip says so
            paid = int(money["hire_released_paise"])
            is_paid = bool(counted) and paid == expected
        return {
            "job_id": job_id(b), "status": status, "crop": lot.crop,
            # prototype: this load belongs to a seeded sample farmer and buyer, whose answers the prototype writes
            "sample_parties": first["case"].farmer_id in _sample_farmers(),
            "pickup": {"village_cluster": lot.village_cluster, "near": lot.home_mandi},
            "destination": first["data"].get("destination"),
            "distance_km": round(max(float(s["data"].get("distance_km") or 0) for s in legs), 1),
            "load_qtl": round(sum(float(s["data"].get("load_qtl") or 0) for s in legs), 2), "lots": len(legs),
            "legs": sorted(({"village_cluster": s["case"].lot.village_cluster,
                             "quantity_qtl": float(s["data"].get("load_qtl") or 0)} for s in legs),
                           key=lambda x: (x["village_cluster"], -x["quantity_qtl"])),
            "shared": len(legs) > 1,
            "pickup_at": start.isoformat(), "ends_at": end.isoformat(),
            "hire_paise": sum(int(s["data"].get("transport_paise", 0)) for s in legs),
            "clashes_with": clash,
            "held_by": "standby_simulated" if status == "open" else "you",
            "pickup_confirmed": ({"weighed_qtl": round(sum(float(s["picked"]["weighed_qtl"] or 0) for s in picked), 2),
                                  "at": max(s["picked"]["at"] for s in picked).isoformat()} if picked else None),
            "payout": {"expected_paise": expected, "paid_paise": paid, "paid": is_paid, "simulated": True},
            "cancelled": cancelled,
            "money": money,
        }

    def near(t: dict, legs: list[dict]) -> bool:
        return all(road_km(t["mandi"], s["case"].lot.home_mandi) <= C.INVITE_RADIUS_KM for s in legs)

    def open_legs(ss: list[dict], t: dict) -> list[dict] | None:
        """The lots on an open booking this transporter may take: money in, not loaded, before its loading slot, held
        by the standby, near his base, and within what his truck carries. None when it is not open to him."""
        legs = [s for s in ss if live(s)]
        if not legs or any(s["transporter_id"] for s in legs):
            return None
        if clock.now() >= datetime.fromisoformat(legs[0]["data"]["pickup_at"]):
            return None  # the loading slot has started: the standby truck is already on its way
        if not near(t, legs) or sum(float(s["data"].get("load_qtl") or 0) for s in legs) > t["capacity_qtl"]:
            return None
        return legs

    def schedule_entry(b: str, ss: list[dict], tid: str) -> dict | None:
        mine = [s for s in ss if s["transporter_id"] == tid]
        if not mine:
            return None
        if any(live(s) for s in mine):
            return job_out(b, [s for s in mine if live(s)], tid, status="accepted")
        loaded = [s for s in mine if s["picked"]]
        if loaded:
            j = job_out(b, loaded, tid, status="picked_up")
            if j["payout"]["paid"]:
                j["status"] = "paid"
            return j
        ends = [s["end"] for s in mine if s["end"]]
        gone = [x for x in ends if x["kind"] == "cancelled"] or ends
        if not gone:
            return None
        x = gone[0]
        by = ("you" if x["actor"] == f"transporter:{tid}" else "simulated_failure") if x["kind"] == "cancelled" \
            else "sale_cancelled"
        j = job_out(b, mine, tid, status="cancelled", cancelled={"by": by, "at": x["at"].isoformat()})
        j["payout"].update(expected_paise=0, paid_paise=0, paid=False)
        return j

    # ------------------------------------------------------------------ the Cafe onboards a transporter

    @app.post("/api/operator/transporters")
    def register_transporter(body: TransporterIn, request: Request):
        _, operator_id = need(request, "operator")
        if server.transporter_by_name(body.name):
            raise ValueError("a transporter with this name is already registered")
        tid = "V" + uuid.uuid4().hex[:7].upper()
        server.add_transporter(tid, body.name, body.mandi, body.vehicle, body.capacity_qtl, operator_id, clock.now())
        return {"transporter_id": tid, "name": body.name, "mandi": body.mandi, "vehicle": body.vehicle,
                "capacity_qtl": body.capacity_qtl, "transporter_key": keys.issue("transporter", tid)}

    # ------------------------------------------------------------------ the transporter's own screen

    @app.get("/api/transporter/me")
    def me(request: Request):
        tid, t = registered(request)
        return {"transporter_id": tid, "name": t["name"], "mandi": t["mandi"], "vehicle": t["vehicle"],
                "capacity_qtl": t["capacity_qtl"]}

    @app.get("/api/transporter/jobs")
    def jobs(request: Request):
        tid, t = registered(request)
        books = bookings()
        held = held_blocks(tid, books)
        gone = server.declined(tid)
        out = []
        for b, ss in books.items():
            legs = open_legs(ss, t)
            if legs is None or job_id(b) in gone:
                continue
            if (esc := getattr(app.state, "escrow", None)) and not esc.shows(tid, legs):
                continue  # his listed vehicles' capacity, free dates or posted rate do not fit this job (F6)
            clash = first_clash(block(datetime.fromisoformat(legs[0]["data"]["pickup_at"])), held)
            out.append(job_out(b, legs, tid, status="open", clash=clash))
        out.sort(key=lambda j: j["pickup_at"])
        return {"within_km": C.INVITE_RADIUS_KM, "of": t["mandi"], "block_hours": C.TRANSPORT_JOB_BLOCK_HOURS,
                "simulated_note": SIMULATED_NOTE, "jobs": out}

    @app.get("/api/transporter/schedule")
    def schedule(request: Request):
        tid, _t = registered(request)
        out = [j for b, ss in bookings().items() if (j := schedule_entry(b, ss, tid))]
        out.sort(key=lambda j: j["pickup_at"], reverse=True)
        return {"block_hours": C.TRANSPORT_JOB_BLOCK_HOURS, "jobs": out}

    def not_open() -> HTTPException:
        return HTTPException(404, {"code": "NOT_FOUND", "message": "no open job with this id near you"})

    @app.post("/api/transporter/jobs/{jid}/accept")
    def accept(jid: str, request: Request):
        tid, t = registered(request)
        with lock:
            found = by_job_id().get(jid)
            if found is None:
                raise not_open()
            b, ss = found
            legs = [s for s in ss if live(s)]
            if legs and any(s["transporter_id"] for s in legs):
                raise HTTPException(409, {"code": "TAKEN", "message": "another transporter has this job"
                                          if all(s["transporter_id"] != tid for s in legs) else "you already hold this job"})
            legs = open_legs(ss, t)
            if legs is None:
                raise not_open()
            books = bookings()
            clash = first_clash(block(datetime.fromisoformat(legs[0]["data"]["pickup_at"])), held_blocks(tid, books))
            if clash:
                raise HTTPException(409, {"code": "OVERLAP", "message": f"this job's {C.TRANSPORT_JOB_BLOCK_HOURS} hour "
                                          "block overlaps a job you hold", "clashes_with": clash})
            esc = getattr(app.state, "escrow", None)
            vehicle = esc.before_accept(tid, legs) if esc else None  # a listed vehicle that fits, else as before
            agent.accept_truck(b, {"transporter_id": tid, **t})
            if esc:
                esc.after_accept(b, tid, vehicle, legs)  # with a vehicle: his commitment deposit is held
            entry = schedule_entry(b, bookings()[b], tid)
        return entry

    @app.post("/api/transporter/jobs/{jid}/decline")
    def decline(jid: str, request: Request):
        tid, t = registered(request)
        found = by_job_id().get(jid)
        if found is None or open_legs(found[1], t) is None:
            raise not_open()
        server.decline(tid, jid, clock.now())
        return {"declined": jid}

    @app.post("/api/transporter/jobs/{jid}/cancel")
    def cancel(jid: str, request: Request):
        tid, _t = registered(request)
        with lock:
            found = by_job_id().get(jid)
            if found is None or not any(live(s) and s["transporter_id"] == tid for s in found[1]):
                raise HTTPException(404, {"code": "NOT_FOUND", "message": "no job of yours still to load with this id"})
            esc = getattr(app.state, "escrow", None)
            tell = esc.cancel_plan(found[0], tid) if esc else None  # a late cancel forfeits his deposit
            agent.transporter_cancel(found[0], tid)
            if tell:
                tell()
        return {"cancelled": jid}

    # the held-payments level (levels/escrow) reads the same jobs through these, so a job is defined in one place
    from types import SimpleNamespace

    app.state.transport_api = SimpleNamespace(bookings=bookings, by_job_id=by_job_id, job_id=job_id, job_out=job_out,
                                              schedule_entry=schedule_entry, open_legs=open_legs)

    # ------------------------------------------------------------------ the buyer's won lots

    @app.get("/api/buyer/won")
    def won(request: Request):
        bid_owner, _b = ns.registered_buyer(request)
        out = []
        for cid, _f, at in agent.store.list_cases():
            v = agent.view(cid)
            w = won_lot(v, bid_owner)
            if w is not None:
                out.append((at, w))
        out.sort(key=lambda x: x[0], reverse=True)
        return [w for _at, w in out]

    def deal_paid(v: CaseView) -> bool:
        deal = getattr(app.state, "deal", None)
        return bool(deal is not None and deal.on and deal.locked(v))

    def won_lot(v: CaseView, buyer_id: str) -> dict | None:
        """His view of a lot where the farmer chose his bid: the last such choice on the case file."""
        chose = [e for e in v.events if e.type == "farmer_chose" and e.data.get("action") == "sell"]
        if not chose:
            return None
        last = chose[-1]
        bid = next((r for r in v.ranking if r["bid_id"] == last.data.get("bid_id")), None)
        if bid is None:
            bid = next((e.data for e in v.events if e.type == "bid_received" and e.data.get("bid_id") == last.data["bid_id"]),
                       None)
        if bid is None or bid.get("buyer_id") != buyer_id:
            return None
        after = [e for e in v.events if e.seq > last.seq]
        still = v.chosen is not None and v.chosen.get("bid_id") == last.data["bid_id"]
        funds = next((e for e in after if e.type == "funds_requested"), None)
        got = next((e for e in after if e.type == "funds_received"), None)
        amount = int(funds.data["amount_paise"]) if funds else int(round(bid["price_per_qtl"] * bid["quantity_qtl"] * 100))
        own = bool(bid.get("pickup_by_buyer"))
        truck = v.truck if still else None
        if not still:
            status = "settled" if v.settlement and v.settlement.get("buyer_paid") else "cancelled"
        elif v.state is State.WEIGHING:
            status = "weighing"  # weigh first: harvest day, nothing asked of him until the weight is agreed
        elif v.settlement:
            status = "settled"
        elif v.pickup or (truck or {}).get("picked_up"):
            status = "picked_up"
        elif truck and truck.get("transporter_id"):
            status = "truck_accepted"
        elif truck:
            status = "truck_booked"
        else:
            status = "awaiting_payin"
        transporter = None
        if truck and not own:
            transporter = "registered" if truck.get("transporter_id") else "standby_simulated"
        return {"lot_id": keys.public_lot_id(v.case_id), "crop": v.lot.crop, "quantity_qtl": bid["quantity_qtl"],
                "area": f"near {v.lot.home_mandi}",
                # the farmer chose him: from the confirm onward he is told the village (D1), not once the sale is off
                "village_cluster": v.lot.village_cluster if status != "cancelled" else None,
                "price_per_qtl": bid["price_per_qtl"], "amount_paise": amount,
                "truck": "own" if own else "bele",
                # his own bid's delivery mandi: where his price stands when Bele brings the truck (where-to-sell basis)
                "delivery_mandi": bid.get("mandi"),
                "payin": {"due_at": funds.data.get("due_at") if funds else None, "received": got is not None,
                          "received_at": got.at.isoformat() if got else None, "simulated": True,
                          # deal lock on (levels/deal): he paid it himself through the simulated bank
                          **({"simulated": False, "bank_simulated": True} if deal_paid(v) else {})},
                "delivery": {"status": status, "pickup_at": (truck or {}).get("pickup_at"),
                             "weighed_qtl": (v.pickup or {}).get("weighment_qtl") if still else None,
                             "moisture_pct": (v.pickup or {}).get("moisture_pct") if still else None,
                             "transporter": transporter},
                # the harvest of the lot he was chosen for: the expected date, acres, and the machine booking whoever
                # made it (status, day, who booked); null when there is none or it was cancelled or declined
                "harvest_date": harvest_date(v), "acres": v.lot.acres,
                # today by the server's clock: "in N days" and "was N days ago" are counted from this, not the browser
                "today": clock.now().date().isoformat(),
                "harvest": ({"status": h["status"], "date": h.get("date"), "booked_by": h.get("booked_by")}
                            if (h := v.harvest) and h.get("status") in ("requested", "accepted", "done")
                            and status != "cancelled" else None),
                "state": v.state.value,
                # weigh first: be at the field by arrive_by (or send a man), then type the net weight from the slip
                "weigh": weigh_view(v) if still and v.weighing else None}

    def weigh_view(v: CaseView) -> dict:
        w = v.weighing
        return {"arrive_by": w["arrive_by"], "price_per_qtl": w["price_per_qtl"], "estimated_qtl": w["estimated_qtl"],
                "estimated_gross_paise": w["estimated_gross_paise"], "farmer_here": "farmer" in w["here"],
                "buyer_here": "buyer" in w["here"], "slip": w["slip"], "your_entry": w["entries"].get("buyer"),
                "farmer_entered": "farmer" in w["entries"], "mismatches": w["mismatches"],
                "agreed_qtl": w.get("agreed_qtl")}

    def weighing_lot(lot_id: str, me: str) -> CaseView:
        for cid, _f, _at in agent.store.list_cases():
            if keys.public_lot_id(cid) == lot_id:
                v = agent.view(cid)
                if won_lot(v, me) is None or v.state is not State.WEIGHING:
                    break
                return v
        raise HTTPException(404, {"code": "NOT_FOUND", "message": "no harvest of yours waiting with this lot id"})

    @app.post("/api/buyer/lots/{lot_id}/weigh/here")
    def buyer_here(lot_id: str, request: Request, body: HereIn | None = None):
        """Weigh first: he (or the man he sent) is at the farmer's field. Nothing is cut before this."""
        me, _b = ns.registered_buyer(request)
        with lock:
            v = weighing_lot(lot_id, me)
            body = body or HereIn()
            agent.weigh_here(v.case_id, "buyer", body.rep_name, body.rep_phone)
            v = agent.run(v.case_id)
        return {"ok": True, "weigh": weigh_view(v) if v.weighing else None, "state": v.state.value}

    @app.post("/api/buyer/lots/{lot_id}/weigh/weight")
    def buyer_weight(lot_id: str, body: WeightIn, request: Request):
        """Weigh first: the net weight he reads on the weighbridge slip. When it matches the farmer's, the total is
        fixed (his rate x that weight) and his pay-in falls due; the lorry leaves only once it is in."""
        me, _b = ns.registered_buyer(request)
        with lock:
            v = weighing_lot(lot_id, me)
            try:
                agent.weigh_enter(v.case_id, "buyer", body.net_qtl)
            except ValueError as e:
                raise HTTPException(409, {"code": "NOT_NOW", "message": str(e)})
            v = agent.run(v.case_id)
        return {"ok": True, "state": v.state.value, "weigh": weigh_view(v) if v.weighing else None,
                "amount_paise": int((v.funds or {}).get("amount_paise") or 0) or None}
