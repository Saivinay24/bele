"""HTTP API for the three surfaces (farmer phone, buyer portal, JanAI Cafe console) and the case file.

The farmer never picks a "gate" or types an amount: the server knows what it is waiting for (`pending`), so
a voice "ಹೌದು" or a tap on "Yes" is bound to exactly that action and amount.

Who may do what (every key is signed by the server; nothing is taken on the client's word):
  farmer    one key per lot, returned once when the lot is created. Reads his case, answers, voice replies.
  operator  the JanAI Cafe. Sees every case, co-signs loans, re-lists stored crop, onboards buyers.
  buyer     onboarded by the Cafe. Sees open lots (crop, quantity, area only) and places one sealed bid per lot.
  demo      stage controls (skip the clock, inject a failure). Exist only when BELE_DEMO=1.
"""

from __future__ import annotations

import hashlib
import hmac
import logging
import os
import re
import secrets
import threading
import time
import uuid
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, field_validator

from bele import constants as C
from bele.adapters.simulated import TRADERS, FailurePlan, PriceBook
from bele.agent.case import TERMINAL, CaseView, DuesIn, Lot, State
from bele.agent.messages import CROP_KN
from bele.agent.orchestrator import Agent, ApprovalNeeded, Clock
from bele.domain.approvals import Gate
from bele.geo import MANDIS
from bele.repos.store import ServerStore
from bele.wiring import build_agent, demo_price_book, illustrative_price_book

log = logging.getLogger("bele")
ROOT = Path(__file__).resolve().parents[3]
DATA = ROOT / "data"
EVIDENCE = ROOT / "evidence"
WEB_DIST = ROOT / "web" / "dist"
FAILURE_KINDS = {"buyer_backout", "truck_cancel", "loan_reject", "payment_late"}


def load_dotenv(path: Path) -> None:
    """KEY=VALUE lines from .env into the environment, never overriding what is already set. The README's
    one command then has voice on when the key is in .env (it used to be silently off)."""
    if not path.is_file():
        return
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        k = k.strip().removeprefix("export ").strip()
        os.environ.setdefault(k, v.strip().strip('"').strip("'"))


class WallClock(Clock):
    """Real time plus a demo offset, so a 4 hour bid round can be skipped on stage (labelled in the UI).
    The offset is saved, so a restart does not send event times backwards."""

    def __init__(self, server: ServerStore | None = None) -> None:
        super().__init__()
        self.server = server
        saved = server.get("demo_offset_min") if server else None
        self.offset = timedelta(minutes=float(saved)) if saved else timedelta(0)

    def now(self) -> datetime:
        return datetime.now().replace(microsecond=0) + self.offset

    def advance(self, minutes: float) -> None:
        self.offset += timedelta(minutes=minutes)
        if self.server:
            self.server.put("demo_offset_min", str(self.offset.total_seconds() / 60))


class Keys:
    """Signed role keys: `<role>.<subject>.<hmac>`. The server keeps one secret; a key cannot be forged or
    moved to another lot or role without it."""

    def __init__(self, secret: bytes, operators: set[str]) -> None:
        self.secret, self.operators = secret, operators

    def _sig(self, msg: str) -> str:
        return hmac.new(self.secret, msg.encode(), hashlib.sha256).hexdigest()[:32]

    def issue(self, role: str, subject: str) -> str:
        return f"{role}.{subject}.{self._sig(f'{role}:{subject}')}"

    def read(self, token: str | None) -> tuple[str, str] | None:
        if not token or token.count(".") < 2:
            return None
        role, rest = token.split(".", 1)
        subject, sig = rest.rsplit(".", 1)
        if not hmac.compare_digest(sig, self._sig(f"{role}:{subject}")):
            return None
        if role == "operator" and subject not in self.operators:
            return None
        return role, subject

    def public_lot_id(self, case_id: str) -> str:
        """What buyers see instead of the case id, so a buyer's lot id opens nothing else."""
        return "P" + self._sig(f"lot:{case_id}")[:10].upper()


