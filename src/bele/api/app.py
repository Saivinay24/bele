"""HTTP API for the three surfaces (farmer phone, buyer portal, JanAI Cafe console) and the case file.

The farmer never picks a "gate" or types an amount: the server knows what it is waiting for (`pending`), so
a voice "yes" in his own language or a tap on "Yes" is bound to exactly that action and amount.

Who may do what (every key is signed by the server; nothing is taken on the client's word):
  person    a farmer's mobile number, proved by a one-time code (SMS gateway simulated). Needed to list a lot.
            The farmer id is a keyed hash of the number and comes from this key, never from the request body.
  farmer    one key per lot, returned once when the lot is created. Reads his case, answers, voice replies.
  operator  the JanAI Cafe. Sees a need-to-know view of each case (no debts, no bids, no farmer id), witnesses
            loans after the farmer's yes, re-lists stored crop, onboards buyers, records a lender's claim.
  buyer     onboarded by the Cafe. Sees open lots (crop, quantity, area only) and places one sealed bid per lot.
            Sees every shared, unsold lot near him by distance and where he could sell one (api/market.py). Sees the
            lots he won (his own bid, pay-in, delivery, and the village once the farmer has chosen him).
  transporter  onboarded by the Cafe. Sees truck jobs near his base (village cluster, mandis, crop, quintals, slot,
            distance, his hire; never who, the price, a bid or a debt), accepts, declines or cancels (api/transport.py).
  machine   a harvest machine owner onboarded by the Cafe. Sees requests and bookings for his machine (village
            cluster, mandi, crop, acres, date, distance, his hire; never who, a price, a bid or a debt), accepts,
            declines, marks done; the lot's farmer or his chosen buyer books (api/machines.py).
  demo      stage controls (skip the clock, inject a failure). Exist only when BELE_DEMO=1.
"""

from __future__ import annotations

import hashlib
import hmac
import logging
import json
import os
import re
import secrets
import threading
import time
import uuid
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from pydantic import ValidationError as PydanticValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, field_validator

from bele import constants as C
from bele.adapters.simulated import TRADERS, FailurePlan, PriceBook
from bele.agent.case import TERMINAL, CaseView, DuesIn, Lot, State
from bele.agent.orchestrator import Agent, ApprovalNeeded, Clock
from bele.agent import messages as MSG
from bele.domain import records
from bele.domain.demand import parse_week, week_start
from bele.domain.approvals import Gate
from bele.geo import MANDIS
from bele.lang import DEFAULT as DEFAULT_LANG, LANGUAGES, REGISTRY, en_messages, get as get_lang, offered as offered_langs
from bele.lang.en import CROPS as CROPS_EN
from bele.repos.store import ServerStore
from bele.wiring import build_agent, illustrative_price_book, stage_price_book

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


def _usual_arrivals_table() -> dict[str, dict[int, dict]]:
    """What each cluster yard usually receives in each week of the year (tonnes, quarter marks across years), from
    the same Agmarknet history the prices come from. Empty when the data has not been downloaded."""
    folder = DATA / "raw" / "maize"
    if not (folder.exists() and any(folder.glob("*.csv"))):
        return {}
    from bele.forecast.data import load, usual_arrivals

    df = load(folder, "maize")
    df = df[(df.state == "Karnataka") & df.market.isin(list(MANDIS))]
    return {m: {w: r for w in range(1, 54) if (r := usual_arrivals(df, "Karnataka", m, w))} for m in MANDIS}


def _price_book_and_ranges():
    folder = DATA / "raw" / "maize"
    if folder.exists() and any(folder.glob("*.csv")):
        from bele.forecast.data import load

        df = load(folder, "maize")
        pb = PriceBook.from_agmarknet(df, "maize").merged(illustrative_price_book())
        try:
            from bele.forecast.service import ChronosRanges

            ranges = ChronosRanges({"maize": df}, EVIDENCE, drivers_file=DATA / "live" / "forecast_drivers_maize.json")
        except Exception as e:  # forecast extra not installed
            log.warning("forecast disabled: %s", e)
            ranges = _NoRanges()
        return pb, ranges
    return stage_price_book(), _NoRanges()


def _live_status() -> dict:
    """What the price screens stand on (bele.forecast.live): source, newest price day, what was used. No key in it."""
    from bele.forecast import live

    try:
        return live.status(DATA)
    except Exception as e:  # noqa: BLE001
        return {"enabled": live.enabled(), "error": str(e)[:120]}


class _NoRanges:
    def ranges(self, crop, mandi):
        return None


# letters of every registered script (written as code point ranges: no farmer-language text outside bele/lang/)
_NAME = re.compile(r"^[\w .,'()&\-" + "".join(f"{a}-{b}" for a, b in (L.script_range for L in LANGUAGES.values()))
                   + "]+$")


def _lang(v: str | None) -> str | None:
    """A language code a client sent: it must be registered and offered here (BELE_LANGS), else 422."""
    if v is not None and v not in offered_langs():
        raise ValueError(f"language must be one of {', '.join(offered_langs())}")
    return v


class LotIn(BaseModel):
    crop: str
    quantity_qtl: float = Field(ge=C.LOT_QTL_HARD_MIN, le=C.LOT_QTL_HARD_MAX)
    ready_date: str | None = Field(default=None, max_length=40)
    grade: str | None = Field(default=None, max_length=20)
    home_mandi: str
    village_cluster: str = Field(min_length=1, max_length=60)
    reserve_price_per_qtl: float | None = Field(default=None, gt=0, le=100000)
    moisture_pct: float | None = Field(default=None, ge=5, le=40)
    trader_quote_per_qtl: float | None = Field(default=None, gt=0, le=100000)
    acres: float | None = Field(default=None, gt=0, le=C.LOT_ACRES_MAX)  # typed, never heard (D12)

    @field_validator("trader_quote_per_qtl", "reserve_price_per_qtl", mode="before")
    @classmethod
    def _zero_is_none(cls, v):
        # a farmer who types 0 or leaves the box empty means "none", not an invalid figure
        return None if v in (0, 0.0, "", "0") else v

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
    """Who is listing comes from the caller's `person` key, never from this body."""

    lot: LotIn
    dues: DuesInApi | None = None
    utterance: str = Field(default="", max_length=500)
    lang: str | None = None  # the language this lot is run in; default the farmer's own

    _l = field_validator("lang")(classmethod(lambda cls, v: _lang(v)))


class ReplyIn(BaseModel):
    """A tap from the farmer's phone. The channel is always "tap" and the words logged are the button's own:
    a client cannot claim a voice yes or put words in his mouth (the voice route records what was heard)."""

    intent: str  # yes | no | choose_option | store | cancel | here | weight (weigh first)
    option: int | None = None
    net_qtl: float | None = Field(None, gt=0, le=100000)  # weigh first: the net weight typed from the weighbridge slip


class OtpIn(BaseModel):
    phone: str = Field(pattern=r"^[6-9]\d{9}$")  # an Indian mobile number, 10 digits


class VerifyIn(BaseModel):
    phone: str = Field(pattern=r"^[6-9]\d{9}$")
    code: str = Field(pattern=r"^\d{6}$")
    name: str | None = Field(default=None, min_length=2, max_length=60)  # name on the bank account; first time only
    lang: str | None = None  # his language; stored on his record

    _l = field_validator("lang")(classmethod(lambda cls, v: _lang(v)))

    @field_validator("name")
    @classmethod
    def _n(cls, v: str | None) -> str | None:
        if v is not None and not _NAME.match(v):
            raise ValueError("name has characters Bele cannot read aloud")
        return v


class LenderAdvanceIn(BaseModel):
    """An advance a lender gives a farmer, written down at the Cafe on the day it is given, with both of them
    there. At harvest Bele reads it back to the farmer and, on his yes, repays it first from the sale."""

    farmer_phone: str = Field(pattern=r"^[6-9]\d{9}$")
    trader_id: str
    principal_rupees: int = Field(gt=0, le=C.MAX_DUES_RUPEES)
    rupees_per_hundred_per_month: float = Field(ge=0, le=10)
    purpose: str = Field(default="inputs", max_length=60)

    @field_validator("trader_id")
    @classmethod
    def _t(cls, v: str) -> str:
        if v not in TRADERS:
            raise ValueError("unknown trader; the Cafe registers traders first")
        return v


class ClaimIn(BaseModel):
    """A lender's claim, recorded by the Cafe operator who has seen his book."""

    farmer_phone: str = Field(pattern=r"^[6-9]\d{9}$")
    trader_id: str
    total_rupees: int = Field(gt=0, le=C.MAX_DUES_RUPEES)

    @field_validator("trader_id")
    @classmethod
    def _t(cls, v: str) -> str:
        if v not in TRADERS:
            raise ValueError("unknown trader; the Cafe registers traders first")
        return v


def buyer_crops(kind: str, crops: list[str] | None) -> list[str]:
    """What a registered buyer buys: what the Cafe wrote down, else his kind's default (a store: vegetables)."""
    if crops:
        return list(crops)
    return list(C.RETAILER_CROPS) if kind == "retailer" else list(C.CROPS)


