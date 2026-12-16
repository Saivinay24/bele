"""L3 AI quality inspection, maize first: evidence for agreeing a farm lot's price, and a suggestion. Never the money.

Decision F4 (docs/FINAL_SPEC_CONTRACT.md): the slip still pays on the farm-gate meter and weighbridge (simulated) as
before. Nothing here writes to the case file, a price, a bid, the ranking or the settlement; settle() is not touched.
The model reads the meter display in a photo and estimates what it sees in the sample photos; the Range comes from
the published e-NAM table in code (params.RANGES), and every grade carries params.AI_LABEL. Nothing was measured on
real samples, so no accuracy figure exists.

The flow (the lot's farmer, on his phone):
  POST /api/quality/{cid}/start     {bags_total}: the server draws the bag numbers (5% or at least one, capped) and a
                                    short-lived capture nonce. A second start keeps the same bags.
  POST /api/quality/{cid}/photo     multipart: kind bag_<n> | meter | sealed_sample, image, lat, lon, accuracy, nonce
  POST /api/quality/{cid}/assess    {meter_reading_pct?}: the model reads the meter photo and estimates the visible
                                    parameters; with no key the typed reading is used, marked typed, and no grade is
                                    suggested. Model and typed reading further apart than the tolerance: human_review.
  POST /api/quality/{cid}/seal      the QR payload (public lot id, sample no, moisture, grade, photo hash, time, HMAC)
  GET  /api/quality/{cid}           his own inspection
At pickup (the lot's transporter, or the buyer the farmer chose):
  POST /api/quality/rescan          {payload, moisture_pct}: HMAC checked, then match | within_band | dispute by the
                                    band in code; an edge the band does not cover (a bad seal, readings on either side
                                    of the no-load line) is human_review
A registered buyer:   GET /api/quality/lot/{public_lot_id}  moisture, suggested grade, sealed or not, the label
The Cafe:             GET /api/quality/review, POST /api/quality/review/{rid}/resolve  (no price, no debt)
"""

from __future__ import annotations

import secrets
from datetime import datetime, timedelta
from typing import Any

from fastapi import (  # module level: postponed annotations
    File,
    Form,
    HTTPException,
    Request,
    UploadFile,
)
from pydantic import BaseModel, Field

from bele.agent.case import TERMINAL, CaseView
from bele.api.market import is_shared
from bele.geo import MANDIS, haversine_km
from bele.lang import en_messages
from bele.lang import get as get_lang
from bele.levels.quality import ai as A
from bele.levels.quality import params as P
from bele.levels.quality import photos as PH
from bele.levels.quality import rules as R
from bele.levels.quality.store import QualityStore

GETS = {"farmer": {"/api/quality/{cid}"}, "buyer": {"/api/quality/lot/{public_lot_id}"},
        "operator": {"/api/quality/review"}}
# no inspection yet on the matrix's lots: the allowed role gets 404, which is the honest answer
GET_ALSO_OK = {"/api/quality/{cid}": [404], "/api/quality/lot/{public_lot_id}": [404]}

PRE_SEAL_KINDS = ("meter_disagreement", "photo_far")
DECISIONS = {"meter_disagreement": ("use_typed", "use_ai", "retake"), "photo_far": ("accept", "retake"),
             "seal_invalid": ("noted",), "rescan_edge": ("noted", "lab_sample"), "lab_sample": ("noted",)}
SIMULATED_NOTE = ("Prototype: the moisture meter, the sealed bag and the yard laboratory are simulated; the photos and "
                  "their checks are real. Nothing here changes the price or the slip.")


class StartIn(BaseModel):
    bags_total: int = Field(ge=1, le=P.BAGS_MAX)


class AssessIn(BaseModel):
    meter_reading_pct: float | None = Field(default=None, ge=P.METER_MIN_PCT, le=P.METER_MAX_PCT)


