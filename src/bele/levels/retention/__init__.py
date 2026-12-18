"""L5 time and retention (final spec, docs/FINAL_SPEC_CONTRACT.md section 5): standing crops and the agenda with alerts
made on clock ticks (F11), the split plan, the sales statement for credit, the floor guarantee calculator (F7), the crop
advisor (F8) and what each party gains. Mounted by bele.levels.mount_levels; api/app.py is not edited.

Nothing here opens a round, moves money or changes a case's state. The case state machine and settle() are untouched.
Who: "a registered farmer" is a key bound to him: his verified number (person key) or the key of one of his lots.

Endpoints (method, path, who, never returns):
  POST /api/farmer/crops          farmer   a standing crop (crop, acres, expected harvest date, home mandi)
  GET  /api/farmer/agenda         farmer   phases, next action, alerts (ticks written up to the server's today)
  POST /api/retention/tick        demo key or the Cafe: write the alerts due for every farmer (the stage clock)
  GET  /api/farmer/split          farmer   sell part now, store the rest, as figures from the existing rule (plan)
  GET  /api/passbook/statement    farmer, or a bank holding his shared passbook key: income by season
  GET  /api/guarantee/quote       farmer   the floor guarantee calculator (plan: true, no money moves)
  POST /api/advisor/ask           farmer who sells on Bele (see ADVISOR_RULE): text, photo or voice
  GET  /api/gains                 public   what each party gains, from rules and numbers of record
None returns another farmer's data, a bid, a buyer's name, a lender's name to anyone but the farmer, or a case id to a
bank.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from fastapi import File, Form, HTTPException, Query, Request, UploadFile  # module level: postponed annotations
from pydantic import BaseModel, Field, field_validator

from bele import constants as C
from bele.agent.case import State
from bele.geo import MANDIS

from . import params as P
from .advisor import ask as advisor_ask
from .advisor import load_corpus
from .agenda import Agenda
from .gains import gains as gains_table
from .guarantee import quote as guarantee_quote
from .split import split_plan
from .statement import statement as season_statement
from .store import RetentionStore

GETS = {"public": {"/api/gains"},
        "farmer": {"/api/farmer/agenda", "/api/farmer/split", "/api/passbook/statement", "/api/guarantee/quote"}}
GET_QUERY = {"/api/farmer/split": {"crop": "maize", "quantity_qtl": "20"},
             "/api/guarantee/quote": {"crop": "maize", "quantity_qtl": "20"}}
GET_ALSO_OK: dict[str, list[int]] = {}

ADVISOR_RULE = ("the crop advisor is a benefit for farmers who sell on Bele: a registered farmer with at least one lot "
                "that went out to buyers on Bele (he said yes to sharing it) or a sale closed on Bele")


class CropIn(BaseModel):
    crop: str
    acres: float = Field(gt=0, le=P.ACRES_MAX)
    harvest_date: str = Field(min_length=10, max_length=10)
    home_mandi: str
    village_cluster: str | None = Field(default=None, max_length=40)

    @field_validator("crop")
    @classmethod
    def _crop(cls, v: str) -> str:
        if v not in C.CROPS:
            raise ValueError(f"one of {', '.join(C.CROPS)}")
        return v

    @field_validator("home_mandi")
    @classmethod
    def _mandi(cls, v: str) -> str:
        if v not in MANDIS:
            raise ValueError(f"one of {', '.join(MANDIS)}")
        return v

    @field_validator("harvest_date")
    @classmethod
    def _date(cls, v: str) -> str:
        return date.fromisoformat(v).isoformat()


def _bad(status: int, code: str, message: str) -> HTTPException:
    return HTTPException(status, {"code": code, "message": message})


def mount(app: Any, ctx: Any) -> None:
    store = RetentionStore(ctx.agent.store.engine)
    agenda = Agenda(ctx, store)
    corpus_dir = str(ctx.data / "advisor")
    app.state.retention = {"store": store, "agenda": agenda}

    def who(request: Request) -> tuple[str, str] | None:
        h = request.headers.get("authorization", "")
        tok = (h[7:].strip() if h.lower().startswith("bearer ")
               else request.headers.get("x-bele-key") or request.headers.get("x-bele-person"))
        return ctx.keys.read(tok)

    def farmer_of(request: Request) -> str:
        """His farmer id from his person key (x-bele-person or bearer) or from the key of one of his lots."""
        p = ctx.keys.read(request.headers.get("x-bele-person") or "")
        w = p if p and p[0] == "person" else who(request)
        if w is None:
            raise _bad(401, "UNAUTHENTICATED", "a farmer's key is needed for this")
        role, subject = w
        if role == "person":
            if ctx.server.farmer(subject) is None:
                raise _bad(403, "FORBIDDEN", "this number is not registered")
            return subject
        if role == "farmer":
            return ctx.get(subject).farmer_id
        raise _bad(403, "FORBIDDEN", f"a {role} key cannot do this")

    def lang_of(fid: str, asked: str | None = None) -> str:
        from bele.lang import DEFAULT, LANGUAGES

        if asked is not None:
            if asked not in (*LANGUAGES, "en"):
                raise _bad(422, "INVALID_INPUT", f"lang: one of {', '.join([*LANGUAGES, 'en'])}")
            return asked
        f = ctx.server.farmer(fid)
        return (f or {}).get("lang") or DEFAULT

    # ------------------------------------------------------------ standing crops and the agenda (F11)
    @app.post("/api/farmer/crops")
    def add_crop(body: CropIn, request: Request):
        fid = farmer_of(request)
        today = ctx.clock.now().date()
        h = date.fromisoformat(body.harvest_date)
        if h > today + timedelta(days=P.HARVEST_HORIZON_MAX_DAYS) or h < today - timedelta(days=P.HARVEST_PAST_MAX_DAYS):
            raise _bad(422, "INVALID_INPUT", f"harvest_date: between {P.HARVEST_PAST_MAX_DAYS} days ago and "
                                             f"{P.HARVEST_HORIZON_MAX_DAYS} days ahead")
        with ctx.lock:
            cid = store.add_crop(fid, body.crop, body.acres, h.isoformat(), body.home_mandi, body.village_cluster,
                                 ctx.clock.now().isoformat())
            out = agenda.for_farmer(fid)
        return {"standing_crop_id": cid, "agenda": out}

    @app.get("/api/farmer/agenda")
    def my_agenda(request: Request):
        fid = farmer_of(request)
        with ctx.lock:
            return agenda.for_farmer(fid)

    @app.post("/api/retention/tick")
    def tick_all(request: Request):
        """The stage clock: after the demo clock moves, write every alert now due. The demo key or the Cafe's key."""
        w = who(request)
        if w is None:
            raise _bad(401, "UNAUTHENTICATED", "a Bele key is needed for this")
        if not (w[0] == "operator" or (w[0] == "demo" and ctx.demo_on)):
            raise _bad(403, "FORBIDDEN", f"a {w[0]} key cannot do this")
        fids = set(store.farmers())
        for cid, f, _at in ctx.agent.store.list_cases():
            if ctx.agent.view(cid).state is State.STORED:
                fids.add(f)
        with ctx.lock:
            made = sum(agenda.tick(f) for f in sorted(fids))
        # how many, never whose: the Cafe sees no farmer's alerts here
        return {"today": ctx.clock.now().date().isoformat(), "farmers": len(fids), "alerts_written": made,
                "acts": False}

    # ------------------------------------------------------------ split plan
    @app.get("/api/farmer/split")
    def split(request: Request, crop: str = Query(max_length=20), quantity_qtl: float = Query(gt=0, le=10000),
              mandi: str = Query(default="Davangere", max_length=40), case_id: str | None = Query(default=None, max_length=40)):
        fid = farmer_of(request)
        if crop not in C.CROPS:
            raise _bad(422, "INVALID_INPUT", f"crop: one of {', '.join(C.CROPS)}")
        if mandi not in MANDIS:
            raise _bad(422, "INVALID_INPUT", f"mandi: one of {', '.join(MANDIS)}")
        case = None
        if case_id is not None:
            v = ctx.get(case_id)
            if v.farmer_id != fid:
                raise _bad(404, "NOT_FOUND", "no such lot")
            case = v
        return split_plan(ctx, crop, quantity_qtl, mandi, case)

    # ------------------------------------------------------------ sales record for credit
    @app.get("/api/passbook/statement")
    def passbook_statement(request: Request):
        w = who(request)
        if w is not None and w[0] == "passbook":
            fid = w[1]
        else:
            fid = farmer_of(request)
        return season_statement(ctx.agent.views_of(fid))

    # ------------------------------------------------------------ floor guarantee (F7)
    @app.get("/api/guarantee/quote")
    def guarantee(request: Request, crop: str = Query(default="maize", max_length=20),
                  quantity_qtl: float = Query(default=20, gt=0, le=10000)):
        fid = farmer_of(request)
        if crop not in C.CROPS:
            raise _bad(422, "INVALID_INPUT", f"crop: one of {', '.join(C.CROPS)}")
        return guarantee_quote(ctx, ctx.agent.views_of(fid), crop, quantity_qtl)

    # ------------------------------------------------------------ crop advisor (F8)
    def sells_on_bele(fid: str) -> bool:
        from bele.api.market import is_shared

        return any(is_shared(v) or v.state is State.PAID for v in ctx.agent.views_of(fid))

    @app.post("/api/advisor/ask")
    async def advisor(request: Request, text: str | None = Form(default=None), lang: str | None = Form(default=None),
                      photo: UploadFile | None = File(default=None), audio: UploadFile | None = File(default=None)):
        fid = farmer_of(request)
        if not sells_on_bele(fid):
            raise _bad(403, "ADVISOR_FOR_SELLERS", ADVISOR_RULE)
        lg = lang_of(fid, lang)
        if text is not None and len(text) > P.ADVISOR_TEXT_MAX_CHARS:
            raise _bad(422, "INVALID_INPUT", f"text: at most {P.ADVISOR_TEXT_MAX_CHARS} characters")
        ph = au = None
        if photo is not None:
            b = await photo.read()
            if len(b) > P.ADVISOR_PHOTO_MAX_BYTES:
                raise _bad(413, "TOO_LARGE", "photo too large")
            ph = (b, photo.content_type or "image/jpeg") if b else None
        if audio is not None:
            b = await audio.read()
            if len(b) > P.ADVISOR_AUDIO_MAX_BYTES:
                raise _bad(413, "TOO_LARGE", "voice note too large")
            au = (b, audio.content_type or "audio/webm") if b else None
        if not (text and text.strip()) and ph is None and au is None:
            raise _bad(422, "INVALID_INPUT", "a question is needed: text, a photo or a voice note")
        out = advisor_ask(ctx, load_corpus(corpus_dir), text=text, photo=ph, audio=au, lang=lg)
        store.log_advice(fid, ctx.clock.now().isoformat(), out["mode"], out["outcome"], out["best_score"],
                         [p["id"] for p in out.get("passages", [])])
        return {**out, "lang": lg, "who_may_ask": ADVISOR_RULE}

    # ------------------------------------------------------------ what each party gains
    @app.get("/api/gains")
    def gains():
        return gains_table(ctx.evidence)