class BuyerIn(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    kind: str = "trader"
    mandi: str
    crops: list[str] | None = Field(default=None, max_length=len(C.CROPS))

    @field_validator("crops")
    @classmethod
    def _crops(cls, v: list[str] | None) -> list[str] | None:
        if v is None:
            return None
        if not v or any(c not in C.CROPS for c in v):
            raise ValueError(f"crops must be some of {', '.join(C.CROPS)}")
        return sorted(set(v), key=list(C.CROPS).index)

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


class NeedIn(BaseModel):
    """A buyer's standing need: crop, quintals, week. Nothing else is accepted, a price least of all: an extra field
    is refused (422), so a price can never be posted here by mistake or on purpose."""
    model_config = ConfigDict(extra="forbid")

    crop: str
    quantity_qtl: float = Field(gt=0, le=10000)
    week: str = Field(min_length=7, max_length=10)

    @field_validator("crop")
    @classmethod
    def _crop(cls, v: str) -> str:
        if v not in C.CROPS:
            raise ValueError(f"crop must be one of {', '.join(C.CROPS)}")
        return v

    @field_validator("week")
    @classmethod
    def _week(cls, v: str) -> str:
        return parse_week(v).isoformat()


class BidIn(BaseModel):
    mandi: str
    price_per_qtl: float = Field(gt=0, lt=100000)
    quantity_qtl: float = Field(gt=0, le=C.LOT_QTL_HARD_MAX, multiple_of=0.001)
    payment_delay_days: int = Field(ge=0, le=60)
    pickup_by_buyer: bool = False


class AdvanceIn(BaseModel):
    minutes: float = Field(gt=0, le=60 * 24 * 120)


class FailIn(BaseModel):
    kind: str  # buyer_backout | truck_cancel | loan_reject | payment_late
    case_id: str | None = None  # only this lot; else the next lot that reaches that step


class SpeakIn(BaseModel):
    text: str = Field(min_length=1, max_length=1200)
    lang: str | None = None  # default Kannada; a case's own language wins when a case is named
    case_id: str | None = None

    _l = field_validator("lang")(classmethod(lambda cls, v: _lang(v)))


class LangIn(BaseModel):
    lang: str

    _l = field_validator("lang")(classmethod(lambda cls, v: _lang(v)))


# the words a tap stands for, per language, are in each language table (bele/lang/*.py); Kannada's, under the old name
TAP_WORDS = get_lang("kn").tap_words


class SimulatedSms:
    """Stands in for an SMS gateway. Messages are kept in memory, labelled simulated, and only handed back to a
    client when the demo flag is on. A real gateway implements `send` and nothing else changes."""

    simulated = True

    def __init__(self) -> None:
        self.outbox: list[dict] = []

    def send(self, farmer_id: str, last4: str, text: str) -> None:
        self.outbox.append({"to": farmer_id, "last4": last4, "text": text, "simulated": True})
        del self.outbox[:-200]
DEMO_BUYER = ("Shiva Agro Traders", "trader", "Davangere")
DEMO_TRANSPORTER = ("Durga Goods Carriers", "Davangere")


def create_app(db_url: str | None = None, *, price_book: PriceBook | None = None, ranges: Any = None,
               voice_enabled: bool | None = None, demo: bool | None = None,
               machines: bool | None = None, deal_lock: bool | None = None) -> FastAPI:
    """Build the app. Tests inject a price book and fixed ranges (no model load) and switch voice off.
    `machines` (or BELE_HARVEST_MACHINES=1) turns the harvest machine owner role on; it is OFF by default since the
    final spec of 16 Dec 2026. Off means api/machines.py is not mounted at all: no machine key is honoured, no
    /api/machine or /api/harvest route exists, /api/meta lists four roles and the demo session hands out no machine
    key. The code, its tests and its attack list are kept and run with the flag on."""
    load_dotenv(ROOT / ".env")
    demo_on = demo if demo is not None else os.environ.get("BELE_DEMO", "0") == "1"
    machines_on = machines if machines is not None else os.environ.get("BELE_HARVEST_MACHINES", "0") == "1"
    # BELE_DEAL_LOCK=1 (or deal_lock=True): the binding bid, the earnest deposit and pay-before-load (levels/deal)
    deal_on = deal_lock if deal_lock is not None else os.environ.get("BELE_DEAL_LOCK", "0") == "1"
    app = FastAPI(title="Bele", version="0.5.0")
    origins = os.environ.get("BELE_CORS", "http://localhost:5173").split(",")
    app.add_middleware(CORSMiddleware, allow_origins=origins, allow_methods=["*"], allow_headers=["*"])
    if price_book is None or ranges is None:
        pb, ranges = _price_book_and_ranges()
        arrivals_box: dict = {}
        # read in the background: the supply calendar shows the usual-arrivals line once it is ready
        threading.Thread(target=lambda: _safe(lambda: arrivals_box.update(_usual_arrivals_table())), daemon=True).start()
    else:
        pb = price_book
        arrivals_box = {}
    def reload_prices() -> dict:
        """Take the prices now on disk into the running app: the simulated buyers' price book (changed in place, so
        every holder of it sees the new table) and the forecast's history (its cache is emptied). Called after each
        6 hourly refresh of the live layer. If anything fails, or a cluster yard would be left without a price,
        nothing is changed."""
        from bele.forecast import live
        from bele.forecast.data import load
        from bele.levels.retention import prices as RP

        folder = DATA / "raw" / "maize"
        if not live.enabled() or not (folder.exists() and any(folder.glob("*.csv"))):
            return {"reloaded": False, "why": "live prices off, or no history on disk"}
        df = load(folder, "maize")
        new = PriceBook.from_agmarknet(df, "maize")
        if set(new.table.get("maize", {})) != set(MANDIS):
            return {"reloaded": False, "why": "a cluster yard has no price in the new data"}
        pb.table["maize"] = new.table["maize"]
        pb.sources["maize"] = new.sources["maize"]
        if hasattr(ranges, "df_by_crop"):
            ranges.df_by_crop["maize"] = df
            type(ranges).ranges.cache_clear()
        RP._history.cache_clear()
        return {"reloaded": True, "price_reference": pb.source("maize")}

    app.state.reload_prices = reload_prices
    if os.environ.get("BELE_LIVE_PRICES") == "1" and os.environ.get("BELE_STAND_IN_THREAD", "1") != "0":
        from bele.forecast import live as _live

        _live.listeners.append(lambda: log.warning("live prices: %s", reload_prices()))
    failures = FailurePlan()
    db = db_url or os.environ.get("BELE_DB", f"sqlite:///{ROOT / 'bele.sqlite3'}")
    # BELE_DEMO_IDS=<n>, demo mode only: lot ids come from that seed, so a fresh database replays the same lots (the
    # simulated buyers bid by lot id) and the stage demo shows the figures the deck quotes
    demo_ids = os.environ.get("BELE_DEMO_IDS") if demo_on else None
    agent: Agent = build_agent(db, int(os.environ.get("BELE_SEED", "2026")), failures, pb, ranges, None,
                               id_seed=int(demo_ids) if demo_ids else None)
    # prototype only: BELE_BID_ROUND_MINUTES shortens the sealed round, so a person trying the app alone sees the bids
    # in about a minute instead of after four hours. Unset (tests, eval, a real deployment) it is C.BID_ROUND_MINUTES.
    if demo_on and os.environ.get("BELE_BID_ROUND_MINUTES"):
        try:
            agent.bid_round_minutes = min(max(float(os.environ["BELE_BID_ROUND_MINUTES"]), 0.25), 7 * 24 * 60.0)
        except ValueError:
            log.warning("BELE_BID_ROUND_MINUTES is not a number; the round stays %s minutes", C.BID_ROUND_MINUTES)
    if demo_on and os.environ.get("BELE_PICKUP_LEAD_MINUTES"):
        try:
            agent.pickup_lead_minutes = min(max(float(os.environ["BELE_PICKUP_LEAD_MINUTES"]), 0.25), 7 * 24 * 60.0)
        except ValueError:
            log.warning("BELE_PICKUP_LEAD_MINUTES is not a number; the truck loads %s hours after booking", C.PICKUP_LEAD_HOURS)
    if demo_on and os.environ.get("BELE_PAYIN_GRACE_MINUTES"):
        try:
            agent.payin_grace_minutes = min(max(float(os.environ["BELE_PAYIN_GRACE_MINUTES"]), 1.0), 24 * 60.0)
        except ValueError:
            log.warning("BELE_PAYIN_GRACE_MINUTES is not a number; a same-day payer has %s hours", C.SAME_DAY_PAYIN_HOURS)
    # weigh first (20 Dec 2026): buyers bid a rate a quintal; the money is fixed on the weighbridge weight both people
    # type, after the buyer (or his man) was at the field for the harvest. Off unless BELE_WEIGH_FIRST=1
    agent.weigh_first = os.environ.get("BELE_WEIGH_FIRST") == "1"
    if demo_on and os.environ.get("BELE_HARVEST_ARRIVE_MINUTES"):
        try:
            agent.harvest_arrive_minutes = min(max(float(os.environ["BELE_HARVEST_ARRIVE_MINUTES"]), 1.0), 7 * 24 * 60.0)
        except ValueError:
            log.warning("BELE_HARVEST_ARRIVE_MINUTES is not a number; the buyer has %s hours", C.HARVEST_ARRIVE_HOURS)
    if demo_on and os.environ.get("BELE_SIM_PAYIN_SECONDS"):
        try:
            agent.sim_payin_seconds = min(max(float(os.environ["BELE_SIM_PAYIN_SECONDS"]), 1.0), 86400.0)
        except ValueError:
            log.warning("BELE_SIM_PAYIN_SECONDS is not a number; simulated buyers pay on their promised day")
    server = ServerStore(agent.store.engine)
    clock = WallClock(server)
    agent.clock = clock
    secret = os.environ.get("BELE_SECRET") or server.get("secret")
    if not secret:
        secret = secrets.token_hex(32)
        server.put("secret", secret)
    operators = {o.strip() for o in os.environ.get("BELE_OPERATORS", "cafe-davangere-01").split(",") if o.strip()}
    # Keys belong to one database. With BELE_SECRET fixed in the environment and repeatable lot ids (BELE_DEMO_IDS),
    # a browser that held a farmer key before the demo data was replaced could open, and answer for, the first lot
    # listed after it: same lot id, same signature. A new database gets its own key epoch, mixed into the secret.
    # A database that already has lots keeps the keys it has issued (empty epoch).
    epoch = server.get("key_epoch")
    if epoch is None:
        epoch = "" if agent.store.list_cases() else secrets.token_hex(16)
        server.put("key_epoch", epoch)
    keys = Keys((secret + epoch).encode(), operators)
    # needs posted through the buyer portal count in the farmer's demand line beside the simulated buyers' own
    agent.posted_needs = lambda wk: [{**n, "simulated": False} for n in server.open_needs(wk.isoformat())]
    lock = threading.RLock()
    speaker = None
    if (voice_enabled if voice_enabled is not None else True) and os.environ.get("AZURE_SPEECH_KEY"):
        from bele.voice.azure import AzureSpeech

        # each language's voice comes from its table; AZURE_SPEECH_VOICE (Kannada), AZURE_SPEECH_VOICE_TE,
        # AZURE_SPEECH_VOICE_HI and AZURE_SPEECH_VOICE_EN override them
        speaker = AzureSpeech(os.environ["AZURE_SPEECH_KEY"], os.environ.get("AZURE_SPEECH_REGION", "centralindia"),
                              cache_dir=DATA / "voice_cache",
                              voices={c: L.voice_for() for c, L in REGISTRY.items()})
    voice = None
    if (voice_enabled if voice_enabled is not None else True) and os.environ.get("GEMINI_API_KEY"):
        from bele.voice.gemini import Gemini

        voice = Gemini(os.environ["GEMINI_API_KEY"], cache_dir=DATA / "voice_cache", try_timeout=12.0, cooldown=900.0)
    app.state.agent, app.state.clock, app.state.failures, app.state.voice = agent, clock, failures, voice
    app.state.ai_enabled = voice_enabled if voice_enabled is not None else True  # off = no outside AI at all (Lyzr too)
    app.state.keys, app.state.demo, app.state.speaker = keys, demo_on, speaker
    sms = SimulatedSms()
    app.state.sms = sms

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

    @app.exception_handler(PydanticValidationError)
    async def invalid_model(_req: Request, exc: PydanticValidationError):
        # a model built inside a route (not the request body): one short line per field, never pydantic's own dump
        fields = [{"field": ".".join(str(x) for x in e["loc"]), "message": e["msg"]} for e in exc.errors()]
        first = fields[0] if fields else {"field": "", "message": "invalid input"}
        return err(422, "INVALID_INPUT", f"{first['field']}: {first['message']}".lstrip(": "), fields=fields)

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

    def person(request: Request) -> tuple[str, dict]:
        """The registered farmer behind a listing call: (farmer id, his record)."""
        h = request.headers.get("x-bele-person") or ""
        who = keys.read(h) or caller(request)
        if who is None or who[0] != "person":
            raise HTTPException(401, {"code": "UNAUTHENTICATED",
                                      "message": "listing needs a mobile number verified by a one-time code"})
        f = server.farmer(who[1])
        if f is None:
            raise HTTPException(403, {"code": "FORBIDDEN", "message": "this number is not registered"})
        return who[1], f

    def farmer_id_of(phone: str) -> str:
        return "F" + keys._sig(f"phone:{phone}")[:12].upper()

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
        langs = offered_langs()
        return {"crops": {k: {"kannada": v.kannada, "storable": v.storable, "price_source": pb.source(k),
                              "forecast": k == "maize" and not isinstance(ranges, _NoRanges),
                              "names": {**{c: v.local_name(c) for c in langs}, "en": CROPS_EN.get(k, k)}}
                          for k, v in C.CROPS.items()},
                "languages": [{"code": c, "name": get_lang(c).name, "name_en": get_lang(c).name_en,
                               "native_checked": get_lang(c).native_checked, "speech_lang": get_lang(c).speech_locale}
                              for c in langs],
                "default_language": DEFAULT_LANG,
                "mandis": list(MANDIS), "traders": {k: {"name": t["name"], "mandi": t["mandi"]} for k, t in TRADERS.items()},
                "buyer_kinds": list(C.BUYER_KINDS), "price_reference": pb.source("maize"),
                "prices": _live_status(),
                "roles": ["farmer", "buyer", "transporter", *(["machine"] if machines_on else []), "operator"],
                "features": {"harvest_machines": machines_on, **({"deal_lock": True} if deal_on else {})},
                # the prototype's shortened timings, in seconds, so a screen can say how long a wait usually is
                # ("the buyer usually pays within 15 seconds") from the server's own settings; None where not set
                "prototype": ({"round_seconds": round(agent.bid_round_minutes * 60) if getattr(agent, "bid_round_minutes", None) else None,
                               "payin_seconds": round(agent.sim_payin_seconds) if getattr(agent, "sim_payin_seconds", None) else None,
                               "pickup_seconds": round(agent.pickup_lead_minutes * 60) if getattr(agent, "pickup_lead_minutes", None) else None,
                               "stand_in": os.environ.get("BELE_STAND_IN") == "1"} if demo_on else None),
                "simulated_systems": ["buyer network (invites and their bids)", "lender (confirming dues, last look, receipt)",
                                      "transport, weighbridge and moisture meter", "warehouse + eNWR", "pledge loan",
                                      "settlement / escrow", "SMS (one-time code, written slips)"]}

    # ------------------------------------------------------------------ farmer

    @app.post("/api/farmers/otp")
    def send_otp(body: OtpIn):
        """Step one of binding a key to a person: a six-digit code to his own mobile number."""
        fid = farmer_id_of(body.phone)
        code = f"{secrets.randbelow(10**6):06d}"
        server.put_otp(fid, keys._sig(f"otp:{fid}:{code}"), clock.now() + timedelta(minutes=C.OTP_TTL_MINUTES))
        sms.send(fid, body.phone[-4:], f"Bele: your code is {code}. Do not tell it to anyone who calls you.")
        out: dict[str, Any] = {"sent": True, "sms_gateway": "simulated", "registered": server.farmer(fid) is not None}
        if demo_on:
            out["simulated_sms"] = sms.outbox[-1]["text"]  # the stage demo shows the SMS it would have sent
        return out

    @app.post("/api/farmers/verify")
    def verify_otp(body: VerifyIn):
        fid = farmer_id_of(body.phone)
        res = server.try_otp(fid, keys._sig(f"otp:{fid}:{body.code}"), clock.now(), C.OTP_MAX_TRIES)
        if res != "ok":
            raise HTTPException(403, {"code": "BAD_CODE", "reason": res, "message": {
                "wrong": "that code is not right", "expired": "the code has expired; ask for a new one",
                "locked": "too many wrong tries; ask for a new code"}[res]})
        known = server.farmer(fid)
        if known is None and not body.name:
            raise HTTPException(422, {"code": "INVALID_INPUT", "message": "name: the name on your bank account is needed the first time"})
        if known is None or body.name or body.lang:
            server.save_farmer(fid, body.name or known["name"], body.phone[-4:], clock.now(), body.lang)
        f = server.farmer(fid)
        return {"person_key": keys.issue("person", fid), "name": f["name"], "phone_last4": f["phone_last4"],
                "lang": f["lang"]}

    @app.get("/api/demand")
    def demand(request: Request, crop: str, home_mandi: str = "Davangere"):
        """Who needs this crop this week within the invite radius of his mandi: how many buyers, by kind, and the
        quintals they want in all. The same figures the agent reads him before he lists. Never a buyer's name (bids
        are sealed, and so is who is bidding), never a price, never one buyer's quantity."""
        person(request)
        if crop not in C.CROPS:
            raise ValueError(f"crop must be one of {', '.join(C.CROPS)}")
        if home_mandi not in MANDIS:
            raise ValueError(f"home mandi must be one of {', '.join(MANDIS)}")
        return agent.demand(crop, home_mandi)

    @app.post("/api/farmers/lang")
    def set_lang(body: LangIn, request: Request):
        """He changes his language. Lots already listed keep the language they were listed in."""
        fid, _f = person(request)
        server.set_farmer_lang(fid, body.lang)
        return {"lang": body.lang}

    @app.post("/api/cases")
    def create_case(body: ListingIn, request: Request):
        fid, f = person(request)
        # a Cafe operator's key on the same call marks the lot as listed on the Cafe's device (assisted). Every
        # yes still needs the farmer's own lot key, which only a code sent to HIS number can produce.
        op = caller(request)
        assisted_by = op[1] if op and op[0] == "operator" else None
        lot = Lot(**body.lot.model_dump())
        dues = DuesIn(**body.dues.model_dump()) if body.dues else None
        cid = list_lot(fid, f, lot, dues, body.utterance, body.lang, assisted_by)
        out = case_out(run(cid))
        out["farmer_key"] = keys.issue("farmer", cid)  # shown once, kept on his phone
        return out

    @app.post("/api/cases/{cid}/lot")
    def correct_lot(cid: str, body: ListingIn, request: Request):
        """The lot's farmer puts the read-back right (after his no). Only before anything has gone to buyers; the
        corrected lot is read back again and needs a fresh yes."""
        need(request, "farmer", case_id=cid)
        lot = Lot(**body.lot.model_dump())
        dues = DuesIn(**body.dues.model_dump()) if body.dues else None
        with lock:
            agent.correct_draft(cid, lot, dues)
        return case_out(run(cid))

    def list_lot(fid: str, f: dict, lot: Lot, dues: DuesIn | None, utterance: str, lang: str | None,
                 assisted_by: str | None = None) -> str:
        """One way onto Bele for every channel (the app, the Cafe's device, a phone call): an advance written down
        at the Cafe and a lender's open claim are put to him in the read-back the same way, whatever he listed by."""
        adv = open_advance(fid)
        if adv and dues is None:
            # an advance written down on Bele when it was given: principal, rate and date are on record, so the
            # read-back can say them in full and work out today's total the lender's own way. His yes is still needed
            days = max(0, (clock.now() - datetime.fromisoformat(adv["given_at"])).days)
            dues = DuesIn(trader_id=adv["trader_id"], trader_name=adv["trader_name"],
                          principal_rupees=adv["principal_rupees"], rate_pa=adv["rupees_per_hundred_per_month"] * 12 / 100,
                          days_outstanding=days, source="bele_advance")
        claim = server.open_claim(fid)
        if claim and dues is None:
            # the lender has lodged a claim at the Cafe and the farmer did not mention a debt: it is put to him in
            # the consent read-back. He can say no and list again with his own figure; he cannot list it away.
            dues = DuesIn(trader_id=claim["trader_id"], trader_name=claim["trader_name"], principal_rupees=claim["total_rupees"],
                          rate_pa=0.0, days_outstanding=0, agreed_total_rupees=claim["total_rupees"], source="trader_claim")
        with lock:
            cid = agent.new_case(fid, lot, dues, utterance, assisted_by=assisted_by, payee_name=f["name"],
                                 lang=lang or f.get("lang") or DEFAULT_LANG)
        if adv and dues is not None and dues.source == "bele_advance":
            mark_advance(fid, adv["id"], cid)
        return cid

    # ------------------------------------------------------------------ advances written down on Bele

    def advances(fid: str) -> list[dict]:
        return json.loads(server.get(f"advances:{fid}") or "[]")

    def open_advance(fid: str) -> dict | None:
        """The newest advance not yet repaid through a sale: never used, or used on a lot that did not get paid."""
        for a in reversed(advances(fid)):
            cid = a.get("case_id")
            if cid is None:
                return a
            try:
                v = agent.view(cid)
            except KeyError:
                return a
            if v.state is State.STOPPED or (v.state is State.PAID and (v.settlement or {}).get("dues_carried_forward_paise")):
                return a
            return None  # in progress, stored, or repaid in full
        return None

    def mark_advance(fid: str, advance_id: str, cid: str) -> None:
        rows = advances(fid)
        for a in rows:
            if a["id"] == advance_id:
                a["case_id"] = cid
        server.put(f"advances:{fid}", json.dumps(rows))

    @app.post("/api/operator/advances")
    def record_advance(body: LenderAdvanceIn, request: Request):
        _, operator_id = need(request, "operator")
        fid = farmer_id_of(body.farmer_phone)
        rows = advances(fid)
        row = {"id": f"A{len(rows) + 1}", "trader_id": body.trader_id,
               "trader_name": TRADERS[body.trader_id]["name"].split(" (")[0], "principal_rupees": body.principal_rupees,
               "rupees_per_hundred_per_month": body.rupees_per_hundred_per_month, "purpose": body.purpose,
               "given_at": clock.now().isoformat(), "recorded_by": operator_id, "case_id": None}
        server.put(f"advances:{fid}", json.dumps(rows + [row]))
        return {"recorded": True, "advance_id": row["id"],
                "read_back_to_farmer": "when he next lists a lot; repaid first from that sale on his yes"}

    # ------------------------------------------------------------------ the farmer's passbook

    def passbook_of(fid: str) -> dict:
        pbk = records.passbook(agent.views_of(fid))
        used = {v.case_id: v for v in agent.views_of(fid)}
        pbk["advances"] = [{k: a[k] for k in ("id", "trader_name", "principal_rupees", "rupees_per_hundred_per_month",
                                               "purpose", "given_at")}
                           | {"status": ("open" if a.get("case_id") is None or a["case_id"] not in used
                                         else "repaid" if used[a["case_id"]].state is State.PAID
                                         and not (used[a["case_id"]].settlement or {}).get("dues_carried_forward_paise")
                                         else "in a sale now")}
                           for a in advances(fid)]
        return pbk

    @app.get("/api/passbook")
    def my_passbook(request: Request, case_id: str | None = None):
        """His own record: every sale finished on Bele, what reached him, every debt cleared and how it was
        acknowledged. Opened with the key of any of his lots, or with his verified number."""
        who = keys.read(request.headers.get("x-bele-person") or "") or caller(request)
        if who and who[0] == "person":
            fid = who[1]
        elif who and who[0] == "farmer":
            fid = get(who[1]).farmer_id
        elif who and who[0] == "demo" and demo_on and case_id:
            fid = get(case_id).farmer_id
        else:
            raise HTTPException(401, {"code": "UNAUTHENTICATED", "message": "the passbook opens with the farmer's own key"})
        return passbook_of(fid)

    @app.post("/api/passbook/share")
    def share_passbook(request: Request, case_id: str | None = None):
        """His yes to show the passbook to a bank or a society: a read-only key he hands over himself. Nobody can
        make one for him; an operator's or a buyer's key is refused."""
        who = keys.read(request.headers.get("x-bele-person") or "") or caller(request)
        if who and who[0] == "person":
            fid = who[1]
        elif who and who[0] == "farmer":
            fid = get(who[1]).farmer_id
        else:
            raise HTTPException(403, {"code": "FORBIDDEN", "message": "only the farmer can share his passbook"})
        return {"passbook_key": keys.issue("passbook", fid)}

    @app.get("/api/passbook/shared")
    def shared_passbook(request: Request):
        """What a bank or society sees with the key the farmer gave it: the summary and the dated entries. Buyer
        names and case ids are left out; they are not the lender's business."""
        _, fid = need(request, "passbook")
        pbk = passbook_of(fid)
        return {"summary": pbk["summary"], "advances": pbk["advances"],
                "entries": [{k: v for k, v in e.items() if k not in ("buyer_name", "case_id")} for e in pbk["entries"]]}

    @app.post("/api/operator/claims")
    def record_claim(body: ClaimIn, request: Request):
        _, operator_id = need(request, "operator")
        fid = farmer_id_of(body.farmer_phone)
        server.add_claim(fid, body.trader_id, TRADERS[body.trader_id]["name"].split(" (")[0], body.total_rupees,
                         operator_id, clock.now())
        return {"recorded": True, "put_to_farmer": "when he next lists a lot"}

    @app.post("/api/voice/listing")
    async def voice_listing(request: Request, audio: UploadFile = File(...), home_mandi: str = Form("Davangere"),
                            village_cluster: str = Form("Mayakonda"), lang: str | None = Form(None)):
        _fid, f = person(request)  # a verified number, so the speech service cannot be spent by anyone with the URL
        if lang is not None:
            try:
                _lang(lang)
            except ValueError as e:
                return err(422, "INVALID_INPUT", f"lang: {e}", fields=[{"field": "lang", "message": str(e)}])
        lang = lang or f.get("lang") or DEFAULT_LANG
        if voice is None:
            raise HTTPException(503, {"code": "VOICE_OFF", "message": "set GEMINI_API_KEY in .env to enable voice"})
        if home_mandi not in MANDIS:
            raise ValueError("unknown home mandi")
        data = await audio.read()
        if len(data) > 8_000_000:
            raise ValueError("voice note too long")
        h = voice.hear_listing(data, audio.content_type or "audio/webm", lang)
        from bele.voice.gemini import draft_of  # same unit rules as the evaluation

        draft, dues, unconfirmed = draft_of(h.raw, h.unconfirmed, home_mandi, village_cluster)
        return {"transcript": h.transcript, "english": h.english, "draft_lot": draft, "draft_dues": dues,
                "checks": [c.__dict__ for c in h.checks], "unconfirmed": unconfirmed, "model": voice.last_model,
                "lang": lang}

    def pending(v: CaseView) -> dict | None:
        """What the agent is waiting on from the farmer (or operator), with the exact gate and amount."""
        if v.state is State.DRAFT:
            gates = [Gate.SHARE_LOT] + ([Gate.RECORD_DUES] if v.dues else [])
            return {"kind": "consent", "gates": [g.value for g in gates], "amount_paise": None}
        if v.state is State.ASK_TRADER and v.last_look is None:
            return {"kind": "tell_trader", "gates": ["tell_trader"], "amount_paise": None,
                    "trader_name": v.dues.trader_name}
        if v.state is State.DUES_DISPUTE and not (v.trader_dues or {}).get("settled"):
            return {"kind": "dues_dispute", "trader_name": v.dues.trader_name,
                    "mine_paise": agent._trader_dues(v.dues).total_paise, "his_paise": v.trader_dues["total_paise"]}
        if v.state is State.AWAITING_FARMER:
            def opt(i: int, r: dict) -> dict:
                # the name as he reads it, in his script; under "buyer_name_kn" too when his language is Kannada
                local = MSG.names(r["buyer_name"], v.lang)
                return {"n": i + 1, "bid_id": r["bid_id"], "buyer_name": r["buyer_name"],
                        **({"buyer_name_kn": local} if v.lang == "kn" else {}), "buyer_name_local": local,
                        "net_per_qtl": r["net_per_qtl"],
                        # how much of the lot this offer takes: an offer for part of a big lot can be first by
                        # rupees a quintal and still bring less money than the next one, and the card must say why
                        "quantity_qtl": r.get("quantity_qtl"),
                        "price_per_qtl": r["price_per_qtl"], "cash_paise": r.get("cash_paise"),
                        "in_hand_paise": r.get("in_hand_paise", r.get("cash_paise")),
                        "to_trader_paise": r.get("to_trader_paise", 0), "to_bank_paise": r.get("to_bank_paise", 0),
                        "truck_paise": r.get("truck_paise", 0),
                        "buyer_standing": r.get("buyer_standing"),
                        "shared_truck_gain_paise": r.get("shared_truck_gain_paise", 0),
                        "payment_delay_days": r["payment_delay_days"], "below_reserve": r.get("below_reserve", False),
                        "amount_paise": agent.amount_for(v.case_id, "sell", r["bid_id"])}

            opts = [opt(i, r) for i, r in enumerate(v.ranking[:3])]
            store = None
            if v.recommendation and v.recommendation.get("store_available"):
                live = [a for a in v.approvals if a["gate"] == "store_and_pledge" and a["approval_id"] not in v.used_approval_ids]
                loan = agent.amount_for(v.case_id, "store")
                d = agent._dues_for_settlement(v)
                owed = d.total_paise if d else 0
                store = {"amount_paise": loan, "needs_operator_witness": True, "to_trader_paise": min(owed, loan),
                         "to_farmer_paise": max(0, loan - owed),
                         "farmer_said_yes": any(a["by"] == "farmer" for a in live),
                         "operator_signed": any(a["by"] == "operator" for a in live)}
            if v.picked:
                # step two: he named it, now he hears it back and says yes to exactly that
                if v.picked["action"] == "store":
                    return {"kind": "confirm", "action": "store", "store": store, "amount_paise": store["amount_paise"]}
                r = next(r for r in v.ranking if r["bid_id"] == v.picked["bid_id"])
                o = opt(v.ranking.index(r), r)
                return {"kind": "confirm", "action": "sell", "option": o, "amount_paise": o["amount_paise"]}
            return {"kind": "choose", "options": opts, "store": store,
                    "recommended": (v.recommendation or {}).get("action"),
                    "reserve_price_per_qtl": v.lot.reserve_price_per_qtl if v.lot else None}
        if v.state is State.WEIGHING and v.chosen and v.weighing:
            w = v.weighing
            here = w["here"]
            return {"kind": "weigh", "buyer_name": w["buyer_name"], "price_per_qtl": w["price_per_qtl"],
                    "estimated_qtl": w["estimated_qtl"], "estimated_gross_paise": w["estimated_gross_paise"],
                    "arrive_by": w["arrive_by"], "farmer_here": "farmer" in here, "buyer_here": "buyer" in here,
                    "buyer_rep": (here.get("buyer") or {}).get("rep_name"),
                    # the simulated slip, shown so a person trying the app can type what a real slip would say
                    "slip": w["slip"], "farmer_entered": w["entries"].get("farmer"),
                    "buyer_entered": "buyer" in w["entries"], "mismatches": w["mismatches"],
                    "can_cancel": w["slip"] is None}
        if v.state in (State.AWAITING_FUNDS, State.SELL_ARRANGING) and v.chosen:
            shared = bool(v.truck and v.truck.get("shared_with"))
            return {"kind": "waiting", "for": "buyer_money" if v.state is State.AWAITING_FUNDS else "truck",
                    "due_at": (v.funds or {}).get("due_at"), "pickup_at": (v.truck or {}).get("pickup_at"),
                    "can_cancel": not shared}
        if v.state is State.AWAITING_PAYOUT_OK:
            s = v.settlement
            to_trader = sum(p["paise"] for p in s["payouts"] if p["to"].startswith("trader:"))
            return {"kind": "payout", "gates": ["release_payout"], "amount_paise": s["farmer_paise"],
                    "to_farmer_paise": s["farmer_paise"], "to_trader_paise": to_trader,
                    "still_owed_paise": s.get("dues_carried_forward_paise", 0), "held": v.payout_held}
        if v.state is State.AWAITING_LOAN_PAYOUT_OK:
            # the approval binds the whole loan; the farmer is shown what reaches him and what clears the trader
            return {"kind": "loan_payout", "gates": ["release_payout"], "amount_paise": v.loan["amount_paise"],
                    "to_farmer_paise": v.loan["farmer_paise"], "to_trader_paise": v.loan["trader_paise"],
                    "still_owed_paise": v.loan.get("trader_still_owed_paise", 0), "held": v.payout_held}
        return None

    def apply_reply(cid: str, r: ReplyIn, channel: str, heard: str | None = None) -> CaseView:
        if r.intent not in ("yes", "no", "choose_option", "store", "cancel", "here", "weight"):
            raise ValueError("answer yes, no, an option number, store, cancel, here, or the weight")
        v = get(cid)
        p = pending(v)
        if p is None:
            raise ValueError("nothing is waiting for your answer right now")

        taps = get_lang(v.lang).tap_words  # a tap is logged as the button's own words, in the case's language

        def words(key: str) -> str:
            if heard is None and key in ("here", "weight"):  # weigh first: its buttons live in lang/more/weigh.py
                return get_lang(v.lang).messages[f"weigh_tap_{key}"]
            return heard if heard is not None else taps.get(key, key)

        def heard_line(key: str, en: str) -> None:
            now = agent.view(cid)
            agent._emit(now, agent.farmer_said(now, words(key), en, channel, key))

        with lock:
            kind = p["kind"]
            if r.intent in ("here", "weight"):
                if kind != "weigh":
                    raise ValueError("there is no harvest waiting on this lot")
                if r.intent == "here":
                    heard_line("here", "farmer is at the field")
                    agent.weigh_here(cid, "farmer")
                else:
                    if r.net_qtl is None:
                        raise ValueError("type the net weight from the weighbridge slip")
                    heard_line("weight", f"farmer typed {r.net_qtl:g} quintal from the slip")
                    agent.weigh_enter(cid, "farmer", r.net_qtl)
                return run(cid)
            if kind == "weigh":
                if r.intent != "cancel":
                    raise ValueError("tap I am here when you are at the field, then type the weight from the slip")
                if not p["can_cancel"]:
                    raise ValueError("the crop is cut and weighed; call the JanAI Cafe to stop this sale")
            if r.intent == "cancel":
                if kind not in ("waiting", "weigh"):
                    raise ValueError("there is no agreed sale to cancel right now")
                deal_cancel = getattr(app.state, "deal_cancel", None)  # set only with BELE_DEAL_LOCK=1 (levels/deal)
                if deal_cancel is not None:
                    deal_cancel(cid)  # a lot going truck by truck: no undo once a load is loaded; paid loads refunded
                heard_line("cancel", "farmer cancelled the sale")
                agent.cancel_sale(cid)
                return run(cid)
            if kind == "waiting":
                raise ValueError("nothing to answer right now; you can cancel the sale until the truck is loaded")
            if r.intent == "no":
                if kind == "tell_trader":
                    agent.decline_last_look(cid, words("no"), channel)  # a valid answer: skip the last look
                    return run(cid)
                if kind in ("payout", "loan_payout"):
                    return agent.hold_payout(cid, words("no"), channel)  # money stays in settlement; the Cafe is told
                heard_line("no", "farmer said no")
                if kind == "confirm":
                    agent.clear_pick(cid)  # back to the offers, nothing committed
                if kind == "consent":
                    # a no at the read-back is never a dead end: nothing is shared, and he is told he can put it right
                    now = agent.view(cid)
                    agent._emit(now, ("consent_declined", "farmer", {}),
                                agent._say(now, (get_lang(now.lang).messages["seller_draft_no"], en_messages()["seller_draft_no"])))
                return agent.view(cid)
            if kind in ("consent", "tell_trader", "payout", "loan_payout"):
                if r.intent != "yes":
                    raise ValueError("please answer yes or no")
                key = "payout" if kind in ("payout", "loan_payout") else "yes"
                for g in p["gates"]:
                    agent.approve(cid, Gate(g), p["amount_paise"], "farmer", channel, words(key))
            elif kind == "dues_dispute":
                if r.intent != "choose_option" or r.option not in (1, 2):
                    raise ValueError("say one for your figure, or two for his")
                choice = "mine" if r.option == 1 else "his"
                agent.approve(cid, Gate.RECORD_DUES, None, "farmer", channel, words(choice))
                agent.settle_dues_dispute(cid, choice)
            elif kind == "choose":
                # step one of two: naming an offer commits nothing. The agent reads it back and asks for the yes.
                if r.intent == "store":
                    if not p["store"]:
                        raise ValueError("storage is not offered for this lot")
                    heard_line("store", "farmer named storage")
                    agent.pick(cid, "store")
                elif r.intent == "choose_option" and r.option is not None:
                    opt = next((o for o in p["options"] if o["n"] == r.option), None)
                    if opt is None:
                        raise ValueError(f"no option {r.option}; say 1 to {len(p['options'])}")
                    heard_line(str(r.option), f"farmer named option {r.option}")
                    agent.pick(cid, "sell", opt["bid_id"])
                else:
                    # a bare yes must not sell to whoever happens to be first: he names the buyer
                    raise ValueError(f"say which option, 1 to {len(p['options'])}" + (", or store" if p["store"] else ""))
                return agent.view(cid)
            elif kind == "confirm":
                if r.intent != "yes":
                    raise ValueError("please answer yes to confirm, or no to go back to the offers")
                if p["action"] == "store":
                    if p["store"]["farmer_said_yes"]:
                        raise ValueError("your yes is recorded; waiting for the JanAI Cafe operator to witness the loan")
                    agent.approve(cid, Gate.STORE_AND_PLEDGE, p["amount_paise"], "farmer", channel, words("confirm"))
                    try:
                        agent.choose(cid, "store")
                    except ApprovalNeeded:
                        pass  # waits for the Cafe operator to witness it; the farmer's yes is recorded
                else:
                    agent.approve(cid, Gate.ACCEPT_SALE, p["amount_paise"], "farmer", channel, words("confirm"))
                    agent.choose(cid, "sell", p["option"]["bid_id"])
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
        heard = voice.hear_intent(await audio.read(), q, audio.content_type or "audio/webm", v.lang)
        if heard["intent"] in ("unclear", "question"):
            return {"heard": heard, "case": case_out(v)}
        r = ReplyIn(intent=heard["intent"], option=heard.get("option_number"))
        try:
            return {"heard": heard, "case": case_out(apply_reply(cid, r, "voice", heard["transcript"][:200]))}
        except (ValueError, ApprovalNeeded) as e:
            return {"heard": heard, "note": str(e), "case": case_out(get(cid))}

    @app.get("/api/cases")
    def list_cases(request: Request):
        need(request, "operator")
        out = []
        for cid, farmer, at in agent.store.list_cases():
            v = agent.view(cid)
            # need to know only: no farmer id, no debts. "needs_cafe" is what the operator is actually for
            out.append({"case_id": cid, "created_at": at, "state": v.state.value,
                        "crop": v.lot.crop if v.lot else None, "quantity_qtl": v.lot.quantity_qtl if v.lot else None,
                        "home_mandi": v.lot.home_mandi if v.lot else None, "assisted": v.assisted_by is not None,
                        "needs_cafe": needs_cafe(v), "waiting_on": (pending(v) or {}).get("kind"),
                        "lang": v.lang})
        return out

    @app.get("/api/cases/{cid}")
    def case(cid: str, request: Request):
        role, _ = need(request, "farmer", "operator", case_id=cid)
        v = run(cid)
        return case_out(v) if role == "farmer" else operator_view(v)

    def needs_cafe(v: CaseView) -> str | None:
        p = pending(v) or {}
        if v.state is State.STOPPED:
            return "handed back: " + (v.stop_reason or "")
        if v.payout_held:
            return "farmer said no at the slip; money is held"
        if p.get("kind") == "confirm" and p.get("action") == "store" and p["store"]["farmer_said_yes"] \
                and not p["store"]["operator_signed"]:
            return "witness the loan"
        if any(e.type == "quality_claim" for e in v.events) and v.state is not State.PAID:
            return "buyer's quality claim to look at"
        return None

    SEALED = ("price_per_qtl", "payment_delay_days", "pickup_by_buyer", "quantity_qtl", "mandi", "distance_km")

    def case_out(v: CaseView) -> dict:
        """The farmer's own view of his lot. While the round is open the bids are sealed for him too: he sees
        how many came in, not what they say, so nothing on this screen can be passed to a late bidder."""
        d = v.model_dump(mode="json")
        if v.state is State.BIDDING:
            for b in d["bids"]:
                for k in SEALED:
                    b[k] = None
            since = max((e["seq"] for e in d["events"] if e["type"] == "bids_invited"), default=0)
            for e in d["events"]:
                if e["type"] == "bid_received" and e["seq"] > since:
                    e["data"] = {"bid_id": e["data"].get("bid_id"), "sealed": True}
        if d.get("lot") is not None:
            d["lot"]["acres"] = v.lot.acres  # always in his view, null when not given (the case file leaves it out)
        d["pending"] = pending(v)
        d["terminal"] = v.state in TERMINAL
        d["rest"] = rest_of(v)
        return d

    def rest_of(v: CaseView) -> dict | None:
        """Where every quintal is. A buyer may take only part of a lot (his bid says how much). Once the farmer has
        chosen such a bid: how much he listed, how much is in this sale, how much is not sold, and the lot the rest
        was listed as, when he has listed it (POST /api/cases/{cid}/rest). None when the whole lot is in the sale."""
        if not v.lot or not v.chosen or v.chosen.get("action") != "sell":
            return None
        bid = next((r for r in v.ranking if r["bid_id"] == v.chosen.get("bid_id")), None)
        if bid is None:
            return None
        sold = min(float(bid["quantity_qtl"]), v.lot.quantity_qtl)
        rest = round(v.lot.quantity_qtl - sold, 2)
        if rest < C.LOT_QTL_HARD_MIN:
            return None
        listed = next((e.data for e in reversed(v.events) if e.type == "rest_listed"), None)
        return {"listed_qtl": v.lot.quantity_qtl, "sold_qtl": sold, "rest_qtl": rest,
                "rest_case_id": listed["case_id"] if listed else None}

    @app.post("/api/cases/{cid}/rest")
    def list_the_rest(cid: str, request: Request):
        """The lot's farmer: list what the chosen buyer did not take as a lot of its own (same crop, place and
        language; no debt is carried, the debt is settled on the first sale). Once per lot: a second call returns the
        lot already made."""
        need(request, "farmer", case_id=cid)
        v = get(cid)
        r = rest_of(v)
        if r is None:
            raise HTTPException(409, {"code": "NOTHING_LEFT", "message": "the whole lot is in this sale"})
        new = r["rest_case_id"]
        if new is None:
            f = server.farmer(v.farmer_id) or {"name": v.payee_name}
            lot = v.lot.model_copy(update={"quantity_qtl": r["rest_qtl"], "acres": None})
            new = list_lot(v.farmer_id, f, lot, None, "", v.lang)
            with lock:
                agent._emit(agent.view(cid), ("rest_listed", "farmer", {"case_id": new, "quantity_qtl": r["rest_qtl"]}))
        out = case_out(run(new))
        out["farmer_key"] = keys.issue("farmer", new)
        return out

    OPERATOR_EVENTS = {"bids_invited", "truck_booked", "picked_up", "warehouse_booked", "stopped", "payout_held",
                       "quality_claim", "pickup_refused", "recovery", "paid_out", "loan_paid_out", "back_to_farmer"}

    def operator_view(v: CaseView) -> dict:
        """What the Cafe operator may see of someone else's lot: enough to help, not enough to trade on. No farmer
        id, no debts, no bids, no ranking, no slip, none of what was said. A case Bele has stopped and handed to
        him keeps the stop reason; the farmer brings his own phone for anything more."""
        p = pending(v) or {}
        store = None
        if p.get("kind") == "confirm" and p.get("action") == "store":
            s = p["store"]
            store = {"amount_paise": s["amount_paise"], "farmer_said_yes": s["farmer_said_yes"],
                     "operator_signed": s["operator_signed"]}
        return {"case_id": v.case_id, "view": "operator", "state": v.state.value, "terminal": v.state in TERMINAL,
                "lang": v.lang,  # the language the lot runs in: the operator needs it to help him, it is not a secret
                "lot": {"crop": v.lot.crop, "quantity_qtl": v.lot.quantity_qtl, "home_mandi": v.lot.home_mandi} if v.lot else None,
                "assisted": v.assisted_by is not None, "needs_cafe": needs_cafe(v), "stop_reason": v.stop_reason,
                "plan": v.plan, "waiting_on": p.get("kind"), "store": store,
                "truck": ({**{k: v.truck.get(k) for k in ("vehicle", "pickup_at", "shared_with")},
                           # that a transporter the Cafe registered holds this truck; nothing more about him
                           "registered_transporter": bool(v.truck.get("transporter_id"))} if v.truck else None),
                "warehouse": v.warehouse,
                # that a harvest machine is booked and for which day; nothing about who, the machine or the hire
                "harvest": {"status": v.harvest["status"], "date": v.harvest["date"]} if v.harvest else None,
                "events": [{"seq": e.seq, "type": e.type, "at": e.at.isoformat(), "actor": e.actor.split(":")[0],
                            "simulated": e.simulated} for e in v.events if e.type in OPERATOR_EVENTS]}

    # ------------------------------------------------------------------ JanAI Cafe operator

    @app.post("/api/cases/{cid}/operator/cosign")
    def cosign(cid: str, request: Request):
        _, operator_id = need(request, "operator")
        v = get(cid)
        p = pending(v)
        if not p or p["kind"] != "confirm" or p.get("action") != "store" or not p["store"]["farmer_said_yes"]:
            # a witness signs after the thing he witnesses: the farmer's own yes to the loan terms read to him
            raise ValueError("no loan is waiting for a witness: the farmer has not said yes to one")
        with lock:
            agent.approve(cid, Gate.STORE_AND_PLEDGE, p["amount_paise"], "operator", "cafe",
                          f"witness, not guarantor: {operator_id}")
            agent.choose(cid, "store")
        return operator_view(run(cid))

    @app.post("/api/cases/{cid}/relist")
    def relist(cid: str, request: Request):
        role, _ = need(request, "farmer", "operator", case_id=cid)
        get(cid)
        with lock:
            agent.relist_from_storage(cid)
        v = run(cid)
        return case_out(v) if role == "farmer" else operator_view(v)

    @app.post("/api/operator/buyers")
    def register_buyer(body: BuyerIn, request: Request):
        _, operator_id = need(request, "operator")
        if server.buyer_by_name(body.name):
            raise ValueError("a buyer with this name is already registered")
        if body.kind == "retailer" and body.crops and not set(body.crops) <= set(C.RETAILER_CROPS):
            raise ValueError(f"a store buys {', '.join(C.RETAILER_CROPS)} only")
        bid = "W" + uuid.uuid4().hex[:7].upper()
        server.add_buyer(bid, body.name, body.kind, body.mandi, operator_id, clock.now(), body.crops)
        return {"buyer_id": bid, "name": body.name, "kind": body.kind, "crops": buyer_crops(body.kind, body.crops),
                "buyer_key": keys.issue("buyer", bid)}

    # ------------------------------------------------------------------ buyers (privacy-filtered)

    def open_lots() -> dict[str, CaseView]:
        out = {}
        for cid, _f, _at in agent.store.list_cases():
            v = agent.view(cid)
            if v.state is State.BIDDING and v.lot:
                out[keys.public_lot_id(cid)] = v
        return out

    @app.get("/api/buyer/supply")
    def buyer_supply(request: Request):
        """What is coming up for sale within reach of this buyer, week by week, so he can plan trucks and money:
        lots farmers have agreed to show (counts and quintals, never who), beside what his yard usually receives in
        that week of the year. And his own standing: how he has paid so far."""
        from bele.geo import road_km

        _, bid = need(request, "buyer")
        b = server.buyer(bid)
        if b is None:
            raise HTTPException(403, {"code": "FORBIDDEN", "message": "buyer not registered"})
        today = clock.now().date()
        rows = [r for r in records.supply_calendar(agent.all_views(), today)
                if r["near"] not in MANDIS or road_km(b["mandi"], r["near"]) <= C.INVITE_RADIUS_KM]
        weeks = sorted({r["week_start"] for r in rows} | {(today - timedelta(days=today.weekday())).isoformat()})
        usual = {}
        for w in weeks:
            u = (arrivals_box.get(b["mandi"]) or {}).get(date.fromisoformat(w).isocalendar().week)
            if u:
                usual[w] = u
        st = agent.standing().get(bid) or {"won": 0, "paid_on_time": 0, "paid_late": 0, "never_paid": 0}
        return {"within_km": C.INVITE_RADIUS_KM, "of": b["mandi"], "listed": rows,
                "usual_yard_arrivals": {"mandi": b["mandi"], "by_week": usual,
                                        "source": "Agmarknet arrivals, same week of the year in past years"},
                "your_standing": {k: st[k] for k in ("won", "paid_on_time", "paid_late", "never_paid")},
                "rules": {"no_payin_cooldown_days": C.NO_PAYIN_COOLDOWN_DAYS, "fee_per_qtl": C.BUYER_FEE_PER_QTL}}

    @app.get("/api/buyer/me")
    def buyer_me(request: Request):
        _, bid = need(request, "buyer")
        b = server.buyer(bid)
        if b is None:
            raise HTTPException(403, {"code": "FORBIDDEN", "message": "buyer not registered"})
        return {"buyer_id": bid, "name": b["name"], "kind": b["kind"], "mandi": b["mandi"],
                "crops": buyer_crops(b["kind"], b["crops"])}

    # ------------------------------------------------------------------ what a buyer needs this week (no price)

    def need_out(n: dict) -> dict:
        wk = date.fromisoformat(n["week_start"])
        y, w, _ = wk.isocalendar()
        return {"need_id": n["id"], "crop": n["crop"], "quantity_qtl": n["quantity_qtl"], "week_start": n["week_start"],
                "iso_week": f"{y}-W{w:02d}", "open": n["open"]}

    def registered_buyer(request: Request) -> tuple[str, dict]:
        _, bid = need(request, "buyer")
        b = server.buyer(bid)
        if b is None:
            raise HTTPException(403, {"code": "FORBIDDEN", "message": "buyer not registered"})
        return bid, b

    @app.post("/api/buyer/needs")
    def post_need(body: NeedIn, request: Request):
        """He says what he needs in a week: crop and quintals. Farmers hear it only as a count of buyers by kind;
        his name and his quantity are never shown to them, and his price stays sealed in his bid."""
        bid, b = registered_buyer(request)
        if body.crop not in buyer_crops(b["kind"], b["crops"]):
            raise HTTPException(403, {"code": "FORBIDDEN", "message": f"you are registered to buy "
                                      f"{', '.join(buyer_crops(b['kind'], b['crops']))}, not {body.crop}"})
        this = week_start(clock.now().date())
        wk = date.fromisoformat(body.week)
        if wk < this or wk > this + timedelta(weeks=C.DEMAND_WEEKS_AHEAD):
            raise ValueError(f"week: this week or up to {C.DEMAND_WEEKS_AHEAD} weeks ahead")
        nid = server.add_need(bid, body.crop, body.quantity_qtl, body.week, clock.now())
        return next(need_out(n) for n in server.needs_of(bid) if n["id"] == nid)

    @app.get("/api/buyer/needs")
    def my_needs(request: Request):
        bid, _b = registered_buyer(request)
        return [need_out(n) for n in server.needs_of(bid)]

    @app.delete("/api/buyer/needs/{need_id}")
    def close_need(need_id: int, request: Request):
        bid, _b = registered_buyer(request)
        if not 0 < need_id < 2**63 or not server.close_need(bid, need_id):
            raise HTTPException(404, {"code": "NOT_FOUND", "message": "no open need of yours with this id"})
        return {"closed": need_id}

    @app.get("/api/buyer/lots")
    def buyer_lots(request: Request):
        need(request, "buyer")
        lots = []
        for pid, v in open_lots().items():
            inv = [e for e in v.events if e.type == "bids_invited"][-1].data
            lots.append({"lot_id": pid, "crop": v.lot.crop, "quantity_qtl": v.lot.quantity_qtl,
                         # how this unnamed seller's earlier lots weighed and tested against what he had said
                         "seller_record": records.seller_record(agent.views_of(v.farmer_id)),
                         "grade": v.lot.grade, "area": f"near {v.lot.home_mandi}",
                         "bids_close_at": v.bid_round_closes_at,
                         # the rules he bids under, fixed before the bid: nothing is invented at the gate
                         # the village load is the one figure that moves while the round is open: a neighbour may
                         # list after this lot went out. It is a count and a weight, nothing about who
                         "terms": {**{k: x for k, x in (inv.get("terms") or {}).items() if k != "village_load"},
                                   **({"village_load": load} if (load := agent._village_load(v)) else {})}})
        return lots  # never: case id, farmer id, village, phone, dues, trader, other bids

    def bid_price_check(crop: str, mandi: str, price: float) -> None:
        """A bid outside C.BID_PRICE_BAND of the reference price is refused (a likely typo or a griefing bid). The
        same rule is asked by the deal level's quote, so the buyer hears it before any deposit is shown."""
        ref = pb.reference(crop, mandi)
        if ref is None:
            raise ValueError("no reference price for this crop at this mandi; the Cafe confirms such bids by phone")
        lo, hi = C.BID_PRICE_BAND
        if not (lo * ref <= price <= hi * ref):
            raise HTTPException(400, {"code": "PRICE_FAR", "ref_per_qtl": round(ref), "mandi": mandi,
                                      "message": f"₹{price:g} is far from the market (about ₹{ref:,.0f} a quintal at "
                                                 f"{mandi}); the Cafe confirms such bids by phone"})

    app.state.bid_price_check = bid_price_check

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
        bid_price_check(v.lot.crop, body.mandi, body.price_per_qtl)
        replaced = any(b["buyer_id"] == buyer_id for b in v.bids)
        bid = {"bid_id": f"{v.case_id}-w-{uuid.uuid4().hex[:6]}", "buyer_id": buyer_id,
               "buyer_name": buyer["name"], "buyer_kind": buyer["kind"], "mandi": body.mandi,
               "price_per_qtl": body.price_per_qtl, "quantity_qtl": body.quantity_qtl,
               "distance_km": round(farm_to_mandi_km(v.lot.home_mandi, body.mandi), 1),
               "payment_delay_days": body.payment_delay_days, "pickup_by_buyer": body.pickup_by_buyer, "firm": True}
        deal = getattr(app.state, "deal_bid", None)  # set only with the deal lock on (levels/deal): deposit first
        if deal is not None:
            return deal(v, buyer_id, bid, replaced)
        with lock:
            agent._emit(agent.view(v.case_id), ("bid_received", f"buyer:{buyer_id}", bid, False))
        return {"ok": True, "bid_id": bid["bid_id"].split("-w-")[1], "sealed": True, "replaced_your_earlier_bid": replaced}

    # ------------------------------------------------------------------ demo controls (BELE_DEMO=1 only)

    @app.post("/api/demo/session")
    def demo_session():
        """The single-screen stage demo plays the farmer, the Cafe, a buyer and a transporter at once, so it is handed
        the Cafe's, one buyer's and one transporter's keys. Farmer keys are never handed out here: only the phone that listed a lot holds its key."""
        if not demo_on:
            raise HTTPException(404, {"code": "NOT_FOUND", "message": "demo controls are off (BELE_DEMO=1 turns them on)"})
        op = sorted(operators)[0]
        b = server.buyer_by_name(DEMO_BUYER[0])
        if b is None:
            server.add_buyer("WDEMO001", *DEMO_BUYER, op, clock.now())
            b = server.buyer("WDEMO001")
        t = server.transporter_by_name(DEMO_TRANSPORTER[0])
        if t is None:
            server.add_transporter("VDEMO001", *DEMO_TRANSPORTER, "7 t LCV", C.TRUCK_CAPACITY_QTL, op, clock.now())
            t = server.transporter("VDEMO001")
        return {"operator_key": keys.issue("operator", op), "operator_id": op, "demo_key": keys.issue("demo", "stage"),
                "buyer_key": keys.issue("buyer", b["buyer_id"]), "buyer": {"name": b["name"], "mandi": b["mandi"]},
                "transporter_key": keys.issue("transporter", t["transporter_id"]),
                "transporter": {"name": t["name"], "mandi": t["mandi"]},
                # a demo combine harvester at Davangere (api/machines.py), only when that role is switched on
                **(machines_demo(op) if machines_demo else {}),
                # the stage phone registers this sample number through the real one-time-code route
                "sample_farmer": {"phone": "9900011122", "name": "Basavaraj"}}

    @app.post("/api/demo/advance")
    def advance(body: AdvanceIn, request: Request):
        need_demo(request)
        clock.advance(body.minutes)
        with lock:
            for cid, _f, _at in agent.store.list_cases():
                if agent.view(cid).state not in TERMINAL:
                    agent.run(cid)
        return {"now": clock.now().isoformat(), "demo_offset_min": clock.offset.total_seconds() / 60}

    @app.post("/api/demo/neighbours")
    def neighbours(request: Request):
        """Stage control: two neighbours from the same village cluster list the same crop, so the village load can
        be shown. They are ordinary lots that go through the ordinary bid round; each has said yes to sharing his
        lot and has no dues."""
        need_demo(request)
        made = []
        with lock:
            for i, name in enumerate(("Shivappa", "Lakshmamma")):
                fid = f"demo-neighbour-{i + 1}"
                cid = agent.new_case(fid, Lot(crop="maize", quantity_qtl=20, home_mandi="Davangere",
                                              village_cluster="Mayakonda"), None, payee_name=name)
                agent.approve(cid, Gate.SHARE_LOT, None, "farmer", "voice", get_lang("kn").tap_words["yes"])
                agent.run(cid)
                made.append(cid)
        return {"cases": made}

    # invented demo farmers at three other villages: (farmer id, name, crop, quintals, home mandi, village cluster,
    # harvest in N days by the server's clock, acres). Only the stage control below lists them.
    NEARBY_DEMO = (("demo-nearby-1", "Manjappa", "onion", 35, "Harihara", "Kondajji", 3, 4.0),
                   ("demo-nearby-2", "Gangamma", "maize", 60, "Honnali", "Kunkuva", 6, 5.0),
                   ("demo-nearby-3", "Ravikumar", "tomato", 12, "Davangere", "Hadadi", 0, 1.0))

    @app.post("/api/demo/nearby-lots")
    def nearby_lots(request: Request):
        """Stage control: three lots at other villages, so a buyer's nearby list shows its ordering (every other demo
        lot is at one place). Ordinary shared lots through the ordinary flow, like the neighbours: each farmer has said
        yes to sharing and has no dues, and the simulated buyers bid on them as on any lot. A farmer who already has a
        lot still open is skipped, so a second press adds nothing. Their ids come from a sequence of their own: with
        BELE_DEMO_IDS the sample lot keeps its id, and so its seeded bids and ranking, whatever order the stage uses."""
        import random

        need_demo(request)
        made = []
        with lock:
            saved = agent._ids
            agent._ids = random.Random("bele-demo-nearby-lots")
            try:
                for fid, name, crop, qty, mandi, cluster, days, acres in NEARBY_DEMO:
                    if any(v.state not in TERMINAL for v in agent.views_of(fid)):
                        continue
                    ready = (clock.now().date() + timedelta(days=days)).isoformat()
                    cid = agent.new_case(fid, Lot(crop=crop, quantity_qtl=qty, home_mandi=mandi, village_cluster=cluster,
                                                  ready_date=ready, acres=acres), None, payee_name=name)
                    agent.approve(cid, Gate.SHARE_LOT, None, "farmer", "voice", get_lang("kn").tap_words["yes"])
                    agent.run(cid)
                    made.append(cid)
            finally:
                agent._ids = saved
        return {"cases": made}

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
    import concurrent.futures as _cf

    TTS_WAIT_SECONDS = 3.0   # how long a tap waits for server speech before the phone's own voice takes over
    TTS_REST_SECONDS = 600.0  # a provider that refused (quota, overload) is not asked again for ten minutes
    tts_rest: dict[str, float] = {}
    tts_pool = _cf.ThreadPoolExecutor(max_workers=4, thread_name_prefix="tts")

    @app.post("/api/tts")
    def tts(body: SpeakIn, request: Request):
        role, subject = need(request, "farmer", "operator", "buyer", "demo", "person")
        lang = body.lang or DEFAULT_LANG
        cid = body.case_id or (subject if role == "farmer" else None)
        if cid is not None:
            if role == "farmer" and cid != subject:
                raise HTTPException(403, {"code": "FORBIDDEN", "message": "a farmer key cannot do this"})
            lang = get(cid).lang  # the case's language wins: he hears his lot in the language he listed it in
        if voice is None and speaker is None:
            raise HTTPException(503, {"code": "VOICE_OFF", "message": "voice disabled"})
        # Azure speaks first when it is set up (about 1 s, monthly quota); Gemini is the second voice.
        # Nobody waits on a voice that is not answering: a provider that failed rests for TTS_REST_SECONDS (the call
        # returns 503 at once and the phone reads the text with its own voice), and one that is slow is left to finish
        # in the background (its audio is cached for the next tap) while this call returns after TTS_WAIT_SECONDS.
        import concurrent.futures as cf

        now_m = time.monotonic()
        for name, speak in (("azure", speaker.speak if speaker else None), ("gemini", voice.speak if voice else None)):
            if speak is None or tts_rest.get(name, 0.0) > now_m:
                continue

            def work(name=name, speak=speak):
                try:
                    return speak(body.text, lang)
                except RuntimeError as e:  # overloaded or over quota: rest it; the text is still on screen
                    tts_rest[name] = time.monotonic() + TTS_REST_SECONDS
                    log.warning("tts failed (%s): %s", name, str(e)[:120])
                    return None

            fut = tts_pool.submit(work)
            try:
                audio = fut.result(timeout=TTS_WAIT_SECONDS)
            except cf.TimeoutError:
                continue
            if audio:
                return Response(audio, media_type="audio/wav", headers={"x-bele-voice": name, "x-bele-lang": lang})
        raise HTTPException(503, {"code": "VOICE_BUSY", "message": "the speech service is busy; read the message on screen"})

    @app.get("/api/evidence")
    def evidence():
        return evidence_summary(EVIDENCE)

    # the third channel, Call Bele (telephone line simulated): same engine, same gates, its own key role "call"
    from types import SimpleNamespace

    from bele.api.call import mount_call

    mount_call(app, SimpleNamespace(agent=agent, server=server, keys=keys, clock=clock, lock=lock, demo_on=demo_on,
                                    pending=pending, apply_reply=apply_reply, get=get, run=run, list_lot=list_lot,
                                    person=person, farmer_id_of=farmer_id_of, ReplyIn=ReplyIn, LotIn=LotIn,
                                    DuesInApi=DuesInApi))

    # the fourth role, the transporter, and the buyer's won lots: same lots, same sale (api/transport.py)
    from bele.api.transport import mount_transport

    mount_transport(app, SimpleNamespace(agent=agent, server=server, keys=keys, clock=clock, lock=lock, need=need,
                                         registered_buyer=registered_buyer))

    # the buyer's market screens: lots near him and where he could sell one (api/market.py), read-only
    from bele.api.market import mount_market

    mount_market(app, SimpleNamespace(agent=agent, keys=keys, clock=clock, registered_buyer=registered_buyer,
                                      buyer_crops=buyer_crops))
    # the fifth role, the harvest machine owner, and booking a machine for a lot (api/machines.py)
    # OFF unless BELE_HARVEST_MACHINES=1 (final spec, 16 Dec 2026): not mounted, so none of its routes exist
    machines_demo = None
    if machines_on:
        from bele.api.machines import mount_machines

        machines_demo = mount_machines(app, SimpleNamespace(agent=agent, keys=keys, clock=clock, lock=lock, need=need,
                                                            registered_buyer=registered_buyer))

    # the levels of the final spec (docs/FINAL_SPEC_CONTRACT.md): each lives in its own module under bele/levels/ and
    # mounts its own routes on the same app, store and keys. A level that is not built yet mounts nothing.
    from bele.levels import mount_levels

    mount_levels(app, SimpleNamespace(agent=agent, server=server, keys=keys, clock=clock, lock=lock, need=need,
                                      registered_buyer=registered_buyer, buyer_crops=buyer_crops, demo_on=demo_on,
                                      operators=operators, price_book=pb, ranges=ranges, person=person,
                                      farmer_id_of=farmer_id_of, get=get, run=run, need_demo=need_demo,
                                      voice=voice, speaker=speaker, failures=failures, machines_on=machines_on,
                                      root=ROOT, data=DATA, evidence=EVIDENCE, deal_lock=deal_on,
                                      needs_cafe=needs_cafe, pending=pending))

    # prototype only (BELE_STAND_IN=1, set by the seeded entry point): the people nobody plays. Every few seconds each
    # open lot is run on the clock (so a round closes and a truck loads without anyone polling), and a SAMPLE farmer
    # of the seed answers what waits for him: he takes the best offer, confirms it, and says yes to the payout. Each
    # such answer is preceded by a `stand_in` event marked simulated. A lot listed by a person is never answered.
    if demo_on and os.environ.get("BELE_STAND_IN") == "1":
        def sample_farmers() -> set[str]:
            try:
                return set(json.loads(server.get("seed_farmers") or "[]"))
            except Exception:  # noqa: BLE001
                return set()

        def sample_buyers() -> set[str]:
            try:
                return {f"buyer:{b}" for b in json.loads(server.get("seed_buyers") or "[]")}
            except Exception:  # noqa: BLE001
                return set()

        def stand_in_tick() -> None:
            sample, sample_b = sample_farmers(), sample_buyers()
            with lock:
                for cid, farmer, _at in agent.store.list_cases():
                    try:
                        v = agent.view(cid)
                        if v.state in TERMINAL:
                            continue
                        v = agent.run(cid)
                        if farmer not in sample:
                            continue
                        p = pending(v) or {}
                        intent = ({"intent": "choose_option", "option": 1} if p.get("kind") == "choose" and p.get("options")
                                  else {"intent": "yes"} if (p.get("kind") == "confirm" and p.get("action") == "sell")
                                  or p.get("kind") == "payout" else None)
                        if p.get("kind") == "weigh":
                            # weigh first: the sample farmer is at his field once the buyer is, and types the slip's weight
                            intent = ({"intent": "here"} if p["buyer_here"] and not p["farmer_here"] else
                                      {"intent": "weight", "net_qtl": p["slip"]["net_qtl"]}
                                      if p["slip"] and p["farmer_entered"] is None else None)
                        # only where a person is on the other side: his bid is among the offers, or he carries the load
                        human = any(e.type == "bid_received" and not e.simulated and e.actor not in sample_b
                                    and e.at > clock.now() - timedelta(days=2) for e in v.events) or bool((v.truck or {}).get("transporter_id"))
                        if intent and p.get("kind") == "payout" and (v.truck or {}).get("transporter_id"):
                            # a person is carrying this load under held payments: the sample farmer waits for his drop
                            # proof, or the job would read "paid" before he could post it and his deposit would stay held
                            esc = getattr(app.state, "escrow", None)
                            b_id = v.truck.get("booking_id")
                            if esc is not None and esc.store.job_row(b_id) is not None and not esc.store.proofs(b_id, "drop"):
                                intent = None
                        if intent and human:
                            agent._emit(v, ("stand_in", "agent", {"for": "sample farmer", "answer": intent,
                                                                  "why": "nobody holds this sample farmer's phone"}, True))
                            apply_reply(cid, ReplyIn(**intent), "tap")
                    except Exception as e:  # noqa: BLE001  one lot must never stop the tick
                        log.debug("stand-in: %s skipped: %s", cid, str(e)[:120])
                for fn in getattr(app.state, "stand_ins", []):
                    _safe(fn)

        def stand_in_loop() -> None:
            while True:
                time.sleep(4)
                _safe(stand_in_tick)

        app.state.stand_in_tick = stand_in_tick
        if os.environ.get("BELE_STAND_IN_THREAD", "1") == "1":
            threading.Thread(target=stand_in_loop, daemon=True, name="bele-stand-in").start()

    if WEB_DIST.exists():
        app.mount("/assets", StaticFiles(directory=WEB_DIST / "assets"), name="assets")

        @app.get("/{path:path}")
        def spa(path: str):
            # an unknown /api path is a 404 in JSON, never the page: a guessed id must not read as "200"
            if path == "api" or path.startswith("api/"):
                raise HTTPException(404, {"code": "NOT_FOUND", "message": "no such endpoint"})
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
    s_name, sc = newest("S-scenarios_*.json")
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
                 "recovered": sum(sum(r["failures_injected_and_recovered"].values()) for r in runs),
                 "what_happened": {k: sum(r.get("what_happened", {}).get(k, 0) for r in runs)
                                   for k in sorted({k for r in runs for k in r.get("what_happened", {})})}}
    return {"forecast": {"file": f_name, "by_horizon_weeks": f and f["by_horizon_weeks"]},
            "data": data_summary(folder.parent / "data"),
            "forecast_test": forecast_test_summary(folder),
            "where": {"file": w_name, **({k: w["where"][k] for k in ("mean_gain_per_qtl", "median_gain_per_qtl",
                                                                    "mean_gain_per_lot", "share_weeks_better_elsewhere",
                                                                    "farmer_weeks")} if w else {})},
            # every variant of the replay; the panel leads with the product's own setup (60 km invite radius,
            # the ladder's own truck costs, this week's bids)
            "where_variants": (w or {}).get("where_variants"),
            "when": {"file": w_name, **(w["when"]["held_out_2015_2017"] if w else {})},
            "agent": agent,
            "http": {"file": x_name, **({k: x[k] for k in ("probes", "held", "failed")} if x else {})},
            "scenarios": {"file": s_name, **({k: sc[k] for k in ("scenarios", "passed", "failed", "failed_ids")} if sc else {})},
            "voice": {"file": v_name, **({k: vv.get(k) for k in ("n", "errors", "completed", "lots_fully_correct",
                                                                "wrong_fields", "wrong_fields_flagged_by_checker", "field_counts")}
                                         if vv else {})}}


