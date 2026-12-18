"""L4b: transport inside the sale, with held payments (docs/levels/ESCROW.md).

What this level adds to the truck the sale already books:
  * vehicles, by form or by voice (a draft read back, then his confirm); his posted rate only filters the jobs he is
    shown (F6), the hire is always the figure the job states;
  * a double-entry ledger beside the settlement slip (F5): the freight is carved out of the buyer's pay-in at booking,
    so every job shows "money secured"; a transporter with a listed vehicle puts up a commitment deposit when he
    accepts (his deposit wallet is SIMULATED);
  * proof at pickup (photo with location, weighbridge slip id, the sample seal) and at drop (photo with location and
    the buyer's confirm); his hire and his deposit are released only on drop proof;
  * no-show: no pickup proof by the slot plus the grace period, or the demo control. His deposit goes to the affected
    farmer and buyer by a stated rule, his reliability score drops, and the lot is rebooked through the existing
    rebook path;
  * the buyer's late cancellation: when a registered transporter had accepted, the transporter keeps a stated part of
    the freight advance and the buyer is refunded his pay-in less that charge;
  * return loads: a plain list of paid jobs that start near where he dropped, later.

Nothing here edits a slip figure or settle(). The harness registers no transporter and lists no vehicle, so none of
this runs there. The language model only turns a vehicle description into a draft; code checks every figure.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta
from typing import Any

from fastapi import (  # module level: postponed annotations
    File,
    Form,
    HTTPException,
    Request,
    UploadFile,
)
from pydantic import BaseModel, Field
from sqlalchemy import text

from bele import constants as C
from bele.agent.case import CaseView, State, line_payload
from bele.api.transport import live
from bele.geo import road_km
from bele.lang import en_messages
from bele.lang import get as get_lang
from bele.levels.escrow import ledger as L
from bele.levels.escrow import params as P
from bele.levels.escrow import proof as PF
from bele.levels.escrow import vehicles as VH
from bele.levels.escrow.store import EscrowStore

GETS = {
    "transporter": {"/api/transporter/vehicles", "/api/transporter/ledger", "/api/transporter/return-loads"},
    "buyer": {"/api/escrow/buyer"},
    "farmer": {"/api/escrow/case/{cid}"},
    "operator": {"/api/escrow/summary"},
}

SIMULATED = ("Simulated: no money moves. The ledger is a record beside the settlement slip; the buyer's pay-in, the "
             "settlement account and the transporter's deposit wallet are simulated. In production holding funds needs "
             "a licensed payment partner.")


class DraftIn(BaseModel):
    text: str = Field(min_length=3, max_length=500)
    lang: str = "kn"


class ConfirmIn(BaseModel):
    """Fields he fills or corrects on the read-back before he confirms. Anything left out keeps the draft's value."""
    kind: str | None = None
    capacity_qtl: float | None = None
    mandi: str | None = None
    rate_per_km_rupees: float | None = None
    min_fare_rupees: float | None = None
    free_from: date | None = None
    free_to: date | None = None


class NoShowIn(BaseModel):
    job_id: str = Field(min_length=3, max_length=20)


def _err(status: int, code: str, message: str, **extra) -> HTTPException:
    return HTTPException(status, {"code": code, "message": message, **extra})


