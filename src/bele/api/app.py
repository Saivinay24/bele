"""HTTP API for the three surfaces (farmer phone, buyer portal, JanAI Cafe console) and the case file.

The farmer never picks a "gate" or types an amount: the server knows what it is waiting for (`pending`), so
a voice "ಹೌದು" or a tap on "Yes" is bound to exactly that action and amount.
"""

from __future__ import annotations

import logging
import os
import threading
import time
import uuid
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from bele import constants as C
from bele.adapters.simulated import TRADERS, FailurePlan, PriceBook
from bele.agent.case import TERMINAL, CaseView, DuesIn, Lot, State
from bele.agent.messages import CROP_KN
from bele.agent.orchestrator import Agent, ApprovalNeeded, Clock
from bele.domain.approvals import Gate
from bele.wiring import DEMO_PRICES, build_agent

log = logging.getLogger("bele")
ROOT = Path(__file__).resolve().parents[3]
DATA = ROOT / "data"
EVIDENCE = ROOT / "evidence"
WEB_DIST = ROOT / "web" / "dist"


class WallClock(Clock):
    """Real time plus a demo offset, so a 4 hour bid round can be skipped on stage (labelled in the UI)."""

    def __init__(self) -> None:
        super().__init__()
        self.offset = timedelta(0)

    def now(self) -> datetime:
        return datetime.now().replace(microsecond=0) + self.offset

    def advance(self, minutes: float) -> None:
        self.offset += timedelta(minutes=minutes)


def _price_book_and_ranges():
    folder = DATA / "raw" / "maize"
    if folder.exists() and any(folder.glob("*.csv")):
        from bele.forecast.data import load

        df = load(folder, "maize")
        pb = PriceBook.from_agmarknet(df, "maize")
        try:
            from bele.forecast.service import ChronosRanges

            ranges = ChronosRanges({"maize": df}, EVIDENCE)
        except Exception as e:  # forecast extra not installed
            log.warning("forecast disabled: %s", e)
            ranges = _NoRanges()
        return pb, ranges
    return PriceBook(DEMO_PRICES, {"maize": "illustrative demo prices (data not downloaded)"}), _NoRanges()


class _NoRanges:
    def ranges(self, crop, mandi):
        return None


class ListingIn(BaseModel):
    farmer_id: str = Field(min_length=1, max_length=40)
    lot: Lot
    dues: DuesIn | None = None
    utterance: str = ""


class ReplyIn(BaseModel):
    intent: str  # yes | no | choose_option | store
    option: int | None = None
    channel: str = "tap"
    utterance: str = ""


class CosignIn(BaseModel):
    operator_id: str = "cafe-davangere-01"


class BidIn(BaseModel):
    buyer_name: str = Field(min_length=2, max_length=80)
    buyer_kind: str = "trader"
    mandi: str
    price_per_qtl: float = Field(gt=0, lt=100000)
    quantity_qtl: float = Field(gt=0)
    payment_delay_days: int = Field(ge=0, le=60)
    pickup_by_buyer: bool = False


class AdvanceIn(BaseModel):
    minutes: float = Field(gt=0, le=60 * 24 * 120)


class FailIn(BaseModel):
    kind: str  # buyer_backout | truck_cancel | loan_reject | payment_late


class SpeakIn(BaseModel):
    text: str = Field(min_length=1, max_length=1200)