def _price_book_and_ranges():
    folder = DATA / "raw" / "maize"
    if folder.exists() and any(folder.glob("*.csv")):
        from bele.forecast.data import load

        df = load(folder, "maize")
        pb = PriceBook.from_agmarknet(df, "maize").merged(illustrative_price_book())
        try:
            from bele.forecast.service import ChronosRanges

            ranges = ChronosRanges({"maize": df}, EVIDENCE)
        except Exception as e:  # forecast extra not installed
            log.warning("forecast disabled: %s", e)
            ranges = _NoRanges()
        return pb, ranges
    return demo_price_book("illustrative demo prices (data not downloaded)"), _NoRanges()


class _NoRanges:
    def ranges(self, crop, mandi):
        return None


_NAME = re.compile(r"^[\w .,'()&\-ಀ-೿]+$")


class LotIn(BaseModel):
    crop: str
    quantity_qtl: float = Field(ge=C.LOT_QTL_MIN, le=C.LOT_QTL_MAX)
    ready_date: str | None = Field(default=None, max_length=40)
    grade: str | None = Field(default=None, max_length=20)
    home_mandi: str
    village_cluster: str = Field(min_length=1, max_length=60)
    reserve_price_per_qtl: float | None = Field(default=None, gt=0, le=100000)

    @field_validator("crop")
    @classmethod
    def _crop(cls, v: str) -> str:
        if v not in C.CROPS:
            raise ValueError(f"crop must be one of {', '.join(C.CROPS)}")
        return v

    @field_validator("home_mandi")
    @classmethod
    def _mandi(cls, v: str) -> str:
        if v not in MANDIS:
            raise ValueError(f"home mandi must be one of {', '.join(MANDIS)}")
        return v


class DuesInApi(BaseModel):
    trader_id: str
    trader_name: str = Field(min_length=1, max_length=60)
    principal_rupees: float = Field(gt=0, le=C.MAX_DUES_RUPEES)
    rate_pa: float | None = Field(default=None, ge=0, le=C.MAX_TRADER_RATE_PA)
    days_outstanding: int = Field(ge=0, le=3650)

    @field_validator("trader_id")
    @classmethod
    def _trader(cls, v: str) -> str:
        if v not in TRADERS:
            raise ValueError("unknown trader; the Cafe registers traders first")
        return v

    @field_validator("trader_name")
    @classmethod
    def _tname(cls, v: str) -> str:
        if not _NAME.match(v):
            raise ValueError("name has characters Bele cannot read aloud")
        return v


class ListingIn(BaseModel):
    farmer_id: str = Field(min_length=1, max_length=40)
    lot: LotIn
    dues: DuesInApi | None = None
    utterance: str = Field(default="", max_length=500)


class ReplyIn(BaseModel):
    """A tap from the farmer's phone. The channel is always "tap" and the words logged are the button's own:
    a client cannot claim a voice yes or put words in his mouth (the voice route records what was heard)."""

    intent: str  # yes | no | choose_option | store
    option: int | None = None


