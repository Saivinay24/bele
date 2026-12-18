"""The harvest machine owner's screen, and booking a machine for a lot: harvest, sale and truck on one timeline.

A machine owner the Cafe has registered (combine harvester, thresher or maize sheller) posts his base mandi, his rate
per acre and the dates he is free. The lot's own farmer, or a registered buyer whose bid the farmer has chosen for
that lot, books the nearest free machine for the harvest day. The owner accepts, declines, or marks it done. This is a
step of the sale, not a rental product: nearest free machine first and an overlap check, nothing more.

Who may book (decision D7): the lot's farmer key; or the buyer the farmer chose for that lot (then the buyer pays the
machine). Nobody else: not the Cafe, not another buyer, not a transporter, not a demo key. A lot that is loaded, paid,
stopped or in storage gets no new booking, and a lot has at most one live (requested or accepted) booking at a time.

The schedule (D8): one fixed block per booking, [date at HARVEST_DAY_START_HOUR, + HARVEST_JOB_BLOCK_HOURS), checked
with the transporter's overlap check (domain/schedule.py). A request is allowed while the machine is inside his free
dates and the day is not blocked; the owner's accept is what blocks the day, refused with 409 OVERLAP when it overlaps
a booking he has already accepted. A request for a day he has already accepted is refused the same way.

Money (D6): est_hire_rupees = the owner's posted rate x acres, an estimate, paid directly to the owner outside Bele's
settlement. Nothing here touches settle(), the ranking, the slip or anything said to the farmer.

Case events (harvest_requested, harvest_accepted, harvest_declined, harvest_cancelled, harvest_done) go on the lot's
case file under the same lock as a bid; the fold keeps only the latest booking in `harvest` and never moves the state.

Distance (machine base -> farm): geo.farm_to_mandi_km(home mandi, base mandi), the flat FARM_TO_LOCAL_MANDI_KM farm
leg the truck model uses plus the road distance between the two mandis. A machine based at the lot's own mandi is
15 km away, not 0: the farm is not at the mandi. The same figure on the farmer's list, the owner's bookings and the
ordering.

What the owner sees: village cluster, nearest mandi, crop, acres, date, distance and his hire. Never the farmer's
name, phone, the case id, the farmer id, a price, a bid, dues, a lender or the buyer's name. The booking id is random
and opens nothing else.
"""

from __future__ import annotations

import unicodedata
import uuid
from datetime import date as Date
from datetime import datetime, time, timedelta
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from pydantic import BaseModel, Field, field_validator, model_validator

from bele import constants as C
from bele.agent.case import CaseView, State
from bele.domain.schedule import block, first_clash
from bele.geo import MANDIS, farm_to_mandi_km
from bele.repos.machines import MachineStore

KINDS = ("combine_harvester", "thresher", "maize_sheller")
PAYMENT_NOTE = "paid directly to the machine owner; not part of Bele's settlement slip"
DEMO_MACHINE = ("Kaveri Harvesters (demo)", "combine_harvester", "Davangere")
DEMO_MACHINE_RATE = 2500.0  # [demo] the invented demo owner's posted rate per acre; a registered owner posts his own
DEMO_FREE_DAYS = 30
# a lot that is on the truck, paid, stopped or going into storage is past its harvest: no new booking
CLOSED = {State.SETTLING, State.AWAITING_PAYOUT_OK, State.PAID, State.STOPPED, State.STORE_ARRANGING,
          State.AWAITING_LOAN_PAYOUT_OK, State.STORED}
LIVE = ("requested", "accepted")
SHOWN = ("requested", "accepted", "done")  # a lot's current booking, shown on its list instead of the Book action
HOLDS_DAY = ("accepted", "done")  # bookings the owner has accepted: they block his day


def _text(v: str) -> str:
    # a name in an Indian script carries vowel signs and viramas, which are marks (Mn, Mc), not letters: isalnum()
    # alone refused every Kannada, Telugu or Hindi name
    if not all(ch.isalnum() or unicodedata.category(ch) in ("Mn", "Mc") or ch in " .,'()&-\u200c\u200d" for ch in v):
        raise ValueError("letters, numbers, spaces and . , ' ( ) & - only")
    return v.strip()