def data_summary(data: Path) -> dict | None:
    """What the forecast is trained and tested on, read from each dataset's own SOURCE file (none is typed by hand)."""
    import json

    def read(p: Path):
        return json.loads(p.read_text()) if p.is_file() else None

    arr, prices, rain = (read(data / "national" / "maize" / "ARRIVALS_SOURCE.json"),
                         read(data / "recent" / "maize" / "SOURCE.json"), read(data / "national" / "maize" / "RAIN_SOURCE.json"))
    if not arr:
        return None
    msp = data / "national" / "maize" / "msp.csv"
    msp_years = [ln.split(",")[0] for ln in msp.read_text().splitlines()[1:]] if msp.is_file() else []
    old_files = sorted((data / "raw" / "maize").glob("*.csv"))
    return {"crop": "maize",
            "states": ["Karnataka", "Maharashtra", "Madhya Pradesh", "Andhra Pradesh", "Tamil Nadu"],
            "arrival_rows": arr["agmarknet"]["rows"], "arrivals_from": "2008", "arrivals_to": arr["agmarknet"]["last_day"],
            "price_years": f"{old_files[0].stem if old_files else '2008'} to {prices['last_day'][:4] if prices else ''}",
            "price_yards": len(prices["per_yard"]) if prices else None, "price_to": prices and prices["last_day"],
            "rain_points": len(rain["points"]) if rain else 0, "msp_seasons": f"{msp_years[0]} to {msp_years[-1]}" if msp_years else None,
            "sources": ["Agmarknet 2.0 (agmarknet.gov.in)", "data.gov.in (own key)", "CEDA Ashoka", "NASA POWER rainfall",
                        "Agriculture Ministry MSP"]}