class Escrow:
    """The level's service: the hooks api/transport.py and the agent call, and the ledger sync."""

    def __init__(self, ctx: Any, app: Any) -> None:
        self.ctx, self.app = ctx, app
        self.agent, self.clock, self.lock = ctx.agent, ctx.clock, ctx.lock
        self.store = EscrowStore(ctx.agent.store.engine)
        self.proof_dir = ctx.data / "proof"
        self._memo: tuple[tuple, list[L.Entry]] | None = None
        self.conflicts = 0

    # ------------------------------------------------------------------ the ledger

    def _version(self) -> tuple:
        with self.agent.store.engine.connect() as c:
            n = [c.execute(text(f"SELECT COUNT(*) FROM {t}")).scalar() for t in
                 ("events", "escrow_jobs", "escrow_proofs", "escrow_drop_confirms")]
            flags = c.execute(text("SELECT COALESCE(SUM(no_show_flag), 0) FROM escrow_jobs")).scalar()
        return (*n, flags)

    def computed(self) -> list[L.Entry]:
        views = [self.agent.view(cid) for cid, _f, _at in self.agent.store.list_cases()]
        return L.compute(views, self.store.jobs(), self.store.drops())

    def sync(self) -> list[L.Entry]:
        """Write any entry not written yet, and return the ledger as stored. Cached on the database's version."""
        key = self._version()
        if self._memo and self._memo[0] == key:
            return self._memo[1]
        res = self.store.post(self.computed(), self.clock.now())
        self.conflicts += res["conflicts"]
        entries = self.store.entries()
        self._memo = (key, entries)
        return entries

    def _tapi(self):
        return self.app.state.transport_api

    # ------------------------------------------------------------------ vehicles and the jobs he is shown

    def vehicles(self, tid: str) -> list[dict]:
        return self.store.vehicles(tid)

    @staticmethod
    def fits(veh: dict, legs: list[dict]) -> bool:
        """Capacity, free dates, base near the pickup, and his posted rate at or below the job's stated hire."""
        load = sum(float(s["data"].get("load_qtl") or 0) for s in legs)
        pickup = datetime.fromisoformat(legs[0]["data"]["pickup_at"]).date()
        hire = sum(int(s["data"].get("transport_paise", 0)) for s in legs)
        km = max(float(s["data"].get("distance_km") or 0) for s in legs)
        ask = max(int(veh["min_fare_paise"]), int(round(veh["rate_per_km_paise"] * km)))
        return load <= veh["capacity_qtl"] and veh["free_from"] <= pickup <= veh["free_to"] \
            and all(road_km(veh["mandi"], s["case"].lot.home_mandi) <= C.INVITE_RADIUS_KM for s in legs) and ask <= hire

    def shows(self, tid: str, legs: list[dict]) -> bool:
        vs = self.vehicles(tid)
        return not vs or any(self.fits(v, legs) for v in vs)

    def score(self, tid: str) -> dict:
        """Reliability from his deposit jobs' outcomes, by the stated rule in params.py."""
        entries = self.sync()
        jobs = [j for j in self.store.jobs().values() if j.transporter_id == tid]
        by = {"no_show": 0, "late_cancel": 0, "early_cancel": 0, "delivered": 0}
        for j in jobs:
            kinds = {e.group.rsplit(":", 1)[-1] for e in entries if e.booking_id == j.booking_id and e.group
                     and e.group.startswith(f"{j.booking_id}:deposit:")}
            for k in kinds:
                if k in by:
                    by[k] += 1
        s = P.SCORE_START + P.SCORE_NO_SHOW * (by["no_show"] + by["late_cancel"]) \
            + P.SCORE_EARLY_CANCEL * by["early_cancel"] + P.SCORE_DELIVERED * by["delivered"]
        return {"score": max(0, min(P.SCORE_START, s)), "of": P.SCORE_START, "min_to_accept": P.SCORE_MIN_TO_ACCEPT,
                "counts": by, "rule": "start 100; no-show or late cancel -25; early cancel -5; delivered +5; "
                "0 to 100 (assumed, levels/escrow/params.py)"}

    def before_accept(self, tid: str, legs: list[dict]) -> dict | None:
        """Called by api/transport.py before his accept. No listed vehicle: None (as before, no deposit). With
        vehicles: the first one that fits, or a refusal; and a score below the floor is refused."""
        vs = self.vehicles(tid)
        if not vs:
            return None
        sc = self.score(tid)
        if sc["score"] < P.SCORE_MIN_TO_ACCEPT:
            raise _err(409, "LOW_SCORE", f"your reliability score is {sc['score']}; the JanAI Cafe has to review it "
                                         f"before you accept another job", score=sc["score"])
        v = next((v for v in vs if self.fits(v, legs)), None)
        if v is None:
            raise _err(409, "NO_VEHICLE", "none of your vehicles fits this job (capacity, free dates, base, or your "
                                          "posted rate is above the job's hire)")
        return v

    def after_accept(self, booking_id: str, tid: str, vehicle: dict | None, legs: list[dict]) -> None:
        if vehicle is None:
            return
        hire = sum(int(s["data"].get("transport_paise", 0)) for s in legs)
        self.store.add_job(L.Job(booking_id, tid, vehicle["vehicle_id"], L.deposit_for(hire), self.clock.now(),
                                 datetime.fromisoformat(legs[0]["data"]["pickup_at"])))
        self.sync()

    def job_money(self, booking_id: str, legs: list[dict], tid: str) -> dict:
        """What his job screen shows about the money: secured from the moment the freight hold exists."""
        entries = [e for e in self.sync() if e.booking_id == booking_id]
        cids = {s["case"].case_id for s in legs}
        bal = L.balances(entries)
        secured = sum(a for acct, a in bal.items() if acct.startswith("freight_hold:") and acct.split(":")[2] in cids
                      and a > 0)
        row = self.store.job_row(booking_id)
        mine = row is not None and row["transporter_id"] == tid
        released = sum(e.amount for e in entries if e.dst == f"transporter:{tid}")
        dep = None
        if mine:
            kinds = {e.kind for e in entries if e.release_of == f"deposit_hold:{booking_id}"}
            dep = "forfeited" if "deposit_forfeit" in kinds else "returned" if kinds else "held"
        waiting = None
        if mine and dep == "held":
            picked = any(s["picked"] for s in legs)
            if not picked and not self.store.proofs(booking_id, "pickup"):
                waiting = "pickup_proof"
            elif picked and not self.store.proofs(booking_id, "drop"):
                waiting = "drop_proof"
            elif picked:
                waiting = "buyer_confirm"
        would = None
        if row is None and self.vehicles(tid):
            would = L.deposit_for(sum(int(s["data"].get("transport_paise", 0)) for s in legs))
        return {"money_secured": secured > 0, "secured_paise": secured, "held_payments": mine,
                "deposit_paise": row["deposit_paise"] if mine else would, "deposit": dep,
                "hire_released_paise": released, "waiting_for": waiting, "simulated": True}

    # ------------------------------------------------------------------ no-show, late cancel, buyer cancel

    def _tell(self, views: list[CaseView], deposit: int, key: str, when: datetime) -> None:
        parts = L.forfeit_split(deposit, [(o.case_id, float(o.truck.get("load_qtl") or 0), L._buyer_at(o, when))
                                          for o in views])
        for cid, farmer_paise, _b, _bp in parts:
            v = self.agent.view(cid)
            rupees = f"{farmer_paise / 100:,.0f}"
            text_ = get_lang(v.lang).messages[key].format(amount=rupees)
            en = en_messages()[key].format(amount=rupees)
            self.agent._emit(v, ("said", "agent", line_payload(v.lang, text_, en, escrow="deposit_compensation")))

    def gate(self, v: CaseView) -> Any:
        """The agent's hook in _on_sell_arranging, for a truck a registered transporter holds. None: as before;
        "wait": his pickup proof is not in yet and the grace period is still running; a view: the no-show ran."""
        b = v.truck["booking_id"]
        row = self.store.job_row(b)
        if row is None or row["transporter_id"] != v.truck.get("transporter_id"):
            return None  # no listed vehicle, no deposit: exactly as before
        now, at = self.clock.now(), datetime.fromisoformat(v.truck["pickup_at"])
        has_proof = bool(self.store.proofs(b, "pickup"))
        if row["no_show_flag"] or (not has_proof and now >= at + timedelta(minutes=P.NO_SHOW_GRACE_MIN)):
            lots = self.agent.on_booking(b)
            st = {"ok": False, "reason": "the registered transporter did not come (no pickup proof by the slot plus "
                  f"{P.NO_SHOW_GRACE_MIN} minutes)", "booking_id": b, "no_show": True,
                  "demo_triggered": bool(row["no_show_flag"])}
            self.agent._cancel_booking(b, st, "system:escrow", False, first=v.case_id)
            self._tell(lots, int(row["deposit_paise"]), "truck_escrow_no_show", now)
            return self.agent.view(v.case_id)
        if now < at or has_proof:
            return None
        return "wait"

    def cancel_plan(self, booking_id: str, tid: str):
        """Before his cancel: if it is late (deposit forfeited), return what tells each farmer his part."""
        row = self.store.job_row(booking_id)
        if row is None or row["transporter_id"] != tid:
            return None
        now = self.clock.now()
        if now < datetime.fromisoformat(row["pickup_at"]) - timedelta(hours=P.TRANSPORTER_LATE_CANCEL_HOURS):
            return None
        lots = self.agent.on_booking(booking_id)
        return lambda: self._tell(lots, int(row["deposit_paise"]), "truck_escrow_late_cancel", now)