class BuyerIn(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    kind: str = "trader"
    mandi: str

    @field_validator("name")
    @classmethod
    def _name(cls, v: str) -> str:
        if not _NAME.match(v):
            raise ValueError("letters, numbers, spaces and . , ' ( ) & - only")
        return v.strip()

    @field_validator("kind")
    @classmethod
    def _kind(cls, v: str) -> str:
        if v not in C.BUYER_KINDS:
            raise ValueError(f"kind must be one of {', '.join(C.BUYER_KINDS)}")
        return v

    @field_validator("mandi")
    @classmethod
    def _mandi(cls, v: str) -> str:
        if v not in MANDIS:
            raise ValueError("unknown mandi")
        return v


class BidIn(BaseModel):
    mandi: str
    price_per_qtl: float = Field(gt=0, lt=100000)
    quantity_qtl: float = Field(gt=0, le=C.LOT_QTL_MAX)
    payment_delay_days: int = Field(ge=0, le=60)
    pickup_by_buyer: bool = False


class AdvanceIn(BaseModel):
    minutes: float = Field(gt=0, le=60 * 24 * 120)


class FailIn(BaseModel):
    kind: str  # buyer_backout | truck_cancel | loan_reject | payment_late
    case_id: str | None = None  # only this lot; else the next lot that reaches that step


class SpeakIn(BaseModel):
    text: str = Field(min_length=1, max_length=1200)


TAP_WORDS = {"yes": "ಹೌದು", "no": "ಬೇಡ", "store": "ಗೋದಾಮಿನಲ್ಲಿ ಇಡಿ", "payout": "ಹೌದು, ಕಳಿಸಿ"}
DEMO_BUYER = ("Shiva Agro Traders", "trader", "Davangere")


def create_app(db_url: str | None = None, *, price_book: PriceBook | None = None, ranges: Any = None,
               voice_enabled: bool | None = None, demo: bool | None = None) -> FastAPI:
    """Build the app. Tests inject a price book and fixed ranges (no model load) and switch voice off."""
    load_dotenv(ROOT / ".env")
    demo_on = demo if demo is not None else os.environ.get("BELE_DEMO", "0") == "1"
    app = FastAPI(title="Bele", version="0.4.0")
    origins = os.environ.get("BELE_CORS", "http://localhost:5173").split(",")
    app.add_middleware(CORSMiddleware, allow_origins=origins, allow_methods=["*"], allow_headers=["*"])
    if price_book is None or ranges is None:
        pb, ranges = _price_book_and_ranges()
    else:
        pb = price_book
    failures = FailurePlan()
    db = db_url or os.environ.get("BELE_DB", f"sqlite:///{ROOT / 'bele.sqlite3'}")
    agent: Agent = build_agent(db, int(os.environ.get("BELE_SEED", "2026")), failures, pb, ranges, None)
    server = ServerStore(agent.store.engine)
    clock = WallClock(server)
    agent.clock = clock
    secret = os.environ.get("BELE_SECRET") or server.get("secret")
    if not secret:
        secret = secrets.token_hex(32)
        server.put("secret", secret)
    operators = {o.strip() for o in os.environ.get("BELE_OPERATORS", "cafe-davangere-01").split(",") if o.strip()}
    keys = Keys(secret.encode(), operators)
    lock = threading.RLock()
    voice = None
    if (voice_enabled if voice_enabled is not None else True) and os.environ.get("GEMINI_API_KEY"):
        from bele.voice.gemini import Gemini

        voice = Gemini(os.environ["GEMINI_API_KEY"], cache_dir=DATA / "voice_cache")
    app.state.agent, app.state.clock, app.state.failures, app.state.voice = agent, clock, failures, voice
    app.state.keys, app.state.demo = keys, demo_on

    if not isinstance(ranges, _NoRanges):
        # warm the model in the background so the first options step is fast
        threading.Thread(target=lambda: _safe(lambda: ranges.ranges("maize", "Davangere")), daemon=True).start()

    @app.middleware("http")
    async def timing(request: Request, call_next):
        t0 = time.perf_counter()
        resp = await call_next(request)
        ms = (time.perf_counter() - t0) * 1000
        resp.headers["x-elapsed-ms"] = f"{ms:.1f}"
        # method, path, status, time only: never bodies or keys (they carry names, phone numbers and debts)
        log.info("%s %s %s %.1fms", request.method, request.url.path, resp.status_code, ms)
        return resp

    def err(status: int, code: str, message: str, **extra) -> JSONResponse:
        return JSONResponse({"error": {"code": code, "message": message, **extra}}, status_code=status)

    @app.exception_handler(ValueError)
    async def bad_request(_req: Request, exc: ValueError):
        return err(400, "BAD_REQUEST", str(exc))

    @app.exception_handler(RequestValidationError)
    async def invalid(_req: Request, exc: RequestValidationError):
        fields = [{"field": ".".join(str(x) for x in e["loc"][1:]), "message": e["msg"]} for e in exc.errors()]
        first = fields[0] if fields else {"field": "", "message": "invalid input"}
        return err(422, "INVALID_INPUT", f"{first['field']}: {first['message']}", fields=fields)

    @app.exception_handler(HTTPException)
    async def http_error(_req: Request, exc: HTTPException):
        d = exc.detail if isinstance(exc.detail, dict) else {"code": "HTTP_ERROR", "message": str(exc.detail)}
        return JSONResponse({"error": d}, status_code=exc.status_code)

    @app.exception_handler(KeyError)
    async def not_found(_req: Request, exc: KeyError):
        # the store raises KeyError for an unknown case id, from any route; one 404 shape for all of them
        return err(404, "NOT_FOUND", "no such lot")

    @app.exception_handler(ApprovalNeeded)
    async def need_yes(_req: Request, exc: ApprovalNeeded):
        return err(409, "APPROVAL_NEEDED", exc.reason)

    # ------------------------------------------------------------------ who is calling

    def caller(request: Request) -> tuple[str, str] | None:
        h = request.headers.get("authorization", "")
        tok = h[7:].strip() if h.lower().startswith("bearer ") else request.headers.get("x-bele-key")
        return keys.read(tok)

    def need(request: Request, *roles: str, case_id: str | None = None) -> tuple[str, str]:
        who = caller(request)
        if who is None:
            raise HTTPException(401, {"code": "UNAUTHENTICATED", "message": "a Bele key is needed for this"})
        role, subject = who
        if role not in roles or (role == "farmer" and case_id is not None and subject != case_id):
            raise HTTPException(403, {"code": "FORBIDDEN", "message": f"a {role} key cannot do this"})
        return who

    def need_demo(request: Request) -> None:
        if not demo_on:
            raise HTTPException(404, {"code": "NOT_FOUND", "message": "demo controls are off (BELE_DEMO=1 turns them on)"})
        need(request, "demo")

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
                "voice": voice is not None, "forecast": not isinstance(ranges, _NoRanges), "demo_controls": demo_on,
                "price_reference": pb.source("maize")}

    @app.get("/api/meta")
    def meta():
        return {"crops": {k: {"kannada": CROP_KN.get(k, k), "storable": v.storable, "price_source": pb.source(k),
                              "forecast": k == "maize" and not isinstance(ranges, _NoRanges)}
                          for k, v in C.CROPS.items()},
                "mandis": list(MANDIS), "traders": {k: {"name": t["name"], "mandi": t["mandi"]} for k, t in TRADERS.items()},
                "buyer_kinds": list(C.BUYER_KINDS), "price_reference": pb.source("maize"),
                "simulated_systems": ["buyer network (invites and their bids)", "trader last look", "transport",
                                      "warehouse + eNWR", "pledge loan", "settlement / escrow"]}

    # ------------------------------------------------------------------ farmer

    @app.post("/api/cases")
    def create_case(body: ListingIn):
        lot = Lot(**body.lot.model_dump())
        dues = DuesIn(**body.dues.model_dump()) if body.dues else None
        with lock:
            cid = agent.new_case(body.farmer_id, lot, dues, body.utterance)
        out = case_out(run(cid))
        out["farmer_key"] = keys.issue("farmer", cid)  # shown once, kept on his phone
        return out

    @app.post("/api/voice/listing")
    async def voice_listing(audio: UploadFile = File(...), home_mandi: str = Form("Davangere"),
                            village_cluster: str = Form("Mayakonda")):
        if voice is None:
            raise HTTPException(503, {"code": "VOICE_OFF", "message": "set GEMINI_API_KEY in .env to enable voice"})
        if home_mandi not in MANDIS:
            raise ValueError("unknown home mandi")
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
                     "price_per_qtl": r["price_per_qtl"], "cash_paise": r.get("cash_paise"),
                     "payment_delay_days": r["payment_delay_days"], "below_reserve": r.get("below_reserve", False),
                     "amount_paise": agent.amount_for(v.case_id, "sell", r["bid_id"])}
                    for i, r in enumerate(v.ranking[:3])]
            store = None
            if v.recommendation and v.recommendation.get("store_available"):
                store = {"amount_paise": agent.amount_for(v.case_id, "store"), "needs_operator_cosign": True,
                         "operator_signed": any(a["by"] == "operator" and a["gate"] == "store_and_pledge"
                                                and a["approval_id"] not in v.used_approval_ids for a in v.approvals)}
            return {"kind": "choose", "options": opts, "store": store,
                    "recommended": (v.recommendation or {}).get("action"),
                    "reserve_price_per_qtl": v.lot.reserve_price_per_qtl if v.lot else None}
        if v.state is State.AWAITING_PAYOUT_OK:
            s = v.settlement
            to_trader = sum(p["paise"] for p in s["payouts"] if p["to"].startswith("trader:"))
            return {"kind": "payout", "gates": ["release_payout"], "amount_paise": s["farmer_paise"],
                    "to_farmer_paise": s["farmer_paise"], "to_trader_paise": to_trader,
                    "still_owed_paise": s.get("dues_carried_forward_paise", 0)}
        if v.state is State.AWAITING_LOAN_PAYOUT_OK:
            # the approval binds the whole loan; the farmer is shown what reaches him and what clears the trader
            return {"kind": "loan_payout", "gates": ["release_payout"], "amount_paise": v.loan["amount_paise"],
                    "to_farmer_paise": v.loan["farmer_paise"], "to_trader_paise": v.loan["trader_paise"],
                    "still_owed_paise": v.loan.get("trader_still_owed_paise", 0)}
        return None

    def apply_reply(cid: str, r: ReplyIn, channel: str, heard: str | None = None) -> CaseView:
        if r.intent not in ("yes", "no", "choose_option", "store"):
            raise ValueError("answer yes, no, an option number, or store")
        v = get(cid)
        p = pending(v)
        if p is None:
            raise ValueError("nothing is waiting for your answer right now")

        def words(key: str) -> str:
            return heard if heard is not None else TAP_WORDS.get(key, key)

        with lock:
            if r.intent == "no":
                agent._emit(v, ("said", "farmer", {"kn": words("no"), "en": "farmer said no", "channel": channel}))
                return agent.view(cid)
            if p["kind"] in ("consent", "payout", "loan_payout"):
                if r.intent != "yes":
                    raise ValueError("please answer yes or no")
                key = "payout" if p["kind"] != "consent" else "yes"
                for g in p["gates"]:
                    agent.approve(cid, Gate(g), p["amount_paise"], "farmer", channel, words(key))
            elif p["kind"] == "choose":
                if r.intent == "store":
                    s = p["store"]
                    if not s:
                        raise ValueError("storage is not offered for this lot")
                    agent.approve(cid, Gate.STORE_AND_PLEDGE, s["amount_paise"], "farmer", channel, words("store"))
                    try:
                        agent.choose(cid, "store")
                    except ApprovalNeeded:
                        pass  # waits for the Cafe operator's co-sign; the farmer's yes is recorded
                elif r.intent == "choose_option" and r.option is not None:
                    opt = next((o for o in p["options"] if o["n"] == r.option), None)
                    if opt is None:
                        raise ValueError(f"no option {r.option}; say 1 to {len(p['options'])}")
                    agent.approve(cid, Gate.ACCEPT_SALE, opt["amount_paise"], "farmer", channel, words(str(r.option)))
                    agent.choose(cid, "sell", opt["bid_id"])
                else:
                    # a bare yes must not sell to whoever happens to be first: he names the buyer
                    raise ValueError(f"say which option, 1 to {len(p['options'])}" + (", or store" if p["store"] else ""))
        return run(cid)

    @app.post("/api/cases/{cid}/reply")
    def reply(cid: str, body: ReplyIn, request: Request):
        need(request, "farmer", case_id=cid)
        return case_out(apply_reply(cid, body, "tap"))

    @app.post("/api/cases/{cid}/reply/voice")
    async def reply_voice(cid: str, request: Request, audio: UploadFile = File(...)):
        need(request, "farmer", case_id=cid)
        if voice is None:
            raise HTTPException(503, {"code": "VOICE_OFF", "message": "voice disabled"})
        v = get(cid)
        q = v.last_message_en or "Shall I go ahead?"
        heard = voice.hear_intent(await audio.read(), q, audio.content_type or "audio/webm")
        if heard["intent"] in ("unclear", "question"):
            return {"heard": heard, "case": case_out(v)}
        r = ReplyIn(intent=heard["intent"], option=heard.get("option_number"))
        try:
            return {"heard": heard, "case": case_out(apply_reply(cid, r, "voice", heard["transcript"][:200]))}
        except ValueError as e:
            return {"heard": heard, "note": str(e), "case": case_out(get(cid))}

    @app.get("/api/cases")
    def list_cases(request: Request):
        need(request, "operator")
        out = []
        for cid, farmer, at in agent.store.list_cases():
            v = agent.view(cid)
            out.append({"case_id": cid, "farmer_id": farmer, "created_at": at, "state": v.state.value,
                        "crop": v.lot.crop if v.lot else None, "quantity_qtl": v.lot.quantity_qtl if v.lot else None,
                        "home_mandi": v.lot.home_mandi if v.lot else None, "has_dues": v.dues is not None,
                        "waiting_on": (pending(v) or {}).get("kind")})
        return out

    @app.get("/api/cases/{cid}")
    def case(cid: str, request: Request):
        need(request, "farmer", "operator", case_id=cid)
        return case_out(run(cid))

    def case_out(v: CaseView) -> dict:
        d = v.model_dump(mode="json")
        d["pending"] = pending(v)
        d["terminal"] = v.state in TERMINAL
        return d

    # ------------------------------------------------------------------ JanAI Cafe operator

    @app.post("/api/cases/{cid}/operator/cosign")
    def cosign(cid: str, request: Request):
        _, operator_id = need(request, "operator")
        v = get(cid)
        p = pending(v)
        if not p or p["kind"] != "choose" or not p.get("store"):
            raise ValueError("no loan waiting for a co-sign")
        with lock:
            agent.approve(cid, Gate.STORE_AND_PLEDGE, p["store"]["amount_paise"], "operator", "cafe", operator_id)
            farmer_yes = any(a["by"] == "farmer" and a["gate"] == "store_and_pledge"
                             and a["approval_id"] not in v.used_approval_ids for a in agent.view(cid).approvals)
            if farmer_yes:
                agent.choose(cid, "store")
        return case_out(run(cid))

    @app.post("/api/cases/{cid}/relist")
    def relist(cid: str, request: Request):
        need(request, "farmer", "operator", case_id=cid)
        get(cid)
        with lock:
            agent.relist_from_storage(cid)
        return case_out(run(cid))

    @app.post("/api/operator/buyers")
    def register_buyer(body: BuyerIn, request: Request):
        _, operator_id = need(request, "operator")
        if server.buyer_by_name(body.name):
            raise ValueError("a buyer with this name is already registered")
        bid = "W" + uuid.uuid4().hex[:7].upper()
        server.add_buyer(bid, body.name, body.kind, body.mandi, operator_id, clock.now())
        return {"buyer_id": bid, "name": body.name, "kind": body.kind, "buyer_key": keys.issue("buyer", bid)}

    # ------------------------------------------------------------------ buyers (privacy-filtered)

    def open_lots() -> dict[str, CaseView]:
        out = {}
        for cid, _f, _at in agent.store.list_cases():
            v = agent.view(cid)
            if v.state is State.BIDDING and v.lot:
                out[keys.public_lot_id(cid)] = v
        return out

    @app.get("/api/buyer/me")
    def buyer_me(request: Request):
        _, bid = need(request, "buyer")
        b = server.buyer(bid)
        if b is None:
            raise HTTPException(403, {"code": "FORBIDDEN", "message": "buyer not registered"})
        return {"buyer_id": bid, "name": b["name"], "kind": b["kind"], "mandi": b["mandi"]}

    @app.get("/api/buyer/lots")
    def buyer_lots(request: Request):
        need(request, "buyer")
        lots = []
        for pid, v in open_lots().items():
            lots.append({"lot_id": pid, "crop": v.lot.crop, "quantity_qtl": v.lot.quantity_qtl,
                         "grade": v.lot.grade, "area": f"near {v.lot.home_mandi}",
                         "bids_close_at": v.bid_round_closes_at})
        return lots  # never: case id, farmer id, village, phone, dues, trader, other bids

    @app.post("/api/buyer/lots/{lot_id}/bids")
    def place_bid(lot_id: str, body: BidIn, request: Request):
        from bele.geo import farm_to_mandi_km

        _, buyer_id = need(request, "buyer")
        buyer = server.buyer(buyer_id)
        if buyer is None:
            raise HTTPException(403, {"code": "FORBIDDEN", "message": "buyer not registered"})
        v = open_lots().get(lot_id)
        if v is None:
            raise HTTPException(404, {"code": "NOT_FOUND", "message": "no lot open for bids with this id"})
        if body.mandi not in MANDIS:
            raise ValueError("unknown delivery mandi")
        if body.quantity_qtl > v.lot.quantity_qtl:
            raise ValueError(f"the lot is {v.lot.quantity_qtl:g} quintal; bid for that much or less")
        ref = pb.reference(v.lot.crop, body.mandi)
        if ref is None:
            raise ValueError("no reference price for this crop at this mandi; the Cafe confirms such bids by phone")
        lo, hi = C.BID_PRICE_BAND
        if not (lo * ref <= body.price_per_qtl <= hi * ref):
            raise ValueError(f"Rs {body.price_per_qtl:g} is far from the market (about Rs {ref:,.0f} a quintal at "
                             f"{body.mandi}); the Cafe confirms such bids by phone")
        replaced = any(b["buyer_id"] == buyer_id for b in v.bids)
        bid = {"bid_id": f"{v.case_id}-w-{uuid.uuid4().hex[:6]}", "buyer_id": buyer_id,
               "buyer_name": buyer["name"], "buyer_kind": buyer["kind"], "mandi": body.mandi,
               "price_per_qtl": body.price_per_qtl, "quantity_qtl": body.quantity_qtl,
               "distance_km": round(farm_to_mandi_km(v.lot.home_mandi, body.mandi), 1),
               "payment_delay_days": body.payment_delay_days, "pickup_by_buyer": body.pickup_by_buyer, "firm": True}
        with lock:
            agent._emit(agent.view(v.case_id), ("bid_received", f"buyer:{buyer_id}", bid, False))
        return {"ok": True, "bid_id": bid["bid_id"].split("-w-")[1], "sealed": True, "replaced_your_earlier_bid": replaced}

    # ------------------------------------------------------------------ demo controls (BELE_DEMO=1 only)

    @app.post("/api/demo/session")
    def demo_session():
        """The single-screen stage demo plays the farmer, the Cafe and a buyer at once, so it is handed the Cafe's
        and one buyer's keys. Farmer keys are never handed out here: only the phone that listed a lot holds its key."""
        if not demo_on:
            raise HTTPException(404, {"code": "NOT_FOUND", "message": "demo controls are off (BELE_DEMO=1 turns them on)"})
        op = sorted(operators)[0]
        b = server.buyer_by_name(DEMO_BUYER[0])
        if b is None:
            server.add_buyer("WDEMO001", *DEMO_BUYER, op, clock.now())
            b = server.buyer("WDEMO001")
        return {"operator_key": keys.issue("operator", op), "operator_id": op, "demo_key": keys.issue("demo", "stage"),
                "buyer_key": keys.issue("buyer", b["buyer_id"]), "buyer": {"name": b["name"], "mandi": b["mandi"]}}

    @app.post("/api/demo/advance")
    def advance(body: AdvanceIn, request: Request):
        need_demo(request)
        clock.advance(body.minutes)
        with lock:
            for cid, _f, _at in agent.store.list_cases():
                if agent.view(cid).state not in TERMINAL:
                    agent.run(cid)
        return {"now": clock.now().isoformat(), "demo_offset_min": clock.offset.total_seconds() / 60}

    @app.post("/api/demo/fail-next")
    def fail_next(body: FailIn, request: Request):
        need_demo(request)
        if body.kind not in FAILURE_KINDS:
            raise ValueError("unknown failure")
        if body.case_id is not None:
            get(body.case_id)
        failures.forced.add(f"{body.kind}@{body.case_id}" if body.case_id else body.kind)
        return {"armed": sorted(failures.forced)}

    # ------------------------------------------------------------------ speech out

    @app.post("/api/tts")
    def tts(body: SpeakIn, request: Request):
        need(request, "farmer", "operator", "buyer", "demo")
        if voice is None:
            raise HTTPException(503, {"code": "VOICE_OFF", "message": "voice disabled"})
        return Response(voice.speak(body.text), media_type="audio/wav")

    @app.get("/api/evidence")
    def evidence():
        return evidence_summary(EVIDENCE)

    if WEB_DIST.exists():
        app.mount("/assets", StaticFiles(directory=WEB_DIST / "assets"), name="assets")

        @app.get("/{path:path}")
        def spa(path: str):
            f = WEB_DIST / path
            if path and f.is_file() and WEB_DIST in f.resolve().parents:
                return FileResponse(f)
            return FileResponse(WEB_DIST / "index.html")

    return app