class RescanIn(BaseModel):
    payload: str = Field(min_length=2, max_length=2000)
    moisture_pct: float = Field(ge=P.METER_MIN_PCT, le=P.METER_MAX_PCT)


class ResolveIn(BaseModel):
    decision: str = Field(min_length=2, max_length=20)
    note: str | None = Field(default=None, max_length=300)


def err(status: int, code: str, message: str, **extra: Any) -> HTTPException:
    return HTTPException(status, {"code": code, "message": message, **extra})


def chosen_buyer_id(v: CaseView) -> str | None:
    """The buyer of the bid the farmer confirmed, while that sale stands."""
    if not v.chosen or v.chosen.get("action") != "sell":
        return None
    bid_id = v.chosen.get("bid_id")
    for b in [*v.ranking, *v.bids]:
        if b.get("bid_id") == bid_id:
            return b.get("buyer_id")
    for e in v.events:
        if e.type == "bid_received" and e.data.get("bid_id") == bid_id:
            return e.data.get("buyer_id")
    return None


def say(v: CaseView, key: str, **kw: Any) -> dict[str, str]:
    """The sentence in the farmer's language, and the English mirror (lang/more/quality.py, machine drafted)."""
    return {"say": get_lang(v.lang).messages[key].format(**kw), "say_en": en_messages()[key].format(**kw)}