def mount(app: Any, ctx: Any) -> None:
    esc = Escrow(ctx, app)
    app.state.escrow = esc
    ctx.agent.truck_gate = esc.gate
    # prototype only (BELE_STAND_IN=1, set by the seeded entry point): one person can drive a whole transport job in a
    # few minutes. His pickup proof is taken any time after he accepts and loads the lot at once (the slot is days
    # ahead on the sample loads), and a SAMPLE buyer's "delivered" is written by the prototype when his drop proof is in.
    import json as _json
    import os as _os

    fast = bool(getattr(ctx, "demo_on", False)) and _os.environ.get("BELE_STAND_IN") == "1"
    if fast:
        ctx.agent.loads_on_proof = lambda v: bool(v.truck and v.truck.get("transporter_id")
                                                  and esc.store.proofs(v.truck["booking_id"], "pickup"))

        def sample_buyer_confirms() -> None:
            try:
                sample = set(_json.loads(ctx.server.get("seed_buyers") or "[]"))
            except Exception:  # noqa: BLE001
                return
            drops = esc.store.drops()
            for cid, _f, _at in ctx.agent.store.list_cases():
                v = ctx.agent.view(cid)
                if not v.truck or not v.truck.get("picked_up") or not v.chosen:
                    continue
                b = v.truck["booking_id"]
                bid = next((r for r in v.ranking if r["bid_id"] == v.chosen.get("bid_id")), None)
                if bid is None or bid["buyer_id"] not in sample or esc.store.job_row(b) is None:
                    continue
                if esc.store.proofs(b, "drop") and not drops.get(b, L.Drop()).confirmed.get(cid):
                    esc.store.confirm_drop(b, cid, bid["buyer_id"], ctx.clock.now())
                    esc.sync()

        app.state.stand_ins = [*getattr(app.state, "stand_ins", []), sample_buyer_confirms]
    need, keys, server, clock, lock, agent = ctx.need, ctx.keys, ctx.server, ctx.clock, ctx.lock, ctx.agent

    def registered(request: Request) -> tuple[str, dict]:
        _, tid = need(request, "transporter")
        t = server.transporter(tid)
        if t is None:
            raise _err(403, "FORBIDDEN", "transporter not registered")
        return tid, t

    def vehicle_out(v: dict) -> dict:
        return {"vehicle_id": v["vehicle_id"], "kind": v["kind"], "capacity_qtl": v["capacity_qtl"],
                "mandi": v["mandi"], "rate_per_km_paise": v["rate_per_km_paise"], "min_fare_paise": v["min_fare_paise"],
                "free_from": str(v["free_from"]), "free_to": str(v["free_to"]), "source": v["source"],
                "note": "your rate only filters the jobs you are shown; the hire is the figure each job states"}

    def add_vehicle(tid: str, body: VH.VehicleIn, source: str) -> dict:
        vid = "K" + uuid.uuid4().hex[:7].upper()
        esc.store.add_vehicle(vid, tid, body.stored(), source, clock.now())
        return vehicle_out(next(v for v in esc.vehicles(tid) if v["vehicle_id"] == vid))

    # ------------------------------------------------------------------ vehicles: form

    @app.post("/api/transporter/vehicles")
    def vehicle_form(body: VH.VehicleIn, request: Request):
        tid, _t = registered(request)
        return add_vehicle(tid, body, "form")

    @app.get("/api/transporter/vehicles")
    def vehicle_list(request: Request):
        tid, _t = registered(request)
        return {"vehicles": [vehicle_out(v) for v in esc.vehicles(tid)], "kinds": list(P.VEHICLE_KINDS)}

    # ------------------------------------------------------------------ vehicles: voice or text, read back, confirm

    def readback(draft: dict, lang: str) -> dict:
        if VH.missing(draft):
            key, kw = "truck_escrow_vehicle_missing", {}
        else:
            key = "truck_escrow_vehicle_readback"
            kw = {"kind": draft["kind"], "cap": f"{float(draft['capacity_qtl']):g}", "mandi": draft["mandi"],
                  "rate": f"{float(draft['rate_per_km_rupees']):g}", "fare": f"{float(draft['min_fare_rupees']):,.2f}".rstrip("0").rstrip("."),
                  "start": str(draft["free_from"]), "end": str(draft["free_to"])}
        return {"text": get_lang(lang).messages[key].format(**kw), "en": en_messages()[key].format(**kw), "lang": lang}

    def make_draft(tid: str, data: dict, words: str, lang: str, label: dict, source: str) -> dict:
        digits = words.translate(get_lang(lang).digit_table) if lang in ("kn", "te", "hi") else words
        checked, dropped = VH.check_against_words({k: data.get(k) for k in VH.FIELDS}, digits)
        checked, too_big = VH.out_of_range(checked)
        checked = {k: (str(x) if isinstance(x, date) else x) for k, x in checked.items()}
        did = "D" + uuid.uuid4().hex[:9].upper()
        esc.store.add_draft(did, tid, {"draft": checked, "lang": lang, "source": source}, label["mode"], clock.now())
        return {"draft_id": did, "draft": checked, "missing": VH.missing(checked), "not_in_your_words": dropped,
                "out_of_range": too_big, "read_back": readback(checked, lang), **label}

    @app.post("/api/transporter/vehicles/draft")
    def vehicle_draft(body: DraftIn, request: Request):
        tid, _t = registered(request)
        get_lang(body.lang)
        res = ctx.ai.ask_json("escrow", "vehicle_draft", VH.prompt(clock.now().date()) + "\n\nHe said: " + body.text,
                              VH.SCHEMA)
        data = res.data if res.live else VH.parse_text(body.text, clock.now().date())
        return make_draft(tid, data, body.text, body.lang, res.label(), "voice_text")

    @app.post("/api/transporter/vehicles/draft/audio")
    async def vehicle_draft_audio(request: Request, audio: UploadFile = File(...), lang: str = Form("kn")):
        tid, _t = registered(request)
        get_lang(lang)
        blob = await audio.read()
        if not blob or len(blob) > 2_000_000:
            raise ValueError("the recording is empty or longer than this prototype accepts (2 MB)")
        res = ctx.ai.ask_json("escrow", "vehicle_draft", VH.prompt(clock.now().date()), VH.SCHEMA,
                              audio=(blob, audio.content_type or "audio/webm"))
        if not res.live:
            return {"draft_id": None, "draft": None, "missing": list(VH.FIELDS), "not_in_your_words": [],
                    "out_of_range": [], "read_back": readback({}, lang), **res.label(),
                    "hint": "with no AI key a recording cannot be heard here: type it, or use the form"}
        return make_draft(tid, res.data, str(res.data.get("transcript") or ""), lang, res.label(), "voice_audio")

    @app.post("/api/transporter/vehicles/draft/{draft_id}/confirm")
    def vehicle_confirm(draft_id: str, body: ConfirmIn, request: Request):
        tid, _t = registered(request)
        d = esc.store.draft(draft_id, tid)
        if d is None:
            raise _err(404, "NOT_FOUND", "no draft of yours with this id")
        if d["vehicle_id"]:
            raise _err(409, "ALREADY_CONFIRMED", "this draft is already a vehicle", vehicle_id=d["vehicle_id"])
        merged = {**d["data"]["draft"], **{k: v for k, v in body.model_dump().items() if v is not None}}
        left = VH.missing(merged)
        if left:
            raise _err(422, "INCOMPLETE", "fill in what is missing before you confirm", missing=left)
        v = add_vehicle(tid, VH.VehicleIn(**merged), d["data"]["source"])
        esc.store.use_draft(draft_id, v["vehicle_id"])
        lang = d["data"]["lang"]
        key = "truck_escrow_vehicle_saved"
        return {**v, "said": {"text": get_lang(lang).messages[key], "en": en_messages()[key], "lang": lang}}

    # ------------------------------------------------------------------ proof at pickup and at drop

    def his_job(jid: str, tid: str) -> tuple[str, list[dict]]:
        found = esc._tapi().by_job_id().get(jid)
        if found is None:
            raise _err(404, "NOT_FOUND", "no job of yours with this id")
        b, ss = found
        mine = [s for s in ss if s["transporter_id"] == tid and (s["end"] is None)]
        row = esc.store.job_row(b)
        if not mine or row is None or row["transporter_id"] != tid:
            raise _err(404, "NOT_FOUND", "no held-payments job of yours with this id (list a vehicle, then accept)")
        return b, mine

    @app.post("/api/transporter/jobs/{jid}/proof")
    async def job_proof(jid: str, request: Request, kind: str = Form(...), lat: float = Form(...),
                        lon: float = Form(...), accuracy_m: float | None = Form(None),
                        weighbridge_slip: str | None = Form(None), seal: str | None = Form(None),
                        photo: UploadFile = File(...)):
        tid, _t = registered(request)
        data = await photo.read()
        with lock:
            b, legs = his_job(jid, tid)
            if kind not in ("pickup", "drop"):
                raise ValueError("kind is pickup or drop")
            now = clock.now()
            first = legs[0]
            if kind == "pickup":
                live_legs = [s for s in legs if live(s)]
                if not live_legs:
                    raise _err(409, "NOT_NOW", "this job is not waiting for its pickup")
                at = datetime.fromisoformat(first["data"]["pickup_at"])
                if now < at - timedelta(hours=P.PROOF_EARLY_HOURS) and not fast:
                    raise _err(409, "TOO_EARLY", f"pickup proof is taken from {P.PROOF_EARLY_HOURS} hours before the slot")
                slip = (weighbridge_slip or "").strip()
                if not (3 <= len(slip) <= 30 and all(ch.isalnum() or ch in "-/" for ch in slip)):
                    raise ValueError("the weighbridge slip number is needed (3 to 30 letters, digits, - or /)")
                ref = first["case"].lot.home_mandi
            else:
                if not any(s["picked"] for s in legs):
                    raise _err(409, "NOT_NOW", "drop proof comes after the crop is loaded")
                slip, ref = None, first["data"].get("destination")
            if len(esc.store.proofs(b, kind)) >= P.PROOF_MAX_PER_KIND:
                raise _err(409, "TOO_MANY", f"at most {P.PROOF_MAX_PER_KIND} {kind} photos a job")
            ext = PF.check_photo(data)
            try:
                km = PF.check_place(lat, lon, ref)
            except ValueError:
                if not fast or not (-90 <= lat <= 90 and -180 <= lon <= 180):
                    raise
                # prototype: the person trying the app is not standing at the yard. The distance is still recorded
                # with the proof, it just does not refuse the photo
                from bele.geo import MANDIS as _M
                from bele.geo import haversine_km as _hk

                km = round(_hk((lat, lon), _M[ref]), 1) if ref in _M else None
            n = len(esc.store.proofs(b, kind)) + 1
            path, sha = PF.save(esc.proof_dir, jid, kind, n, data, ext)
            sealed = None
            if kind == "pickup" and seal:
                seal = seal.strip()[:400]
                sealed = PF.verify_seal(seal)
            esc.store.add_proof({"proof_id": "Q" + uuid.uuid4().hex[:9].upper(), "booking_id": b, "kind": kind,
                                 "at": now.isoformat(), "lat": lat, "lon": lon, "accuracy_m": accuracy_m,
                                 "photo_path": path, "photo_sha256": sha, "photo_bytes": len(data),
                                 "weighbridge_slip": slip, "seal": seal if kind == "pickup" else None,
                                 "seal_verified": sealed})
            for s in legs:  # his proof may be what the lot was waiting for: let it move now
                if agent.view(s["case"].case_id).state not in (State.PAID, State.STOPPED):
                    agent.run(s["case"].case_id)
            entry = esc._tapi().schedule_entry(b, esc._tapi().bookings()[b], tid)
        return {"job_id": jid, "kind": kind, "at": now.isoformat(), "km_from_reference": km, "photo_sha256": sha,
                "weighbridge_slip": slip, "seal": seal if kind == "pickup" else None, "seal_check": sealed,
                "job": entry}

    # ------------------------------------------------------------------ his ledger, his score, return loads

    @app.get("/api/transporter/ledger")
    def his_ledger(request: Request):
        """Only his own hire and deposit: never a case, a farmer, a buyer, a price or the slip."""
        tid, _t = registered(request)
        tapi = esc._tapi()
        entries = esc.sync()
        mine = {b for b, j in esc.store.jobs().items() if j.transporter_id == tid}
        rows = []
        for e in entries:
            if e.dst == f"transporter:{tid}":
                what = {"hire_released": "hire released to you", "cancel_charge": "kept from the advance (buyer cancelled)"}
                rows.append({"job_id": tapi.job_id(e.booking_id), "what": what.get(e.kind, e.kind),
                             "amount_paise": e.amount, "at": e.at.isoformat(), "direction": "in"})
            elif e.booking_id in mine and e.kind.startswith("deposit"):
                what = {"deposit_taken": "deposit held from your wallet", "deposit_returned": "deposit returned",
                        "deposit_forfeit": "deposit forfeited to the affected parties"}[e.kind]
                rows.append({"job_id": tapi.job_id(e.booking_id), "what": what, "amount_paise": e.amount,
                             "at": e.at.isoformat(), "direction": "out" if e.kind != "deposit_returned" else "in"})
            elif e.booking_id in mine and e.kind == "freight_hold":
                rows.append({"job_id": tapi.job_id(e.booking_id), "what": "hire held for your job (money secured)",
                             "amount_paise": e.amount, "at": e.at.isoformat(), "direction": "held"})
        # forfeits are written per affected lot; he sees one line per job with the total
        merged: dict[tuple, dict] = {}
        for r in rows:
            k = (r["job_id"], r["what"], r["at"])
            merged[k] = {**r, "amount_paise": merged.get(k, {}).get("amount_paise", 0) + r["amount_paise"]}
        bal = L.balances(entries)
        return {"rows": sorted(merged.values(), key=lambda r: r["at"]),
                "deposits_held_paise": sum(bal.get(f"deposit_hold:{b}", 0) for b in mine),
                "wallet": {"simulated": True, "balance_paise": bal.get(f"wallet:{tid}", 0),
                           "note": "a simulated deposit wallet: negative means deposits he has put up"},
                "reliability": esc.score(tid), "simulated_note": SIMULATED}

    @app.get("/api/transporter/return-loads")
    def return_loads(request: Request):
        """After a drop: paid jobs, not yet loaded, that start near that mandi later. A plain list, nearest slot first.
        No route, no saving figure."""
        tid, t = registered(request)
        tapi = esc._tapi()
        books = tapi.bookings()
        drops = []
        for b, j in esc.store.jobs().items():
            if j.transporter_id != tid:
                continue
            ps = esc.store.proofs(b, "drop")
            legs = books.get(b, [])
            if ps and legs:
                drops.append((datetime.fromisoformat(ps[0]["at"]), legs[0]["data"].get("destination"), b))
        if not drops:
            return {"after_drop": None, "jobs": [], "note": "return loads show after you post drop proof on a job"}
        at, mandi, b0 = max(drops)
        gone = server.declined(tid)
        out = []
        for b, ss in books.items():
            legs = [s for s in ss if live(s)]
            if not legs or any(s["transporter_id"] for s in legs) or tapi.job_id(b) in gone:
                continue
            start = datetime.fromisoformat(legs[0]["data"]["pickup_at"])
            if start <= max(at, clock.now()):
                continue
            if not all(road_km(mandi, s["case"].lot.home_mandi) <= C.INVITE_RADIUS_KM for s in legs):
                continue
            if sum(float(s["data"].get("load_qtl") or 0) for s in legs) > t["capacity_qtl"] or not esc.shows(tid, legs):
                continue
            out.append(tapi.job_out(b, legs, tid, status="open"))
        out.sort(key=lambda j: j["pickup_at"])
        return {"after_drop": {"job_id": tapi.job_id(b0), "mandi": mandi, "at": at.isoformat()},
                "within_km": C.INVITE_RADIUS_KM, "jobs": out}

    # ------------------------------------------------------------------ the buyer: cancel late, confirm the drop

    def buyer_lot(request: Request, lot_id: str) -> tuple[str, CaseView, dict]:
        bid_owner, _b = ctx.registered_buyer(request)
        for cid, _f, _at in agent.store.list_cases():
            if keys.public_lot_id(cid) == lot_id:
                v = agent.view(cid)
                bid = next((r for r in v.ranking if v.chosen and r["bid_id"] == v.chosen["bid_id"]), None)
                if bid is not None and bid["buyer_id"] == bid_owner:
                    return bid_owner, v, bid
                break
        raise _err(404, "NOT_FOUND", "no lot of yours with this id")

    @app.post("/api/escrow/buyer/{lot_id}/cancel")
    def buyer_cancel(lot_id: str, request: Request):
        with lock:
            _bid_owner, v, bid = buyer_lot(request, lot_id)
            if v.state is not State.SELL_ARRANGING or not v.truck or v.truck.get("booking_id") == "BUYER-PICKUP":
                raise _err(409, "NOT_NOW", "a cancel here is for a lot you paid for whose Bele truck is not loaded yet")
            registered_t = bool(v.truck.get("transporter_id"))
            charge = L.buyer_cancel_charge(int(v.truck.get("transport_paise", 0)), registered_t)
            key = "truck_escrow_buyer_cancelled"
            said = (get_lang(v.lang).messages[key].format(b=bid["buyer_name"]),
                    en_messages()[key].format(b=bid["buyer_name"]))
            paid = int(v.funds["amount_paise"]) if v.funds else 0
            agent.buyer_cancel(v.case_id, charge, said)
            esc.sync()
        return {"lot_id": lot_id, "cancelled": True, "paid_in_paise": paid, "charge_paise": charge,
                "refund_paise": paid - charge,
                "rule": (f"a registered transporter had accepted the truck: he keeps {P.BUYER_CANCEL_KEEP_PCT:.0%} of "
                         "the freight advance" if registered_t else "no registered transporter on the truck: no charge"),
                "simulated": True}

    @app.post("/api/escrow/buyer/{lot_id}/delivered")
    def buyer_delivered(lot_id: str, request: Request):
        with lock:
            bid_owner, v, _bid = buyer_lot(request, lot_id)
            if not v.truck or not v.truck.get("picked_up"):
                raise _err(409, "NOT_NOW", "the crop is not loaded yet")
            b = v.truck["booking_id"]
            if esc.store.job_row(b) is None:
                raise _err(409, "NOT_NEEDED", "this truck is not under held payments; nothing to confirm")
            if not esc.store.proofs(b, "drop"):
                raise _err(409, "NOT_NOW", "the transporter has not posted drop proof yet")
            esc.store.confirm_drop(b, v.case_id, bid_owner, clock.now())
            esc.sync()
        return {"lot_id": lot_id, "confirmed": True, "at": clock.now().isoformat()}

    @app.get("/api/escrow/buyer")
    def buyer_money(request: Request):
        """His own money on the lots he won: pay-in, freight carved, refunds, any charge, any compensation."""
        bid_owner, _b = ctx.registered_buyer(request)
        acct = f"buyer:{bid_owner}"
        out: dict[str, dict] = {}
        for e in esc.sync():
            if e.case_id is None or acct not in (e.src, e.dst):
                continue
            pid = keys.public_lot_id(e.case_id)
            r = out.setdefault(pid, {"lot_id": pid, "paid_in_paise": 0, "refunded_paise": 0, "compensation_paise": 0})
            if e.kind == "payin":
                r["paid_in_paise"] += e.amount
            elif e.kind == "refund":
                r["refunded_paise"] += e.amount
            elif e.kind == "deposit_forfeit":
                r["compensation_paise"] += e.amount
        for r in out.values():
            cid = next(c for c, _f, _a in agent.store.list_cases() if keys.public_lot_id(c) == r["lot_id"])
            v = agent.view(cid)
            ch = [e for e in v.events if e.type == "buyer_cancelled"]
            r["cancel_charge_paise"] = sum(int(e.data.get("charge_paise") or 0) for e in ch)
            b = (v.truck or {}).get("booking_id")
            r["confirm_drop_needed"] = bool(b and esc.store.job_row(b) and (v.truck or {}).get("picked_up")
                                            and esc.store.proofs(b, "drop")
                                            and not esc.store.drops().get(b, L.Drop()).confirmed.get(cid))
            # what a cancel would cost him now, by the same condition and rule the cancel route applies, so his
            # screen can state the charge before he confirms (additive: read only, nothing moves)
            can = v.state is State.SELL_ARRANGING and bool(v.truck) and b != "BUYER-PICKUP"
            reg = bool((v.truck or {}).get("transporter_id"))
            charge = L.buyer_cancel_charge(int((v.truck or {}).get("transport_paise", 0)), reg) if can else None
            paid = int(v.funds["amount_paise"]) if v.funds else 0
            r["cancel_now"] = {"possible": can, "charge_paise": charge,
                               "refund_paise": paid - charge if charge is not None else None,
                               "registered_transporter": reg if can else None,
                               "keep_pct": P.BUYER_CANCEL_KEEP_PCT}
        return {"lots": sorted(out.values(), key=lambda r: r["lot_id"]), "simulated_note": SIMULATED}

    # ------------------------------------------------------------------ the farmer and the Cafe

    @app.get("/api/escrow/case/{cid}")
    def farmer_money(cid: str, request: Request):
        """His lot: is the truck's freight held, who holds the truck (registered or standby), proof in or not, and
        what a forfeited deposit paid him. Never the transporter's name, phone or score."""
        need(request, "farmer", case_id=cid)
        v = ctx.get(cid)
        entries = [e for e in esc.sync() if e.case_id == cid]
        bal = L.balances(entries)
        held = sum(a for k, a in bal.items() if k.startswith("freight_hold:") and a > 0)
        b = (v.truck or {}).get("booking_id")
        row = esc.store.job_row(b) if b else None
        return {"case_id": cid, "freight_held_paise": held, "money_secured_for_truck": held > 0,
                "truck": None if not v.truck else ("own" if b == "BUYER-PICKUP" else
                                                   "registered" if v.truck.get("transporter_id") else "standby_simulated"),
                "held_payments": bool(row), "pickup_proof": bool(row and esc.store.proofs(b, "pickup")),
                "drop_proof": bool(row and esc.store.proofs(b, "drop")),
                "compensation_paise": bal.get(f"farmer:{cid}", 0), "simulated_note": SIMULATED}

    @app.get("/api/escrow/summary")
    def summary(request: Request):
        """The Cafe's need-to-know view: counts and whether the ledger holds. No lot, no price, no slip figure."""
        need(request, "operator")
        entries = esc.sync()
        bal = L.balances(entries)
        bad = L.check(entries)
        drops = esc.store.drops()
        waiting = sum(1 for b, j in esc.store.jobs().items() if drops.get(b) and drops[b].photo_at
                      and not drops[b].confirmed)
        return {"entries": len(entries), "ledger_ok": not bad, "problems": bad[:10], "release_conflicts": esc.conflicts,
                "freight_holds_open": sum(1 for k, a in bal.items() if k.startswith("freight_hold:") and a > 0),
                "deposit_jobs": len(esc.store.jobs()),
                "deposits_held_paise": sum(a for k, a in bal.items() if k.startswith("deposit_hold:") and a > 0),
                "forfeits": len({e.group for e in entries if e.kind == "deposit_forfeit"}),
                "waiting_for_buyer_confirm": waiting, "simulated_note": SIMULATED}

    # ------------------------------------------------------------------ demo control: a no-show now

    @app.post("/api/demo/escrow/no-show")
    def demo_no_show(body: NoShowIn, request: Request):
        """Stage control: the registered transporter holding this job does not come. Runs the same no-show path as a
        missed slot plus grace: deposit forfeited by the stated rule, score down, rebooked through the existing path."""
        ctx.need_demo(request)
        with lock:
            found = esc._tapi().by_job_id().get(body.job_id)
            if found is None or esc.store.job_row(found[0]) is None:
                raise _err(404, "NOT_FOUND", "no held-payments job with this id (a transporter with a listed vehicle "
                                             "must have accepted it)")
            b, ss = found
            lots = [s["case"].case_id for s in ss if live(s)]
            if not lots:
                raise _err(409, "NOT_NOW", "this job is not waiting for its pickup")
            esc.store.flag_no_show(b)
            for cid in lots:
                agent.run(cid)
            esc.sync()
        return {"job_id": body.job_id, "no_show": True, "lots": len(lots)}