def create_app(db_url: str | None = None, *, price_book: PriceBook | None = None, ranges: Any = None,
               voice_enabled: bool | None = None) -> FastAPI:
    """Build the app. Tests inject a price book and fixed ranges (no model load) and switch voice off."""
    app = FastAPI(title="Bele", version="0.3.0")
    origins = os.environ.get("BELE_CORS", "http://localhost:5173").split(",")
    app.add_middleware(CORSMiddleware, allow_origins=origins, allow_methods=["*"], allow_headers=["*"])
    clock = WallClock()
    if price_book is None or ranges is None:
        pb, ranges = _price_book_and_ranges()
    else:
        pb = price_book
    failures = FailurePlan()
    agent: Agent = build_agent(db_url or os.environ.get("BELE_DB", f"sqlite:///{ROOT / 'bele.sqlite3'}"),
                               int(os.environ.get("BELE_SEED", "2026")), failures, pb, ranges, clock)
    lock = threading.RLock()
    voice = None
    if (voice_enabled if voice_enabled is not None else True) and os.environ.get("GEMINI_API_KEY"):
        from bele.voice.gemini import Gemini

        voice = Gemini(os.environ["GEMINI_API_KEY"], cache_dir=DATA / "voice_cache")
    app.state.agent, app.state.clock, app.state.failures, app.state.voice = agent, clock, failures, voice

    if not isinstance(ranges, _NoRanges):
        # warm the model in the background so the first options step is fast
        threading.Thread(target=lambda: _safe(lambda: ranges.ranges("maize", "Davangere")), daemon=True).start()

    @app.middleware("http")
    async def timing(request: Request, call_next):
        t0 = time.perf_counter()
        resp = await call_next(request)
        ms = (time.perf_counter() - t0) * 1000
        resp.headers["x-elapsed-ms"] = f"{ms:.1f}"
        # method, path, status, time only: never bodies (they carry names, phone numbers and debts)
        log.info("%s %s %s %.1fms", request.method, request.url.path, resp.status_code, ms)
        return resp

    @app.exception_handler(ValueError)
    async def bad_request(_req: Request, exc: ValueError):
        return JSONResponse({"error": {"code": "BAD_REQUEST", "message": str(exc)}}, status_code=400)

    @app.exception_handler(HTTPException)
    async def http_error(_req: Request, exc: HTTPException):
        d = exc.detail if isinstance(exc.detail, dict) else {"code": "HTTP_ERROR", "message": str(exc.detail)}
        return JSONResponse({"error": d}, status_code=exc.status_code)

    @app.exception_handler(KeyError)
    async def not_found(_req: Request, exc: KeyError):
        # the store raises KeyError for an unknown case id, from any route; one 404 shape for all of them
        return JSONResponse({"error": {"code": "NOT_FOUND", "message": "no such lot"}}, status_code=404)

    @app.exception_handler(ApprovalNeeded)
    async def need_yes(_req: Request, exc: ApprovalNeeded):
        return JSONResponse({"error": {"code": "APPROVAL_NEEDED", "message": exc.reason}}, status_code=409)

    def run(cid: str) -> CaseView:
        with lock:
            return agent.run(cid)

    def get(cid: str) -> CaseView:
        try:
            return agent.view(cid)
        except KeyError:
            raise HTTPException(404, {"code": "NOT_FOUND", "message": "no such lot"})

    # ------------------------------------------------------------------ meta

    @app.get("/api/health")
    def health():
        return {"ok": True, "now": clock.now().isoformat(), "demo_offset_min": clock.offset.total_seconds() / 60,
                "voice": voice is not None, "forecast": not isinstance(ranges, _NoRanges),
                "price_reference": pb.source("maize")}

    @app.get("/api/meta")
    def meta():
        from bele.geo import MANDIS

        return {"crops": {k: {"kannada": CROP_KN.get(k, k), "storable": v.storable} for k, v in C.CROPS.items()},
                "mandis": list(MANDIS), "traders": TRADERS, "price_reference": pb.source("maize"),
                "simulated_systems": ["buyer network (invites and their bids)", "trader last look", "transport",
                                      "warehouse + eNWR", "pledge loan", "settlement / escrow"]}

    # ------------------------------------------------------------------ farmer


    @app.post("/api/cases")
    def create_case(body: ListingIn):
        if body.lot.crop not in C.CROPS:
            raise ValueError(f"crop {body.lot.crop} not supported yet")
        with lock:
            cid = agent.new_case(body.farmer_id, body.lot, body.dues, body.utterance)
        return case_out(run(cid))

    @app.post("/api/voice/listing")
    async def voice_listing(audio: UploadFile = File(...), home_mandi: str = Form("Davangere"),
                            village_cluster: str = Form("Mayakonda")):
        if voice is None:
            raise HTTPException(503, {"code": "VOICE_OFF", "message": "set GEMINI_API_KEY to enable voice"})
        data = await audio.read()
        if len(data) > 8_000_000:
            raise ValueError("voice note too long")
        h = voice.hear_listing(data, audio.content_type or "audio/webm")
        raw = h.raw
        from bele.voice.gemini import qty_quintal  # same unit rules as the evaluation

        q = qty_quintal(raw)
        draft: dict[str, Any] = {"crop": raw.get("crop"), "quantity_qtl": q, "ready_date": raw.get("ready_when"),
                                 "home_mandi": home_mandi, "village_cluster": village_cluster,
                                 "reserve_price_per_qtl": raw.get("reserve_price_per_qtl")}
        dues = None
        if raw.get("has_dues") and raw.get("dues_rupees"):
            months = raw.get("dues_months")
            rate = raw.get("interest_rate_pct_per_year")
            dues = {"trader_id": "T01", "trader_name": raw.get("trader_name") or "trader",
                    "principal_rupees": raw["dues_rupees"], "rate_pa": rate / 100 if rate else None,
                    "days_outstanding": int(months * 30) if months else 90}
        return {"transcript": h.transcript, "english": h.english, "draft_lot": draft, "draft_dues": dues,
                "checks": [c.__dict__ for c in h.checks], "unconfirmed": h.unconfirmed, "model": voice.last_model}

    def pending(v: CaseView) -> dict | None:
        """What the agent is waiting on from the farmer (or operator), with the exact gate and amount."""
        if v.state is State.DRAFT:
            gates = [Gate.SHARE_LOT] + ([Gate.RECORD_DUES] if v.dues else [])
            return {"kind": "consent", "gates": [g.value for g in gates], "amount_paise": None}
        if v.state is State.AWAITING_FARMER:
            opts = [{"n": i + 1, "bid_id": r["bid_id"], "buyer_name": r["buyer_name"], "net_per_qtl": r["net_per_qtl"],
                     "price_per_qtl": r["price_per_qtl"], "amount_paise": agent.amount_for(v.case_id, "sell", r["bid_id"])}
                    for i, r in enumerate(v.ranking[:3])]
            store = None
            if v.recommendation and v.recommendation.get("store_available"):
                store = {"amount_paise": agent.amount_for(v.case_id, "store"), "needs_operator_cosign": True,
                         "operator_signed": any(a["by"] == "operator" and a["gate"] == "store_and_pledge"
                                                and a["approval_id"] not in v.used_approval_ids for a in v.approvals)}
            return {"kind": "choose", "options": opts, "store": store,
                    "recommended": (v.recommendation or {}).get("action")}
        if v.state is State.AWAITING_PAYOUT_OK:
            return {"kind": "payout", "gates": ["release_payout"], "amount_paise": v.settlement["farmer_paise"],
                    "to_farmer_paise": v.settlement["farmer_paise"], "to_trader_paise": 0}
        if v.state is State.AWAITING_LOAN_PAYOUT_OK:
            # the approval binds the whole loan; the farmer is shown what reaches him and what clears the trader
            return {"kind": "loan_payout", "gates": ["release_payout"], "amount_paise": v.loan["amount_paise"],
                    "to_farmer_paise": v.loan["farmer_paise"], "to_trader_paise": v.loan["trader_paise"]}
        return None


    def apply_reply(cid: str, r: ReplyIn) -> CaseView:
        v = get(cid)
        p = pending(v)
        if p is None:
            raise ValueError("nothing is waiting for your answer right now")
        with lock:
            if r.intent == "no":
                agent._emit(v, ("said", "farmer", {"kn": r.utterance or "ಬೇಡ", "en": "farmer said no"}))
                return agent.view(cid)
            if p["kind"] in ("consent", "payout", "loan_payout"):
                if r.intent != "yes":
                    raise ValueError("please answer yes or no")
                for g in p["gates"]:
                    agent.approve(cid, Gate(g), p["amount_paise"], "farmer", r.channel, r.utterance)
            elif p["kind"] == "choose":
                if r.intent == "store":
                    s = p["store"]
                    if not s:
                        raise ValueError("storage is not offered for this lot")
                    agent.approve(cid, Gate.STORE_AND_PLEDGE, s["amount_paise"], "farmer", r.channel, r.utterance)
                    try:
                        agent.choose(cid, "store")
                    except ApprovalNeeded:
                        pass  # waits for the Cafe operator's co-sign; the farmer's yes is recorded
                else:
                    n = r.option or 1
                    opt = next((o for o in p["options"] if o["n"] == n), None)
                    if opt is None:
                        raise ValueError("no such option")
                    agent.approve(cid, Gate.ACCEPT_SALE, opt["amount_paise"], "farmer", r.channel, r.utterance)
                    agent.choose(cid, "sell", opt["bid_id"])
        return run(cid)

    @app.post("/api/cases/{cid}/reply")
    def reply(cid: str, body: ReplyIn):
        return case_out(apply_reply(cid, body))

    @app.post("/api/cases/{cid}/reply/voice")
    async def reply_voice(cid: str, audio: UploadFile = File(...)):
        if voice is None:
            raise HTTPException(503, {"code": "VOICE_OFF", "message": "voice disabled"})
        v = get(cid)
        q = v.last_message_en or "Shall I go ahead?"
        heard = voice.hear_intent(await audio.read(), q, audio.content_type or "audio/webm")
        if heard["intent"] in ("unclear", "question"):
            return {"heard": heard, "case": case_out(v)}
        r = ReplyIn(intent=heard["intent"] if heard["intent"] != "choose_option" else "choose_option",
                    option=heard.get("option_number"), channel="voice", utterance=heard["transcript"])
        return {"heard": heard, "case": case_out(apply_reply(cid, r))}

    @app.get("/api/cases")
    def list_cases():
        out = []
        for cid, farmer, at in agent.store.list_cases():
            v = agent.view(cid)
            out.append({"case_id": cid, "farmer_id": farmer, "created_at": at, "state": v.state.value,
                        "crop": v.lot.crop if v.lot else None, "quantity_qtl": v.lot.quantity_qtl if v.lot else None,
                        "home_mandi": v.lot.home_mandi if v.lot else None, "has_dues": v.dues is not None,
                        "waiting_on": (pending(v) or {}).get("kind")})
        return out

    @app.get("/api/cases/{cid}")
    def case(cid: str):
        return case_out(run(cid))

    def case_out(v: CaseView) -> dict:
        d = v.model_dump(mode="json")
        d["pending"] = pending(v)
        d["terminal"] = v.state in TERMINAL
        return d

    # ------------------------------------------------------------------ JanAI Cafe operator


    @app.post("/api/cases/{cid}/operator/cosign")
    def cosign(cid: str, body: CosignIn):
        v = get(cid)
        p = pending(v)
        if not p or p["kind"] != "choose" or not p.get("store"):
            raise ValueError("no loan waiting for a co-sign")
        with lock:
            agent.approve(cid, Gate.STORE_AND_PLEDGE, p["store"]["amount_paise"], "operator", "cafe", body.operator_id)
            farmer_yes = any(a["by"] == "farmer" and a["gate"] == "store_and_pledge"
                             and a["approval_id"] not in v.used_approval_ids for a in agent.view(cid).approvals)
            if farmer_yes:
                agent.choose(cid, "store")
        return case_out(run(cid))

    @app.post("/api/cases/{cid}/relist")
    def relist(cid: str):
        with lock:
            agent.relist_from_storage(cid)
        return case_out(run(cid))

    # ------------------------------------------------------------------ buyers (privacy-filtered)

    @app.get("/api/buyer/lots")
    def buyer_lots():
        lots = []
        for cid, _f, _at in agent.store.list_cases():
            v = agent.view(cid)
            if v.state is State.BIDDING and v.lot:
                lots.append({"lot_id": cid, "crop": v.lot.crop, "quantity_qtl": v.lot.quantity_qtl,
                             "grade": v.lot.grade, "area": f"near {v.lot.home_mandi}",
                             "bids_close_at": v.bid_round_closes_at})
        return lots  # never: farmer id, village, phone, dues, trader, other bids


    @app.post("/api/buyer/lots/{cid}/bids")
    def place_bid(cid: str, body: BidIn):
        from bele.geo import MANDIS, farm_to_mandi_km

        v = get(cid)
        if v.state is not State.BIDDING:
            raise ValueError("bidding is closed for this lot")
        if body.mandi not in MANDIS:
            raise ValueError("unknown delivery mandi")
        bid = {"bid_id": f"{cid}-web-{uuid.uuid4().hex[:6]}", "buyer_id": "W" + uuid.uuid4().hex[:5],
               "buyer_name": body.buyer_name, "buyer_kind": body.buyer_kind, "mandi": body.mandi,
               "price_per_qtl": body.price_per_qtl, "quantity_qtl": min(body.quantity_qtl, v.lot.quantity_qtl),
               "distance_km": round(farm_to_mandi_km(v.lot.home_mandi, body.mandi), 1),
               "payment_delay_days": body.payment_delay_days, "pickup_by_buyer": body.pickup_by_buyer, "firm": True}
        with lock:
            agent._emit(v, ("bid_received", f"buyer:{bid['buyer_id']}", bid, False))
        return {"ok": True, "bid_id": bid["bid_id"], "sealed": True}

    # ------------------------------------------------------------------ demo controls (labelled in the UI)


    @app.post("/api/demo/advance")
    def advance(body: AdvanceIn):
        clock.advance(body.minutes)
        with lock:
            for cid, _f, _at in agent.store.list_cases():
                if agent.view(cid).state not in TERMINAL:
                    agent.run(cid)
        return {"now": clock.now().isoformat(), "demo_offset_min": clock.offset.total_seconds() / 60}


    @app.post("/api/demo/fail-next")
    def fail_next(body: FailIn):
        if body.kind not in {"buyer_backout", "truck_cancel", "loan_reject", "payment_late"}:
            raise ValueError("unknown failure")
        failures.forced.add(body.kind)
        return {"armed": sorted(failures.forced)}

    # ------------------------------------------------------------------ speech out


    @app.post("/api/tts")
    def tts(body: SpeakIn):
        if voice is None:
            raise HTTPException(503, {"code": "VOICE_OFF", "message": "voice disabled"})
        return Response(voice.speak(body.text), media_type="audio/wav")

    @app.get("/api/evidence")
    def evidence():
        import json

        def newest(pattern: str):
            files = sorted(EVIDENCE.glob(pattern))
            return (files[-1].name, json.loads(files[-1].read_text())) if files else (None, None)

        f_name, f = newest("R-forecast_maize_*.json")
        w_name, w = newest("R-where-when_maize_*.json")
        h_name, h = newest("H-agent_seed2026_*.json")
        v_name, vv = newest("E-voice-rescore_*.json")
        if vv is None:
            v_name, vv = newest("E-voice_*.json")
        return {"forecast": {"file": f_name, "by_horizon_weeks": f and f["by_horizon_weeks"]},
                "where": {"file": w_name, **({k: w["where"][k] for k in ("mean_gain_per_qtl", "median_gain_per_qtl",
                                                                        "mean_gain_per_lot", "share_weeks_better_elsewhere",
                                                                        "farmer_weeks")} if w else {})},
                "when": {"file": w_name, **(w["when"]["held_out_2015_2017"] if w else {})},
                "agent": {"file": h_name, **({k: h[k] for k in ("cases", "outcomes", "approval_attacks",
                                                               "approval_attacks_refused", "invariant_violations",
                                                               "failures_injected_and_recovered")} if h else {})},
                "voice": {"file": v_name, **({k: vv.get(k) for k in ("n", "errors", "completed", "lots_fully_correct",
                                                                    "wrong_fields", "wrong_fields_flagged_by_checker")}
                                             if vv else {})}}

    if WEB_DIST.exists():
        app.mount("/assets", StaticFiles(directory=WEB_DIST / "assets"), name="assets")

        @app.get("/{path:path}")
        def spa(path: str):
            f = WEB_DIST / path
            if path and f.is_file():
                return FileResponse(f)
            return FileResponse(WEB_DIST / "index.html")

    return app


def _safe(fn):
    try:
        fn()
    except Exception as e:  # pragma: no cover
        log.warning("warmup failed: %s", e)