def evidence_summary(folder: Path) -> dict:
    """The numbers the Measured panel shows, read from the evidence files of record (newest of each kind).
    The agent harness is summed over the newest run of every seed, the same total the README quotes."""
    import json

    def newest(pattern: str):
        files = sorted(folder.glob(pattern))
        return (files[-1].name, json.loads(files[-1].read_text())) if files else (None, None)

    f_name, f = newest("R-forecast_maize_*.json")
    w_name, w = newest("R-where-when_maize_*.json")
    # a rescore and a full run share the "E-voice" prefix; the newest by its timestamp is the one of record
    v_files = sorted(folder.glob("E-voice*_*.json"), key=lambda p: p.stem.rsplit("_", 1)[-1])
    v_name, vv = (v_files[-1].name, json.loads(v_files[-1].read_text())) if v_files else (None, None)
    x_name, x = newest("H-http_*.json")
    by_seed: dict[str, Path] = {}
    for p in sorted(folder.glob("H-agent_seed*_*.json")):
        by_seed[p.name.split("_")[1]] = p  # sorted by time within a seed, so the last one wins
    runs = [json.loads(p.read_text()) for p in by_seed.values()]
    agent: dict[str, Any] = {}
    if runs:
        agent = {"files": sorted(p.name for p in by_seed.values()), "seeds": len(runs),
                 "cases": sum(r["cases"] for r in runs),
                 "approval_attacks": sum(r["approval_attacks"] for r in runs),
                 "approval_attacks_refused": sum(r["approval_attacks_refused"] for r in runs),
                 "attack_mix": {k: sum(r.get("attack_mix", {}).get(k, 0) for r in runs)
                                for k in sorted({k for r in runs for k in r.get("attack_mix", {})})},
                 "invariant_violations": {k: sum(r["invariant_violations"].get(k, 0) for r in runs)
                                          for k in {k for r in runs for k in r["invariant_violations"]}},
                 "recovered": sum(sum(r["failures_injected_and_recovered"].values()) for r in runs)}
    return {"forecast": {"file": f_name, "by_horizon_weeks": f and f["by_horizon_weeks"]},
            "where": {"file": w_name, **({k: w["where"][k] for k in ("mean_gain_per_qtl", "median_gain_per_qtl",
                                                                    "mean_gain_per_lot", "share_weeks_better_elsewhere",
                                                                    "farmer_weeks")} if w else {})},
            "when": {"file": w_name, **(w["when"]["held_out_2015_2017"] if w else {})},
            "agent": agent,
            "http": {"file": x_name, **({k: x[k] for k in ("probes", "held", "failed")} if x else {})},
            "voice": {"file": v_name, **({k: vv.get(k) for k in ("n", "errors", "completed", "lots_fully_correct",
                                                                "wrong_fields", "wrong_fields_flagged_by_checker", "field_counts")}
                                         if vv else {})}}


def _safe(fn):
    try:
        fn()
    except Exception as e:  # pragma: no cover
        log.warning("warmup failed: %s", e)