class MachineIn(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    kind: str
    mandi: str
    village: str | None = Field(default=None, min_length=1, max_length=60)
    rate_rupees_per_acre: float = Field(gt=0, le=50000)
    free_from: Date
    free_to: Date

    _t = field_validator("name", "village")(classmethod(lambda cls, v: v if v is None else _text(v)))

    @field_validator("kind")
    @classmethod
    def _kind(cls, v: str) -> str:
        if v not in KINDS:
            raise ValueError(f"kind must be one of {', '.join(KINDS)}")
        return v

    @field_validator("mandi")
    @classmethod
    def _mandi(cls, v: str) -> str:
        if v not in MANDIS:
            raise ValueError("unknown mandi")
        return v

    @model_validator(mode="after")
    def _dates(self):
        if self.free_to < self.free_from:
            raise ValueError("free_to is before free_from")
        return self


class MachineUpdateIn(BaseModel):
    free_from: Date | None = None
    free_to: Date | None = None
    rate_rupees_per_acre: float | None = Field(default=None, gt=0, le=50000)


class BookingIn(BaseModel):
    lot: str = Field(min_length=1, max_length=80)
    machine_id: str = Field(min_length=1, max_length=40)
    date: Date
    acres: float = Field(gt=0, le=500)


def day_block(d: str | Date) -> tuple[datetime, datetime]:
    """The fixed block a booking holds the machine: [d at HARVEST_DAY_START_HOUR, + HARVEST_JOB_BLOCK_HOURS)."""
    d = Date.fromisoformat(d) if isinstance(d, str) else d
    return block(datetime.combine(d, time(C.HARVEST_DAY_START_HOUR)), C.HARVEST_JOB_BLOCK_HOURS)


def iso_date(s: str | None) -> Date | None:
    """A lot's ready_date when it is an ISO date (it is free text as the farmer said it); else None."""
    try:
        return Date.fromisoformat(s) if s else None
    except ValueError:
        return None


def est_hire(rate: float, acres: float | None) -> float | None:
    return None if acres is None else round(rate * acres, 2)


def mount_machines(app: FastAPI, ns: Any):
    """Wire the machine owner's and the harvest booking endpoints. Returns the demo-session helper."""
    agent, keys, clock, lock, need = ns.agent, ns.keys, ns.clock, ns.lock, ns.need
    store = MachineStore(agent.store.engine)

    def today() -> Date:
        return clock.now().date()

    def err(status: int, code: str, message: str, **extra) -> HTTPException:
        return HTTPException(status, {"code": code, "message": message, **extra})

    def registered(request: Request) -> tuple[str, dict]:
        _, mid = need(request, "machine")
        m = store.get(mid)
        if m is None:
            raise err(403, "FORBIDDEN", "machine not registered")
        return mid, m

    def machine_out(m: dict) -> dict:
        return {"machine_id": m["machine_id"], "name": m["name"], "kind": m["kind"], "mandi": m["mandi"],
                "village": m["village"], "rate_rupees_per_acre": m["rate_rupees_per_acre"],
                "free_from": m["free_from"], "free_to": m["free_to"]}

    def held(machine_id: str, but: str | None = None) -> list[tuple[str, tuple[datetime, datetime]]]:
        """The days this owner has accepted: one block each, in date order."""
        rows = [b for b in store.bookings_of_machine(machine_id) if b["status"] in HOLDS_DAY and b["booking_id"] != but]
        return sorted(((b["booking_id"], day_block(b["date"])) for b in rows), key=lambda h: h[1][0])

    def in_window(m: dict, d: Date) -> bool:
        return Date.fromisoformat(m["free_from"]) <= d <= Date.fromisoformat(m["free_to"])

    def booking_out(b: dict, m: dict, v: CaseView, *, clash: str | None = None) -> dict:
        start, end = day_block(b["date"])
        ready = iso_date(v.lot.ready_date)
        return {"booking_id": b["booking_id"], "machine": {"name": m["name"], "kind": m["kind"], "near": m["mandi"]},
                "status": b["status"], "date": b["date"], "starts_at": start.isoformat(), "ends_at": end.isoformat(),
                "acres": b["acres"], "crop": v.lot.crop,
                "pickup": {"village_cluster": v.lot.village_cluster, "near": v.lot.home_mandi},
                "distance_km": round(farm_to_mandi_km(v.lot.home_mandi, m["mandi"]), 1),
                "rate_rupees_per_acre": b["rate_rupees_per_acre"],
                "est_hire_rupees": est_hire(b["rate_rupees_per_acre"], b["acres"]),
                "booked_by": b["booked_by"], "paid_by": b["booked_by"], "payment_note": PAYMENT_NOTE,
                # the lot's own expected harvest date, when the farmer gave one as a date: a different day is allowed
                "matches_ready_date": None if ready is None else ready.isoformat() == b["date"],
                "clashes_with": clash}

    def event_data(b: dict, m: dict) -> dict:
        start, end = day_block(b["date"])
        return {"booking_id": b["booking_id"], "date": b["date"], "starts_at": start.isoformat(),
                "ends_at": end.isoformat(), "machine": {"name": m["name"], "kind": m["kind"], "near": m["mandi"]},
                "acres": b["acres"], "rate_rupees_per_acre": b["rate_rupees_per_acre"],
                "est_hire_rupees": est_hire(b["rate_rupees_per_acre"], b["acres"]), "booked_by": b["booked_by"],
                "paid_by": b["booked_by"]}

    def emit(cid: str, typ: str, actor: str, data: dict) -> None:
        # the same way place_bid puts a bid on the case file; the caller holds the lock
        agent._emit(agent.view(cid), (typ, actor, data, False))

    # ------------------------------------------------------------------ who is asking for which lot

    def lot_of(request: Request, lot: str) -> tuple[str, str, CaseView]:
        """(booked_by, the caller's key subject, the lot) for the lot's own farmer or the buyer he chose."""
        role, subject = need(request, "farmer", "buyer")
        if role == "farmer":
            if lot not in (subject, keys.public_lot_id(subject)):
                raise err(403, "FORBIDDEN", "a farmer key opens only its own lot")
            return "farmer", subject, agent.view(subject)
        buyer_id, _b = ns.registered_buyer(request)
        cid = next((c for c, _f, _at in agent.store.list_cases() if keys.public_lot_id(c) == lot), None)
        if cid is None:
            raise err(404, "NOT_FOUND", "no such lot")
        v = agent.view(cid)
        if not chose(v, buyer_id):
            raise err(403, "FORBIDDEN", "only the buyer the farmer has chosen for this lot can book its harvest")
        return "buyer", buyer_id, v

    def chose(v: CaseView, buyer_id: str) -> bool:
        """The farmer has confirmed this buyer's bid for this lot, and that choice still stands."""
        c = v.chosen or {}
        if c.get("action") != "sell":
            return False
        bid = next((r for r in v.ranking if r.get("bid_id") == c.get("bid_id")), None) \
            or next((e.data for e in v.events if e.type == "bid_received" and e.data.get("bid_id") == c.get("bid_id")), None)
        return bid is not None and bid.get("buyer_id") == buyer_id

    # ------------------------------------------------------------------ the Cafe onboards a machine owner

    @app.post("/api/operator/machines")
    def register_machine(body: MachineIn, request: Request):
        _, operator_id = need(request, "operator")
        if store.by_name(body.name):
            raise ValueError("a machine with this name is already registered")
        mid = "M" + uuid.uuid4().hex[:7].upper()
        store.add(mid, body.name, body.kind, body.mandi, body.village, body.rate_rupees_per_acre,
                  body.free_from.isoformat(), body.free_to.isoformat(), operator_id, clock.now())
        return {**machine_out(store.get(mid)), "machine_key": keys.issue("machine", mid)}

    # ------------------------------------------------------------------ the owner's own screen

    @app.get("/api/machine/me")
    def me(request: Request):
        _mid, m = registered(request)
        return machine_out(m)

    @app.post("/api/machine/me")
    def update_me(body: MachineUpdateIn, request: Request):
        mid, m = registered(request)
        new = {k: (x.isoformat() if isinstance(x, Date) else x) for k, x in body.model_dump().items() if x is not None}
        if not new:
            raise ValueError("send free_from, free_to or rate_rupees_per_acre")
        merged = {**m, **new}
        if Date.fromisoformat(merged["free_to"]) < Date.fromisoformat(merged["free_from"]):
            raise err(422, "INVALID_INPUT", "free_to: is before free_from")
        store.update(mid, **new)
        return machine_out(store.get(mid))

    @app.get("/api/machine/bookings")
    def bookings(request: Request):
        mid, m = registered(request)
        hs = held(mid)
        out = []
        for b in store.bookings_of_machine(mid):
            clash = first_clash(day_block(b["date"]), hs) if b["status"] == "requested" else None
            out.append(booking_out(b, m, agent.view(b["case_id"]), clash=clash))
        return {"block_hours": C.HARVEST_JOB_BLOCK_HOURS, "bookings": out}

    def his(mid: str, booking_id: str) -> dict:
        b = store.booking(booking_id)
        if b is None or b["machine_id"] != mid:
            raise err(404, "NOT_FOUND", "no booking for your machine with this id")
        return b

    def bad_status(b: dict, want: str) -> HTTPException:
        return err(409, "BAD_STATUS", f"this booking is {b['status']}; only a {want} booking can be changed so")

    @app.post("/api/machine/bookings/{booking_id}/accept")
    def accept(booking_id: str, request: Request):
        mid, m = registered(request)
        with lock:
            b = his(mid, booking_id)
            if b["status"] != "requested":
                raise bad_status(b, "requested")
            if Date.fromisoformat(b["date"]) < today():
                raise err(409, "DATE_PASSED", "the harvest day of this request has passed")
            clash = first_clash(day_block(b["date"]), held(mid, but=booking_id))
            if clash:
                raise err(409, "OVERLAP", f"this day's {C.HARVEST_JOB_BLOCK_HOURS} hour block overlaps a booking you "
                          "have accepted", clashes_with=clash)
            store.set_status(booking_id, "accepted", clock.now())
            emit(b["case_id"], "harvest_accepted", f"machine:{mid}", {"booking_id": booking_id})
            b = store.booking(booking_id)
        return booking_out(b, m, agent.view(b["case_id"]))

    def owner_move(booking_id: str, request: Request, want: str, status: str, typ: str) -> dict:
        mid, m = registered(request)
        with lock:
            b = his(mid, booking_id)
            if b["status"] != want:
                raise bad_status(b, want)
            store.set_status(booking_id, status, clock.now())
            emit(b["case_id"], typ, f"machine:{mid}", {"booking_id": booking_id})
            b = store.booking(booking_id)
        return booking_out(b, m, agent.view(b["case_id"]))

    @app.post("/api/machine/bookings/{booking_id}/decline")
    def decline(booking_id: str, request: Request):
        return owner_move(booking_id, request, "requested", "declined", "harvest_declined")

    @app.post("/api/machine/bookings/{booking_id}/done")
    def done(booking_id: str, request: Request):
        return owner_move(booking_id, request, "accepted", "done", "harvest_done")

    # ------------------------------------------------------------------ the farmer (or his chosen buyer) books

    def current_booking(v: CaseView) -> dict | None:
        """The lot's latest requested, accepted or done booking, whoever made it, in the Booking shape; else None.
        Shown to the lot's farmer and to the buyer he chose (the only two keys lot_of lets through)."""
        b = next((x for x in reversed(store.bookings_of_case(v.case_id)) if x["status"] in SHOWN), None)
        m = store.get(b["machine_id"]) if b else None
        return booking_out(b, m, v) if b and m else None

    @app.get("/api/harvest/machines")
    def machines_for(lot: str, request: Request, date: Date | None = None, acres: float | None = None):
        _by, _sub, v = lot_of(request, lot)
        if acres is not None and not 0 < acres <= 500:
            raise err(422, "INVALID_INPUT", "acres: more than 0 and at most 500")
        acres = acres if acres is not None else getattr(v.lot, "acres", None)
        d = date or iso_date(v.lot.ready_date)
        booking = current_booking(v)
        if d is None:
            return {"harvest_date": None, "acres": acres, "machines": [], "booking": booking,
                    "today": today().isoformat(),
                    "note": "give the harvest date (date=YYYY-MM-DD) to see the machines free on it"}
        out = []
        for m in store.all():
            if not in_window(m, d) or first_clash(day_block(d), held(m["machine_id"])):
                continue
            out.append({"machine_id": m["machine_id"], "name": m["name"], "kind": m["kind"], "near": m["mandi"],
                        "distance_km": round(farm_to_mandi_km(v.lot.home_mandi, m["mandi"]), 1),
                        "rate_rupees_per_acre": m["rate_rupees_per_acre"],
                        "est_hire_rupees": est_hire(m["rate_rupees_per_acre"], acres), "free_on_date": True})
        out.sort(key=lambda x: (x["distance_km"], x["name"]))
        return {"harvest_date": d.isoformat(), "acres": acres, "machines": out, "booking": booking,
                "today": today().isoformat()}

    @app.post("/api/harvest/bookings")
    def book(body: BookingIn, request: Request):
        booked_by, subject, v = lot_of(request, body.lot)
        with lock:
            v = agent.view(v.case_id)
            if v.state in CLOSED or v.pickup is not None:
                raise err(409, "LOT_CLOSED", "this lot is past its harvest (loaded, paid, stopped or stored)")
            if body.date < today():
                raise err(422, "INVALID_INPUT", "date: the harvest day cannot be in the past")
            m = store.get(body.machine_id)
            if m is None:
                raise err(404, "NOT_FOUND", "no such machine")
            if any(b["status"] in LIVE for b in store.bookings_of_case(v.case_id)):
                raise err(409, "ALREADY_BOOKED", "this lot already has a machine requested or booked; cancel it first")
            if not in_window(m, body.date):
                raise err(422, "OUTSIDE_FREE_DATES", f"this machine is free from {m['free_from']} to {m['free_to']}")
            clash = first_clash(day_block(body.date), held(m["machine_id"]))
            if clash:
                raise err(409, "OVERLAP", "this machine is already booked for that day", clashes_with=clash)
            booking_id = "H" + uuid.uuid4().hex[:10].upper()
            store.add_booking(booking_id, m["machine_id"], v.case_id, body.date.isoformat(), body.acres,
                              m["rate_rupees_per_acre"], booked_by, subject, clock.now())
            b = store.booking(booking_id)
            emit(v.case_id, "harvest_requested", "farmer" if booked_by == "farmer" else f"buyer:{subject}",
                 event_data(b, m))
        return booking_out(b, m, agent.view(v.case_id))

    @app.post("/api/harvest/bookings/{booking_id}/cancel")
    def cancel(booking_id: str, request: Request):
        role, subject = need(request, "farmer", "buyer")
        if role == "buyer":
            subject, _b = ns.registered_buyer(request)
        with lock:
            b = store.booking(booking_id)
            if b is None or (b["booked_by"], b["booker"]) != (role, subject):
                raise err(404, "NOT_FOUND", "no booking of yours with this id")
            if b["status"] not in LIVE:
                raise err(409, "BAD_STATUS", f"this booking is {b['status']}; only a requested or accepted one can be "
                          "cancelled")
            store.set_status(booking_id, "cancelled", clock.now())
            emit(b["case_id"], "harvest_cancelled", "farmer" if role == "farmer" else f"buyer:{subject}",
                 {"booking_id": booking_id})
        return {"cancelled": booking_id}

    # ------------------------------------------------------------------ the stage demo's machine owner

    def demo_machine(operator_id: str) -> dict:
        """A demo combine harvester at Davangere, free for the next 30 days from its first call. Invented."""
        m = store.by_name(DEMO_MACHINE[0])
        if m is None:
            store.add("MDEMO001", *DEMO_MACHINE, None, DEMO_MACHINE_RATE, today().isoformat(),
                      (today() + timedelta(days=DEMO_FREE_DAYS)).isoformat(), operator_id, clock.now())
            m = store.get("MDEMO001")
        return {"machine_key": keys.issue("machine", m["machine_id"]),
                "machine": {"name": m["name"], "kind": m["kind"], "mandi": m["mandi"]}}

    return demo_machine