def mount(app: Any, ctx: Any) -> None:
    store = QualityStore(ctx.agent.store.engine)
    keys, clock, lock, need = ctx.keys, ctx.clock, ctx.lock, ctx.need
    app.state.quality = store

    def lot_of(cid: str, request: Request) -> CaseView:
        need(request, "farmer", case_id=cid)
        v = ctx.get(cid)
        if v.lot is None:
            raise err(409, "NO_LOT", "this case has no lot yet")
        if v.lot.crop not in P.CROPS:
            raise err(422, "CROP_NOT_COVERED", f"quality inspection covers {', '.join(P.CROPS)} only for now")
        if v.state in TERMINAL:
            raise err(409, "CLOSED", "this lot is closed")
        return v

    def inspection_of(cid: str) -> dict:
        q = store.inspection(cid)
        if q is None:
            raise err(404, "NOT_STARTED", "no quality check started for this lot")
        return q

    def kinds_needed(q: dict) -> list[str]:
        return [f"bag_{n}" for n in q["bags"]] + ["meter", "sealed_sample"]

    def open_reviews(cid: str, kinds: tuple[str, ...]) -> list[dict]:
        return [r for r in store.reviews("open", cid) if r["kind"] in kinds]

    def grade_out(q: dict) -> dict | None:
        g = q["grade"]
        if not g:
            return None
        return {"range": g["range"], "by_parameter": g["by_parameter"], "deciding": g["deciding"],
                "decided_by": g["decided_by"], "label": P.AI_LABEL, "confidence": g.get("confidence"),
                "standard": P.STANDARD["name"], "ai": True, "mode": q["grade_mode"], "model": q["ai_model"]}

    # ------------------------------------------------------------------ start: the server picks the bags

    @app.post("/api/quality/{cid}/start")
    def start(cid: str, body: StartIn, request: Request):
        v = lot_of(cid, request)
        with lock:
            q = store.inspection(cid)
            now = clock.now()
            nonce = secrets.token_urlsafe(12)
            expires = now + timedelta(minutes=P.NONCE_MINUTES)
            if q is None:
                bags = R.pick_bags(body.bags_total)
                store.start(cid, keys.public_lot_id(cid), body.bags_total, bags, nonce, expires, now)
            else:
                if q["sealed_at"]:
                    raise err(409, "SEALED", "this lot's sample is already sealed")
                if q["bags_total"] != body.bags_total:
                    raise err(409, "BAGS_FIXED", f"the bag count was fixed at the first start: {q['bags_total']}",
                              bags_total=q["bags_total"])
                store.renew_nonce(cid, nonce, expires)
            q = store.inspection(cid)
        n_rule = R.bags_to_sample(q["bags_total"])
        return {"lot_id": q["public_lot_id"], "bags_total": q["bags_total"], "bags": q["bags"],
                "sample_rule": {"share": P.SAMPLE_SHARE, "min_bags": P.SAMPLE_MIN_BAGS, "max_bags": P.SAMPLE_MAX_BAGS,
                                "bags_picked": n_rule, "capped": n_rule < max(1, -(-q["bags_total"] * 5 // 100)),
                                "source": f"{P.STANDARD['name']}, section 5 Sampling ({P.STANDARD['url']}); the cap "
                                          "is assumed", "picked_by": "server"},
                "nonce": nonce, "nonce_expires_at": expires.isoformat(), "kinds_needed": kinds_needed(q),
                "max_photos": P.MAX_PHOTOS_PER_LOT, "photos_used": store.photo_count(cid),
                **say(v, "quality_bags_picked", bags=", ".join(str(b) for b in q["bags"]))}

    # ------------------------------------------------------------------ photo: live capture with location and time

    @app.post("/api/quality/{cid}/photo")
    async def photo(cid: str, request: Request, kind: str = Form(max_length=20), nonce: str = Form(max_length=64),
                    lat: float = Form(ge=-90, le=90), lon: float = Form(ge=-180, le=180),
                    accuracy: float = Form(gt=0, le=100000), image: UploadFile = File()):
        v = lot_of(cid, request)
        q = inspection_of(cid)
        now = clock.now()
        if q["sealed_at"]:
            raise err(409, "SEALED", "this lot's sample is already sealed")
        if not (q["nonce"] and secrets.compare_digest(nonce, q["nonce"])):
            raise err(403, "NONCE", "this capture code is not the live one for this lot: start again")
        if now > datetime.fromisoformat(q["nonce_expires"]):
            raise err(403, "NONCE_EXPIRED", f"the capture code lasts {P.NONCE_MINUTES} minutes: start again")
        if accuracy > P.MAX_ACCURACY_M:
            raise err(422, "LOCATION_TOO_ROUGH", f"location accuracy must be {P.MAX_ACCURACY_M:.0f} m or better")
        if kind not in kinds_needed(q):
            raise err(422, "KIND", f"kind: one of {', '.join(kinds_needed(q))}")
        if store.photo_count(cid) >= P.MAX_PHOTOS_PER_LOT:
            raise err(409, "PHOTO_CAP", f"at most {P.MAX_PHOTOS_PER_LOT} photos for one lot")
        raw = await image.read(P.MAX_UPLOAD_BYTES + 1)
        if len(raw) > P.MAX_UPLOAD_BYTES:
            raise err(413, "TOO_LARGE", f"a photo may be at most {P.MAX_UPLOAD_BYTES // (1024 * 1024)} MB")
        try:
            jpeg, w, h = PH.process(raw)
        except ValueError as e:
            raise err(422, "NOT_AN_IMAGE", str(e)) from None
        km = round(haversine_km((lat, lon), MANDIS[v.lot.home_mandi]), 1) if v.lot.home_mandi in MANDIS else None
        with lock:
            if store.photo_count(cid) >= P.MAX_PHOTOS_PER_LOT:
                raise err(409, "PHOTO_CAP", f"at most {P.MAX_PHOTOS_PER_LOT} photos for one lot")
            sha, path = PH.save(ctx.data, q["public_lot_id"], jpeg)
            pid = store.add_photo(cid, kind, sha, path, len(jpeg), w, h, lat, lon, accuracy, km, now)
            review = None
            if km is not None and km > P.MAX_KM_FROM_HOME_MANDI:
                review = store.open_review(cid, q["public_lot_id"], "photo_far",
                                           f"a photo was taken {km} km from the lot's home mandi (more than "
                                           f"{P.MAX_KM_FROM_HOME_MANDI:.0f} km)", {"km_from_home_mandi": km,
                                                                                  "kind": kind}, now)
        have = {p["kind"] for p in store.photos(cid)}
        return {"photo_id": pid, "kind": kind, "sha256": sha, "bytes": len(jpeg), "width": w, "height": h,
                "at": now.isoformat(), "location": {"lat": lat, "lon": lon, "accuracy_m": accuracy},
                "km_from_home_mandi": km, "review_opened": review is not None,
                "still_needed": [k for k in kinds_needed(q) if k not in have],
                "photos_used": store.photo_count(cid), "max_photos": P.MAX_PHOTOS_PER_LOT}

    # ------------------------------------------------------------------ assess: the model reads, code grades

    @app.post("/api/quality/{cid}/assess")
    def assess(cid: str, body: AssessIn, request: Request):
        v = lot_of(cid, request)
        q = inspection_of(cid)
        if q["sealed_at"]:
            raise err(409, "SEALED", "this lot's sample is already sealed")
        current = {p["kind"]: p for p in store.photos(cid)}
        missing = [k for k in kinds_needed(q) if k != "sealed_sample" and k not in current]
        if missing:
            raise err(409, "PHOTOS_MISSING", "photograph these first: " + ", ".join(missing), missing=missing)
        typed = round(body.meter_reading_pct, 1) if body.meter_reading_pct is not None else None
        if not ctx.ai.available and typed is None:
            raise err(422, "TYPE_THE_READING", "prototype fallback: no AI on this server, so type the reading shown "
                                               "on the meter")

        def img(p: dict) -> tuple[bytes, str]:
            with open(p["path"], "rb") as f:
                return f.read(), "image/jpeg"

        res_m = ctx.ai.ask_json("quality", "read_meter", A.METER_PROMPT, A.METER_SCHEMA,
                                images=[img(current["meter"])], case_id=cid)
        ai_pct = A.check_meter(res_m.data) if res_m.live else None
        if typed is None and ai_pct is None:
            raise err(422, "TYPE_THE_READING", "the meter display could not be read from the photo: type the reading "
                                               "shown on the meter, or retake the photo")
        mc = R.meter_check(typed, ai_pct)
        meter_ai = {"moisture_pct": ai_pct, "label": P.AI_LABEL, **res_m.label(),
                    **({"reason": res_m.reason} if not res_m.live else {}),
                    **({"rejected_by_code": True} if res_m.live and ai_pct is None else {})}
        now = clock.now()
        with lock:
            if mc["status"] == "human_review":
                if not open_reviews(cid, ("meter_disagreement",)):
                    store.open_review(cid, q["public_lot_id"], "meter_disagreement",
                                      f"the model's reading of the meter photo and the typed reading differ by "
                                      f"{mc['difference_points']} points (tolerance {P.TOLERANCE_POINTS})",
                                      {"typed_pct": typed, "ai_pct": ai_pct}, now)
                store.set_assessment(cid, typed_pct=typed, ai_pct=ai_pct, ai_mode=res_m.mode, ai_model=res_m.model,
                                     moisture_pct=None, moisture_source=None, meter_status="human_review", grade=None,
                                     grade_mode=None, assessed_at=now.isoformat())
                return {"status": "human_review", "meter": {"typed_pct": typed, "ai": meter_ai,
                                                            "difference_points": mc["difference_points"],
                                                            "tolerance_points": P.TOLERANCE_POINTS},
                        "moisture_pct": None, "grade": None, "decided_by": "code", "slip_changed": False,
                        **say(v, "quality_review_opened")}
        g, grade_mode, reason, conf = None, None, None, None
        if res_m.live:
            bags = [img(current[f"bag_{n}"]) for n in q["bags"]]
            res_g = ctx.ai.ask_json("quality", "suggest_grade", A.GRADE_PROMPT, A.GRADE_SCHEMA, images=bags,
                                    case_id=cid)
            grade_mode = res_g.mode
            seen = A.check_grade(res_g.data) if res_g.live else None
            if seen is not None:
                g = {**R.grade(mc["moisture_pct"], seen["seen"], seen["fungus_seen"]),
                     "confidence": seen["confidence"], "note": seen["note"]}
                conf = seen["confidence"]
            else:
                reason = res_g.reason if not res_g.live else "the model's answer failed the checks in code"
        else:
            grade_mode, reason = "fallback", "prototype fallback: " + (res_m.reason or "no key")
        with lock:
            store.set_assessment(cid, typed_pct=typed, ai_pct=ai_pct, ai_mode=res_m.mode, ai_model=res_m.model,
                                 moisture_pct=mc["moisture_pct"], moisture_source=mc["source"],
                                 meter_status=mc["status"], grade=g, grade_mode=grade_mode,
                                 assessed_at=now.isoformat())
            q = store.inspection(cid)
        out = {"status": "assessed", "meter": {"typed_pct": typed, "ai": meter_ai,
                                               "difference_points": mc["difference_points"],
                                               "tolerance_points": P.TOLERANCE_POINTS},
               "moisture_pct": mc["moisture_pct"], "moisture_source": mc["source"], "grade": grade_out(q),
               "grade_note": None if g else f"no grade suggested ({reason})", "confidence": conf,
               "decided_by": "code", "slip_changed": False}
        if g:
            out.update(say(v, "quality_grade_suggested", grade=g["range"], moisture=f"{mc['moisture_pct']:g}"))
        else:
            out.update(say(v, "quality_no_grade", moisture=f"{mc['moisture_pct']:g}"))
        return out

    # ------------------------------------------------------------------ seal: the QR payload

    @app.post("/api/quality/{cid}/seal")
    def seal(cid: str, request: Request):
        v = lot_of(cid, request)
        with lock:
            q = inspection_of(cid)
            if q["sealed_at"]:
                raise err(409, "SEALED", "this lot's sample is already sealed")
            if q["moisture_pct"] is None:
                raise err(409, "NOT_ASSESSED", "the moisture reading is not settled yet (assess first, or wait for "
                                               "the Cafe's review)")
            if open_reviews(cid, PRE_SEAL_KINDS):
                raise err(409, "IN_REVIEW", "a person at the Cafe has to look at this lot before it is sealed")
            current = store.photos(cid)
            if "sealed_sample" not in {p["kind"] for p in current}:
                raise err(409, "PHOTOS_MISSING", "photograph the sealed sample bag first", missing=["sealed_sample"])
            now = clock.now()
            body = {"v": 1, "lot": q["public_lot_id"], "sample": f"{q['public_lot_id']}-S1",
                    "moisture": q["moisture_pct"], "grade": (q["grade"] or {}).get("range"),
                    "photos": R.photos_hash([p["sha256"] for p in current]), "at": now.isoformat()}
            payload = R.seal_payload(keys.secret, body)
            store.set_assessment(cid, sample_no=body["sample"], sealed_at=now.isoformat(),
                                 seal_sig=R.sign(keys.secret, body), seal_payload=payload)
        return {"sealed": True, "sample_no": body["sample"], "payload": payload, "fields": body,
                "qr_note": "the phone app draws this text as a QR code on the sealed bag's tag",
                "moisture_source": q["moisture_source"],
                "grade_label": P.AI_LABEL if body["grade"] else None, "slip_changed": False,
                "simulated_note": SIMULATED_NOTE, **say(v, "quality_sealed", sample=body["sample"])}

    # ------------------------------------------------------------------ rescan at pickup

    @app.post("/api/quality/rescan")
    def rescan(body: RescanIn, request: Request):
        role, who = need(request, "transporter", "buyer")
        d, _sig_ok = R.read_payload(keys.secret, body.payload)
        if d is None:
            raise err(400, "SEAL_UNREADABLE", "this is not a Bele sample seal")
        q = store.by_lot(str(d.get("lot")))
        not_yours = err(404, "NOT_FOUND", "no lot of yours carries this seal")
        if q is None:
            raise not_yours
        v = ctx.get(q["case_id"])
        if role == "transporter":
            if ctx.server.transporter(who) is None or (v.truck or {}).get("transporter_id") != who:
                raise not_yours
        elif ctx.server.buyer(who) is None or chosen_buyer_id(v) != who:
            raise not_yours
        now = clock.now()
        good = (_sig_ok and q["sealed_at"] is not None and q["seal_sig"] is not None
                and secrets.compare_digest(str(d["sig"]), q["seal_sig"]))
        with lock:
            if not good:
                out = {"result": "human_review", "difference_points": None, "tolerance_points": P.TOLERANCE_POINTS,
                       "decision": "the seal did not verify against the sample Bele sealed for this lot; a person at "
                                   "the Cafe looks", "decided_by": "code", "seal_verified": False}
                store.open_review(q["case_id"], q["public_lot_id"], "seal_invalid",
                                  "a rescan presented a seal that did not verify", {"rescan_pct": body.moisture_pct},
                                  now)
            else:
                out = {**R.compare(float(q["moisture_pct"]), body.moisture_pct), "seal_verified": True}
                if out["result"] == "human_review":
                    store.open_review(q["case_id"], q["public_lot_id"], "rescan_edge", out["decision"],
                                      {"sealed_pct": q["moisture_pct"], "rescan_pct": body.moisture_pct}, now)
                elif out["result"] == "dispute":
                    store.open_review(q["case_id"], q["public_lot_id"], "lab_sample", out["decision"],
                                      {"sealed_pct": q["moisture_pct"], "rescan_pct": body.moisture_pct}, now)
            store.add_rescan(q["case_id"], role, who, q["moisture_pct"] if good else None, body.moisture_pct,
                             out["result"], out["difference_points"], good, now)
        return {**out, "lot_id": q["public_lot_id"], "sample_no": q["sample_no"],
                "sealed_moisture_pct": q["moisture_pct"] if good else None, "rescan_moisture_pct": body.moisture_pct,
                "slip_changed": False, "note": "the slip pays on the farm-gate weighbridge and meter as before; this "
                                               "result is evidence, never a price change",
                "simulated_note": SIMULATED_NOTE}

    # ------------------------------------------------------------------ the Cafe's human review queue

    @app.get("/api/quality/review")
    def review_queue(request: Request, status: str | None = None):
        need(request, "operator")
        rows = store.reviews(status if status in ("open", "resolved") else None)
        return {"rows": [{"review_id": r["id"], "case_id": r["case_id"], "kind": r["kind"], "reason": r["reason"],
                          "readings": r["readings"], "status": r["status"], "opened_at": r["opened_at"],
                          "decision": r["decision"], "note": r["note"], "resolved_at": r["resolved_at"],
                          "decisions": list(DECISIONS.get(r["kind"], ()))} for r in rows],
                "label": P.AI_LABEL, "note": "need to know: no price, no bid, no debt"}

    @app.post("/api/quality/review/{rid}/resolve")
    def resolve(rid: int, body: ResolveIn, request: Request):
        _, operator_id = need(request, "operator")
        with lock:
            r = store.review(rid)
            if r is None:
                raise err(404, "NOT_FOUND", "no such review")
            if r["status"] != "open":
                raise err(409, "RESOLVED", "this review is already resolved")
            if body.decision not in DECISIONS.get(r["kind"], ()):
                raise err(422, "DECISION", f"decision: one of {', '.join(DECISIONS.get(r['kind'], ()))}")
            if r["kind"] == "meter_disagreement" and body.decision in ("use_typed", "use_ai"):
                pick = r["readings"]["typed_pct" if body.decision == "use_typed" else "ai_pct"]
                store.set_assessment(r["case_id"], moisture_pct=pick, meter_status="resolved_by_cafe",
                                     moisture_source="typed_cafe_resolved" if body.decision == "use_typed"
                                     else "ai_read_cafe_resolved")
            elif body.decision == "retake":
                store.set_assessment(r["case_id"], moisture_pct=None, moisture_source=None, meter_status="retake",
                                     grade=None, grade_mode=None)
            store.resolve(rid, body.decision, body.note, operator_id, clock.now())
        return {"review_id": rid, "status": "resolved", "decision": body.decision}

    # ------------------------------------------------------------------ reads

    @app.get("/api/quality/lot/{public_lot_id}")
    def buyer_summary(public_lot_id: str, request: Request):
        bid_owner, _b = ctx.registered_buyer(request)
        q = store.by_lot(public_lot_id)
        nf = err(404, "NOT_FOUND", "no quality check for a lot near you with this id")
        if q is None:
            raise nf
        v = ctx.get(q["case_id"])
        if not (is_shared(v) or chosen_buyer_id(v) == bid_owner):
            raise nf
        mode = q["ai_mode"] if q["moisture_source"] and "ai" in q["moisture_source"] else None
        return {"lot_id": public_lot_id, "crop": v.lot.crop if v.lot else None,
                "moisture_pct": q["moisture_pct"], "moisture_source": q["moisture_source"],
                "moisture_ai": ({"ai": True, "mode": mode, "label": P.AI_LABEL} if mode else None),
                "suggested_grade": ({"range": q["grade"]["range"], "label": P.AI_LABEL, "ai": True,
                                     "mode": q["grade_mode"]} if q["grade"] else None),
                "sealed": q["sealed_at"] is not None, "sample_no": q["sample_no"], "label": P.AI_LABEL,
                "in_review": bool(open_reviews(q["case_id"], tuple(DECISIONS))),
                "standard": {k: P.STANDARD[k] for k in ("name", "url", "checked_on")},
                "note": "evidence for agreeing the price before pickup; the slip pays on the farm-gate weighbridge "
                        "and meter. Not measured on real samples."}

    @app.get("/api/quality/{cid}")
    def mine(cid: str, request: Request):
        need(request, "farmer", case_id=cid)
        v = ctx.get(cid)
        q = inspection_of(cid)
        rs = store.rescans(cid)
        last = rs[-1]["result"] if rs else None
        return {"lot_id": q["public_lot_id"], "bags_total": q["bags_total"], "bags": q["bags"],
                "kinds_needed": kinds_needed(q), "nonce_expires_at": q["nonce_expires"],
                "photos": [{"kind": p["kind"], "sha256": p["sha256"], "bytes": p["bytes"], "at": p["at"],
                            "km_from_home_mandi": p["km_from_mandi"]} for p in store.photos(cid)],
                "photos_used": store.photo_count(cid), "max_photos": P.MAX_PHOTOS_PER_LOT,
                "meter": {"typed_pct": q["typed_pct"], "ai_pct": q["ai_pct"], "ai_mode": q["ai_mode"],
                          "status": q["meter_status"]},
                "moisture_pct": q["moisture_pct"], "moisture_source": q["moisture_source"], "grade": grade_out(q),
                "sealed": q["sealed_at"] is not None, "sample_no": q["sample_no"], "payload": q["seal_payload"],
                "reviews": [{"kind": r["kind"], "status": r["status"], "decision": r["decision"]}
                            for r in store.reviews(case_id=cid)],
                "rescans": [{"by": x["by_role"], "result": x["result"], "difference_points": x["difference_points"],
                             "at": x["at"]} for x in rs],
                "label": P.AI_LABEL, "slip_changed": False, "simulated_note": SIMULATED_NOTE,
                **(say(v, f"quality_rescan_{last}") if last else {})}