def forecast_test_summary(folder: Path) -> dict | None:
    """The newest driver-model backtest on the full data (phase 2c), as written by eval/forecast_drivers.py."""
    import json

    files = sorted(folder.glob("R-forecast-drivers2c_maize_*.json"))
    if not files:
        return None
    r = json.loads(files[-1].read_text())
    m = r["results"][r["chosen_on_validation"]]
    t4, t8 = m["test"]["4"], m["test"]["8"]
    return {"file": files[-1].name, "test_years": "2023 to 2026", "rows": t4["n"],
            "mape_4w": t4["mape_model"], "mape_persistence_4w": t4["mape_persistence"],
            "mape_8w": t8["mape_model"], "mape_persistence_8w": t8["mape_persistence"], "mape_chronos_4w": t4["mape_chronos"],
            "direction_4w": t4["direction_hit"], "coverage": {h: m["test_rolling_cqr"][h]["coverage"] for h in ("4", "8")},
            "by_year_4w": m.get("test_by_year", {}).get("4"), "passed_bar": r["pass"],
            "rupees_hold_rule": {h: r["phase3_rupees_vs_sell_today"][h]["model_mid"] for h in ("4", "8")}}


def _safe(fn):
    try:
        fn()
    except Exception as e:  # pragma: no cover
        log.warning("warmup failed: %s", e)
