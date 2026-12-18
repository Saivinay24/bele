"""L4: the buyer agent, accounts and identity (docs/levels/BUYERS.md).

Routes (errors as {"error": {"code", "message"}}; money in rupees where the name says so):
  POST /api/accounts/otp                        public       a one-time code to a buyer's or transporter's phone (F9)
  POST /api/accounts/verify                     public       the code, plus first-time details: makes the account and
                                                             returns the ordinary role key; pending until the Cafe
                                                             approves, active at once in demo mode
  GET  /api/accounts/me                         buyer, transporter   his account status and identity (last 4 only)
  POST /api/buyer/identity                      buyer        a Cafe-registered buyer links phone (with its code), bank
                                                             account and licence, once
  GET  /api/operator/accounts                   operator     self-registered accounts (pending first)
  POST /api/operator/accounts/{id}/approve      operator     makes the ordinary buyers / transporters record
  POST /api/operator/accounts/{id}/reject       operator
  POST /api/buyer/needs/voice                   buyer        audio or text to a draft need, read back in his language
  POST /api/buyer/needs/voice/{draft}/confirm   buyer        his yes posts it through the ordinary needs route
  GET  /api/buyer/agent                         buyer        lots matching each open need, ranked; a proposed bid
                                                             when he set a private ceiling
  POST /api/buyer/agent/ceiling                 buyer        set or clear his private max landed price for a need
  POST /api/buyer/agent/place                   buyer        his one tap: recompute by code, then the ordinary bid route
  POST /api/operator/ring-flags/scan            operator (or demo)   run the detector, write new flags
  GET  /api/operator/ring-flags                 operator     the flags, for human review
  POST /api/operator/ring-flags/{id}/review     operator     what the Cafe found; never blocks or punishes anyone
"""

from __future__ import annotations

import re
import secrets
import uuid
from datetime import date, datetime, timedelta
from typing import Any

from fastapi import File, Form, HTTPException, Request, UploadFile
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from bele import constants as C
from bele.api.market import is_shared, is_unsold, harvest_date
from bele.domain.demand import week_start
from bele.lang import en_messages, get as get_lang
from bele.lang.en import CROPS as CROPS_EN
from bele.levels._ai import FALLBACK_NOTE
from bele.levels.buyers import agent as AG
from bele.levels.buyers import params as P
from bele.levels.buyers import rings as R
from bele.levels.buyers.identity import Hasher, check
from bele.levels.buyers.reputation import own_standing
from bele.levels.buyers.store import BuyersStore

GETS = {"buyer": {"/api/accounts/me", "/api/buyer/agent"}, "transporter": {"/api/accounts/me"},
        "operator": {"/api/operator/accounts", "/api/operator/ring-flags"}}

LANGS = ("kn", "te", "hi", "en")
AUDIO_MAX_BYTES = 2_000_000  # a need is a few seconds of speech; the voice listing route takes the same order

LABELS = {"phone": "phone number", "bank_account": "bank account", "licence": "licence number", "name": "name"}


def say(key: str, lang: str, **kw) -> str:
    table = en_messages() if lang == "en" else get_lang(lang).messages
    return table[key].format(**kw)


def crop_word(crop: str, lang: str) -> str:
    return CROPS_EN.get(crop, crop) if lang == "en" else get_lang(lang).crops.get(crop, crop)


def _lang(v: str | None) -> str:
    v = v or "kn"
    if v not in LANGS:
        raise HTTPException(422, {"code": "INVALID_INPUT", "message": f"lang: one of {', '.join(LANGS)}"})
    return v


def _role(v: str) -> str:
    if v not in P.SELF_ROLES:
        raise ValueError(f"role must be one of {', '.join(P.SELF_ROLES)}")
    return v


class AccountOtpIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    role: str
    phone: str = Field(pattern=P.PHONE_PATTERN)
    _r = field_validator("role")(classmethod(lambda cls, v: _role(v)))


class AccountVerifyIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    role: str
    phone: str = Field(pattern=P.PHONE_PATTERN)
    code: str = Field(pattern=r"^\d{6}$")
    # first time only
    name: str | None = Field(default=None, max_length=80)
    mandi: str | None = Field(default=None, max_length=40)
    kind: str | None = Field(default=None, max_length=20)  # buyer: trader | fpo | processor | bulk | retailer
    crops: list[str] | None = Field(default=None, max_length=len(C.CROPS))
    vehicle: str | None = Field(default=None, max_length=40)  # transporter
    capacity_qtl: float | None = Field(default=None, gt=0, le=1000)
    bank_account: str | None = Field(default=None, max_length=40)  # buyer
    licence: str | None = Field(default=None, max_length=40)  # buyer
    _r = field_validator("role")(classmethod(lambda cls, v: _role(v)))


class IdentityIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    phone: str = Field(pattern=P.PHONE_PATTERN)
    code: str = Field(pattern=r"^\d{6}$")
    bank_account: str = Field(max_length=40)
    licence: str = Field(max_length=40)


class ConfirmIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    yes: bool


class CeilingIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    need_id: int
    max_landed_price_per_qtl: float | None = Field(default=None, ge=0.01, lt=100000, multiple_of=0.01)  # null clears it


class PlaceIn(BaseModel):
    """His tap names the lot and the need, nothing else: the price is recomputed by code, never taken from the client."""
    model_config = ConfigDict(extra="forbid")
    lot_id: str = Field(min_length=1, max_length=20)
    need_id: int


class ReviewIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    outcome: str
    note: str | None = Field(default=None, max_length=200)

    @field_validator("outcome")
    @classmethod
    def _o(cls, v: str) -> str:
        if v not in P.REVIEW_OUTCOMES:
            raise ValueError(f"outcome: one of {', '.join(P.REVIEW_OUTCOMES)}")
        return v


def _invalid(e: ValidationError) -> HTTPException:
    first = e.errors()[0]
    field = ".".join(str(x) for x in first["loc"])
    return HTTPException(422, {"code": "INVALID_INPUT", "message": f"{field}: {first['msg']}"})


def _route(app, path: str, method: str):
    return next(r.endpoint for r in app.routes if getattr(r, "path", None) == path and method in getattr(r, "methods", ()))


NEED_SCHEMA = {"type": "OBJECT", "properties": {
    "crop": {"type": "STRING", "enum": [*C.CROPS, "unknown"]},
    "quantity_qtl": {"type": "NUMBER"},
    "weeks_from_now": {"type": "INTEGER"},
    "heard": {"type": "STRING"}}, "required": ["crop", "quantity_qtl", "weeks_from_now", "heard"]}

WORDING_SCHEMA = {"type": "OBJECT", "properties": {"text": {"type": "STRING"}}, "required": ["text"]}


def numbers(text: str, lang: str) -> set[float]:
    """Figures in a span: digits, plus that language's number words (the listing check's own reader)."""
    if lang == "en":
        return {float(x) for x in re.findall(r"\d+(?:\.\d+)?", text.replace(",", ""))}
    from bele.voice.gemini import numbers_in

    return numbers_in(text, lang)


def parse_typed(text: str, lang: str, today: date) -> dict:
    """The fallback reader (no AI key): crop by name in any table, quantity as digits next to a quintal word (or the
    only number said), this week unless he says next week or gives an ISO week or date. Never a price."""
    t = text.strip()
    low = t.lower()
    crop = None
    for c in C.CROPS:
        names = {c, CROPS_EN.get(c, c)} | {get_lang(code).crops.get(c, "") for code in ("kn", "te", "hi")}
        if any(n and n.lower() in low for n in names):
            crop = c
            break
    stems = list(P.QUINTAL_WORDS_LATIN) + [say("buyers_word_quintal", code) for code in LANGS]
    digits = t.replace(",", "")
    for code in ("kn", "te", "hi"):
        digits = digits.translate(get_lang(code).digit_table)
    # Remove dates, prices and malformed quantities before looking for a number.
    digits = re.sub(r"\d{4}-(?:W\d{2}|\d{2}-\d{2})", " ", digits)
    digits = re.sub(r"(?:₹|rs\.?)\s*\d+(?:\.\d+)?|\d+(?:\.\d+)?\s*(?:rupees|rs\b)", " ", digits, flags=re.I)
    digits = re.sub(r"[-−]\s*\d+(?:\.\d+)?|\d+(?:\.\d+)?[eE][+-]?\d+", " ", digits)
    qty = None
    alt = "|".join(re.escape(s) for s in sorted(set(stems), key=len, reverse=True))
    m = re.search(rf"(\d+(?:\.\d+)?)\s*(?:{alt})", digits, flags=re.IGNORECASE)
    if m:
        qty = float(m.group(1))
    else:
        nums = re.findall(r"\d+(?:\.\d+)?", digits)
        if len(nums) == 1:
            qty = float(nums[0])
    if qty is not None and not 0 < qty <= 10000:
        qty = None
    week = week_start(today)
    iso = re.search(r"(\d{4})-W(\d{2})", t)
    day = re.search(r"\d{4}-\d{2}-\d{2}", t)
    if iso:
        week = date.fromisocalendar(int(iso.group(1)), int(iso.group(2)), 1)
    elif day:
        week = week_start(date.fromisoformat(day.group(0)))
    elif any(say("buyers_word_next_week", code).lower() in low for code in LANGS):
        week = week + timedelta(weeks=1)
    return {"crop": crop, "quantity_qtl": qty, "week": week}


def mount(app: Any, ctx: Any) -> None:
    agent, server, keys, clock, need = ctx.agent, ctx.server, ctx.keys, ctx.clock, ctx.need
    store = BuyersStore(agent.store.engine)
    hasher = Hasher(server)
    research = R.ResearchPrices(agent.store.engine)
    app.state.buyers_store = store
    sms = app.state.sms
    post_need = _route(app, "/api/buyer/needs", "POST")
    place_bid = _route(app, "/api/buyer/lots/{lot_id}/bids", "POST")
    from bele.api.app import BidIn, BuyerIn, NeedIn
    from bele.api.transport import TransporterIn

    def otp_subject(role: str, phone: str) -> str:
        # its own prefix, so it can never be a farmer id ("F...") in the shared one-time-code table
        return "A" + role[0].upper() + keys._sig(f"account:{role}:{phone}")[:12].upper()

    def now() -> datetime:
        return clock.now()

    def record_of(role: str, sid: str) -> dict | None:
        return server.buyer(sid) if role == "buyer" else server.transporter(sid)

    def account_out(role: str, sid: str, lang: str = "en") -> dict:
        a = store.account(sid)
        rec = record_of(role, sid)
        if a is None and rec is None:
            raise HTTPException(403, {"code": "FORBIDDEN", "message": f"{role} not registered"})
        status = a["status"] if a else "active"
        msg = {"active": "buyers_active", "pending": "buyers_pending"}.get(status)
        out = {"role": role, "account_id": sid, "status": status, "self_registered": a is not None,
               "name": (a or rec)["name"], "mandi": (a or rec)["mandi"],
               "message": say(msg, lang) if msg else "rejected by the JanAI Cafe",
               "message_en": say(msg, "en") if msg else "rejected by the JanAI Cafe"}
        if role == "buyer":
            ident = store.identity_of(sid)
            out["identity"] = {f"{f}_last4": ident.get(f) for f in P.IDENTITY_FIELDS}
        out["kyc"] = P.KYC_NOTE
        return out

    def key_out(role: str, sid: str, lang: str = "en") -> dict:
        """The ordinary role key, handed out only once the account is active. A pending account gets none: some
        existing read routes check a key's signature only (GET /api/buyer/lots), so a pending person must not hold a
        signed key at all. After the Cafe approves, signing in again with a fresh code returns it."""
        out = account_out(role, sid, lang)
        k = keys.issue(role, sid) if out["status"] == "active" else None
        return {**out, "key": k, f"{role}_key": k}

    def duplicates(fields: dict[str, str], phone_last4: str) -> None:
        for f, v in fields.items():
            owner = store.owner_of(f, hasher(f, v))
            if owner is not None:
                store.refuse(f, owner, phone_last4, now())
                raise HTTPException(409, {"code": "DUPLICATE_IDENTITY", "field": f,
                                          "message": f"this {LABELS[f]} is already on another buyer account; one "
                                                     "identity per buyer"})

    def make_record(a: dict, by: str) -> None:
        if a["role"] == "buyer":
            server.add_buyer(a["account_id"], a["name"], a["kind"], a["mandi"], by, now(), a.get("crops"))
        else:
            server.add_transporter(a["account_id"], a["name"], a["mandi"], a["vehicle"], a["capacity_qtl"], by, now())

    def name_taken(role: str, name: str, but: str | None = None) -> bool:
        rec = server.buyer_by_name(name) if role == "buyer" else server.transporter_by_name(name)
        acc = store.account_by_name(role, name)
        return (rec is not None and rec.get("buyer_id", rec.get("transporter_id")) != but) or \
            (acc is not None and acc["account_id"] != but)

    # ------------------------------------------------------------------ accounts (F9)

    @app.post("/api/accounts/otp")
    def account_otp(body: AccountOtpIn):
        """The farmer's one-time-code machinery (ServerStore.put_otp, the same TTL, tries and simulated SMS), for a
        buyer's or transporter's phone. The code is handed back on screen only in demo mode."""
        sub = otp_subject(body.role, body.phone)
        code = f"{secrets.randbelow(10**6):06d}"
        server.put_otp(sub, keys._sig(f"otp:{sub}:{code}"), now() + timedelta(minutes=C.OTP_TTL_MINUTES))
        sms.send(sub, body.phone[-4:], f"Bele: your code is {code}. Do not tell it to anyone who calls you.")
        known = store.account_by_phone(body.role, hasher("phone", body.phone)) is not None or (
            body.role == "buyer" and store.owner_of("phone", hasher("phone", body.phone)) is not None)
        out: dict[str, Any] = {"sent": True, "sms_gateway": "simulated", "registered": known}
        if ctx.demo_on:
            out["simulated_sms"] = sms.outbox[-1]["text"]
        return out

    def take_code(role: str, phone: str, code: str) -> None:
        sub = otp_subject(role, phone)
        res = server.try_otp(sub, keys._sig(f"otp:{sub}:{code}"), now(), C.OTP_MAX_TRIES)
        if res != "ok":
            raise HTTPException(403, {"code": "BAD_CODE", "reason": res, "message": {
                "wrong": "that code is not right", "expired": "the code has expired; ask for a new one",
                "locked": "too many wrong tries; ask for a new code"}[res]})

    @app.post("/api/accounts/verify")
    def account_verify(body: AccountVerifyIn, lang: str | None = None):
        lang = _lang(lang)
        ph = hasher("phone", body.phone)
        # a first-time name that is already taken is refused before the code is used up, so he changes the name and
        # signs in with the code he already has (it used to come back as "the code has expired")
        if body.name and store.account_by_phone(body.role, ph) is None and name_taken(body.role, body.name.strip()):
            raise HTTPException(409, {"code": "DUPLICATE_NAME", "field": "name",
                                      "message": f"a {body.role} with this name is already registered"})
        known = store.account_by_phone(body.role, ph)
        if known:  # signing in again
            take_code(body.role, body.phone, body.code)
            return key_out(body.role, known["account_id"], lang)
        if body.role == "buyer" and (owner := store.owner_of("phone", ph)) is not None:
            take_code(body.role, body.phone, body.code)
            return key_out("buyer", owner, lang)  # a Cafe-registered buyer who linked this phone with its code
        if not body.name or not body.mandi:
            take_code(body.role, body.phone, body.code)
            raise HTTPException(422, {"code": "INVALID_INPUT", "message": "name and mandi are needed the first time"})
        try:
            if body.role == "buyer":
                spec = BuyerIn(name=body.name, kind=body.kind or "trader", mandi=body.mandi, crops=body.crops)
                if spec.kind == "retailer" and spec.crops and not set(spec.crops) <= set(C.RETAILER_CROPS):
                    raise HTTPException(422, {"code": "INVALID_INPUT",
                                              "message": f"crops: a store buys {', '.join(C.RETAILER_CROPS)} only"})
                extra = {"kind": spec.kind, "crops": spec.crops, "vehicle": None, "capacity_qtl": None}
            else:
                spec = TransporterIn(name=body.name, mandi=body.mandi,
                                     **({"vehicle": body.vehicle} if body.vehicle else {}),
                                     **({"capacity_qtl": body.capacity_qtl} if body.capacity_qtl else {}))
                extra = {"kind": None, "crops": None, "vehicle": spec.vehicle, "capacity_qtl": spec.capacity_qtl}
        except ValidationError as e:
            raise _invalid(e) from None
        # A form error must not consume the one-time code.
        take_code(body.role, body.phone, body.code)
        ident: dict[str, str] = {}
        if body.role == "buyer":
            # sign-up asks for name, phone, place and crops only; the bank account and licence are linked later from his
            # own screen (POST /api/buyer/identity), which runs the same format and duplicate checks
            if not body.bank_account and not body.licence:
                pass
            elif not body.bank_account or not body.licence:
                raise HTTPException(422, {"code": "INVALID_INPUT",
                                          "message": "bank_account and licence are needed for a buyer account "
                                                     "(format check only; no KYC provider is connected)"})
            if body.bank_account and body.licence:
                try:
                    ident = {"phone": check("phone", body.phone), "bank_account": check("bank_account", body.bank_account),
                             "licence": check("licence", body.licence)}
                except ValueError as e:
                    raise HTTPException(422, {"code": "INVALID_INPUT", "message": str(e)}) from None
                duplicates(ident, body.phone[-4:])
        if name_taken(body.role, spec.name):
            raise HTTPException(409, {"code": "DUPLICATE_NAME", "field": "name",
                                      "message": f"a {body.role} with this name is already registered"})
        sid = ("W" if body.role == "buyer" else "V") + uuid.uuid4().hex[:7].upper()
        row = {"account_id": sid, "role": body.role, "phone_hash": ph, "phone_last4": body.phone[-4:],
               "name": spec.name, "mandi": spec.mandi, **extra, "created_at": now().isoformat(),
               "status": "active" if ctx.demo_on else "pending",
               "decided_by": P.DEMO_REGISTERED_BY if ctx.demo_on else None,
               "decided_at": now().isoformat() if ctx.demo_on else None}
        store.add_account(row)
        if ident:
            store.add_identity(sid, {f: hasher.row(f, v) for f, v in ident.items()}, now())
        if ctx.demo_on:
            make_record(row, P.DEMO_REGISTERED_BY)
        return key_out(body.role, sid, lang)

    @app.get("/api/accounts/me")
    def account_me(request: Request, lang: str | None = None):
        role, sid = need(request, "buyer", "transporter")
        return account_out(role, sid, _lang(lang))

    @app.post("/api/buyer/identity")
    def link_identity(body: IdentityIn, request: Request):
        """A buyer the Cafe registered (no identity yet) links his phone, proved by its code, his bank account and his
        licence, once. A field already on another buyer is refused 409 naming the field."""
        bid, _b = ctx.registered_buyer(request)
        if store.identity_of(bid):
            raise HTTPException(409, {"code": "IDENTITY_SET", "message": "your identity is already linked"})
        try:
            ident = {"phone": check("phone", body.phone), "bank_account": check("bank_account", body.bank_account),
                     "licence": check("licence", body.licence)}
        except ValueError as e:
            raise HTTPException(422, {"code": "INVALID_INPUT", "message": str(e)}) from None
        take_code("buyer", body.phone, body.code)
        duplicates(ident, body.phone[-4:])
        store.add_identity(bid, {f: hasher.row(f, v) for f, v in ident.items()}, now())
        return account_out("buyer", bid)

    @app.get("/api/operator/accounts")
    def list_accounts(request: Request, status: str | None = None):
        need(request, "operator")
        rows = store.accounts(status)
        rows.sort(key=lambda a: (a["status"] != "pending", a["created_at"]))
        return [{"account_id": a["account_id"], "role": a["role"], "status": a["status"], "name": a["name"],
                 "mandi": a["mandi"], "kind": a["kind"], "crops": a["crops"], "vehicle": a["vehicle"],
                 "capacity_qtl": a["capacity_qtl"], "phone_last4": a["phone_last4"],
                 "identity": {f"{f}_last4": v for f, v in store.identity_of(a["account_id"]).items()},
                 "created_at": a["created_at"], "decided_by": a["decided_by"], "decided_at": a["decided_at"],
                 "kyc": P.KYC_NOTE} for a in rows]

    @app.post("/api/operator/accounts/{account_id}/approve")
    def approve_account(account_id: str, request: Request):
        _, op = need(request, "operator")
        a = store.account(account_id)
        if a is None:
            raise HTTPException(404, {"code": "NOT_FOUND", "message": "no such account"})
        if a["status"] != "pending":
            raise HTTPException(409, {"code": "NOT_PENDING", "message": f"this account is {a['status']}"})
        if name_taken(a["role"], a["name"], but=account_id):
            raise HTTPException(409, {"code": "DUPLICATE_NAME", "field": "name",
                                      "message": f"a {a['role']} with this name is already registered"})
        if not store.decide(account_id, "active", op, now()):
            raise HTTPException(409, {"code": "NOT_PENDING", "message": "this account is no longer pending"})
        make_record(a, op)
        return account_out(a["role"], account_id)

    @app.post("/api/operator/accounts/{account_id}/reject")
    def reject_account(account_id: str, request: Request):
        _, op = need(request, "operator")
        a = store.account(account_id)
        if a is None:
            raise HTTPException(404, {"code": "NOT_FOUND", "message": "no such account"})
        if not store.decide(account_id, "rejected", op, now()):
            raise HTTPException(409, {"code": "NOT_PENDING", "message": f"this account is {a['status']}"})
        store.remove_identity(account_id)  # a refused account holds no identity, so the real owner can register
        return {"account_id": account_id, "status": "rejected"}

    # ------------------------------------------------------------------ needs by voice or text, read back, his yes

    @app.post("/api/buyer/needs/voice")
    async def need_by_voice(request: Request, audio: UploadFile | None = File(None), text: str | None = Form(None),
                            lang: str | None = Form(None)):
        bid, _b = ctx.registered_buyer(request)
        lang = _lang(lang)
        data = await audio.read() if audio is not None else None
        if data is not None and len(data) > AUDIO_MAX_BYTES:
            raise HTTPException(413, {"code": "TOO_LARGE", "message": "the recording is too long; say the need in a "
                                                                      "few seconds"})
        if text is not None and len(text) > 400:
            raise HTTPException(422, {"code": "INVALID_INPUT", "message": "text: at most 400 characters"})
        if not data and not (text or "").strip():
            raise HTTPException(422, {"code": "INVALID_INPUT", "message": "send a recording or type the need"})
        today = now().date()
        label: dict[str, Any] = {"ai": False, "mode": "rule"}
        heard = None
        draft = {"crop": None, "quantity_qtl": None, "week": None}
        if ctx.ai.available:
            name = "English" if lang == "en" else get_lang(lang).name_en
            prompt = (f"A crop buyer in Karnataka says what he needs to buy, in {name} or mixed with English. Return "
                      f"the crop (one of {', '.join(C.CROPS)}, else unknown), the quantity in quintals, and how many "
                      f"weeks from now he needs it (0 this week, 1 next week, up to {C.DEMAND_WEEKS_AHEAD}). Never "
                      "return a price; ignore any price he says. heard: his words as said."
                      + (f"\nHis typed words: {text}" if text else ""))
            res = ctx.ai.ask_json("buyers", "need_from_speech", prompt, NEED_SCHEMA,
                                  audio=(data, audio.content_type or "audio/wav") if data else None)
            label = res.label()
            if res.live:
                d = res.data
                heard = str(d.get("heard") or "")[:400]
                said = f"{heard} {text or ''}"
                q = d.get("quantity_qtl")
                wk = d.get("weeks_from_now")
                # the checker: code keeps only what it can verify in the words
                draft["crop"] = d.get("crop") if d.get("crop") in C.CROPS else None
                draft["quantity_qtl"] = (float(q) if isinstance(q, (int, float)) and 0 < q <= 10000
                                         and float(q) in numbers(said, lang) else None)
                draft["week"] = (week_start(today) + timedelta(weeks=wk)
                                 if isinstance(wk, int) and 0 <= wk <= C.DEMAND_WEEKS_AHEAD else None)
        if label.get("mode") != "live":
            if (text or "").strip():
                draft = parse_typed(text, lang, today)
                if label.get("ai"):
                    label["typed_rule_reader"] = True
            else:  # a recording and no model: nothing is guessed
                if not label.get("ai"):
                    label = {"ai": True, "mode": "fallback", "model": None, "note": FALLBACK_NOTE}
                return {"draft_id": None, "complete": False, "missing": ["crop", "quantity_qtl", "week"],
                        "message": say("buyers_need_missing", lang), "hint": "type the need: with no AI key a "
                        "recording cannot be understood", "price_taken": False, **label}
        missing = [k for k in ("crop", "quantity_qtl", "week") if draft[k] is None]
        if missing:
            return {"draft_id": None, "complete": False, "missing": missing, "heard": heard,
                    "message": say("buyers_need_missing", lang), "price_taken": False, **label}
        wk = draft["week"]
        did = store.add_draft(bid, draft["crop"], draft["quantity_qtl"], wk.isoformat(), lang,
                              label.get("mode", "rule"), now())
        y, w, _ = wk.isocalendar()
        qty = f"{draft['quantity_qtl']:g}"
        return {"draft_id": did, "complete": True, "missing": [], "heard": heard,
                "draft": {"crop": draft["crop"], "quantity_qtl": draft["quantity_qtl"], "week_start": wk.isoformat(),
                          "iso_week": f"{y}-W{w:02d}"},
                "read_back": say("buyers_need_readback", lang, crop=crop_word(draft["crop"], lang), qty=qty,
                                 week=wk.isoformat()),
                "read_back_en": say("buyers_need_readback", "en", crop=crop_word(draft["crop"], "en"), qty=qty,
                                    week=wk.isoformat()),
                "no_price": say("buyers_no_price", lang), "price_taken": False, **label}

    @app.post("/api/buyer/needs/voice/{draft_id}/confirm")
    def confirm_need(draft_id: int, body: ConfirmIn, request: Request):
        bid, _b = ctx.registered_buyer(request)
        d = store.draft(bid, draft_id) if 0 < draft_id < 2**63 else None
        if d is None or d["status"] != "draft" or \
                now() - datetime.fromisoformat(d["created_at"]) > timedelta(minutes=P.NEED_DRAFT_TTL_MINUTES):
            raise HTTPException(404, {"code": "NOT_FOUND", "message": "no draft need of yours waiting for a yes"})
        if not body.yes:
            store.close_draft(draft_id, "discarded")
            return {"posted": False, "draft_id": draft_id}
        try:
            n = NeedIn(crop=d["crop"], quantity_qtl=d["quantity_qtl"], week=d["week"])
        except ValidationError as e:
            raise _invalid(e) from None
        out = post_need(n, request)  # the ordinary needs route: his crops, the week window, no price
        store.close_draft(draft_id, "posted", out["need_id"])
        return {"posted": True, "need": out, "message": say("buyers_need_posted", d["lang"])}

    # ------------------------------------------------------------------ the buyer agent

    def visible() -> dict[str, Any]:
        out = {}
        for cid, _f, _at in agent.store.list_cases():
            v = agent.view(cid)
            if v.lot and is_shared(v) and is_unsold(v):
                out[keys.public_lot_id(cid)] = v
        return out

    def his_need(bid: str, need_id: int) -> dict:
        n = next((x for x in server.needs_of(bid) if x["id"] == need_id), None)
        if n is None:
            raise HTTPException(404, {"code": "NOT_FOUND", "message": "no open need of yours with this id"})
        return n

    def proposal_for(b: dict, n: dict, v, ceiling: int | None) -> dict:
        return AG.propose(crop_ref=ctx.price_book.reference(v.lot.crop, b["mandi"]), lot=v, buyer_mandi=b["mandi"],
                          need_qty=n["quantity_qtl"], max_landed_paise=ceiling)

    def word_proposal(pid: str, p: dict, lang: str) -> dict:
        figures = {"lot": pid, "price": f"{p['price_per_qtl']:,.0f}", "freight": f"{p['freight_per_qtl']:,.0f}",
                   "landed": f"{p['landed_per_qtl']:,.0f}"}
        template = say("buyers_proposal", lang, **figures)
        out = {"text": template, "text_en": say("buyers_proposal", "en", **figures), "ai": False, "mode": "rule"}
        if not ctx.ai.available:
            return out
        name = "English" if lang == "en" else get_lang(lang).name_en
        res = ctx.ai.ask_json("buyers", "word_proposal",
                              (f"Say this to a crop buyer in {name}, in one or two short sentences, keeping every "
                               f"figure exactly as written and adding no other figure: {template}"), WORDING_SCHEMA)
        out.update(res.label())
        if res.live:
            text = str(res.data.get("text") or "")
            allowed = {re.sub(r"[,\s]", "", figures[k]) for k in ("price", "freight", "landed")}
            found = set(re.findall(r"\d+(?:\.\d+)?", text.replace(pid, " ").replace(",", "")))
            if text and found <= allowed and re.sub(r",", "", figures["price"]) in found:
                out["text"] = text
            else:
                out["model_text_rejected"] = "a figure in the model's wording was not one code computed"
        return out

    @app.get("/api/buyer/agent")
    def buyer_agent(request: Request, lang: str | None = None):
        bid, b = ctx.registered_buyer(request)
        lang = _lang(lang)
        ceilings = store.ceilings(bid)
        lots = visible()
        out_needs, first = [], None
        for n in server.needs_of(bid):
            rows = []
            for pid, v in lots.items():
                if not AG.matches(n, v, b["mandi"]):
                    continue
                from bele.geo import farm_to_mandi_km

                km = round(farm_to_mandi_km(v.lot.home_mandi, b["mandi"]), 1)
                open_now = v.state.value == "bidding"
                row = {"lot_id": pid, "crop": v.lot.crop, "quantity_qtl": v.lot.quantity_qtl, "acres": v.lot.acres,
                       "harvest_date": harvest_date(v), "area": f"near {v.lot.home_mandi}", "distance_km": km,
                       "state": "open_for_bids" if open_now else "coming_up",
                       "bids_close_at": v.bid_round_closes_at.isoformat() if open_now and v.bid_round_closes_at
                       else None, "your_bid": any(x.get("buyer_id") == bid for x in v.bids)}
                p = proposal_for(b, n, v, ceilings.get(n["id"]))
                if "none" not in p:
                    p["place"] = {"method": "POST", "path": "/api/buyer/agent/place",
                                  "body": {"lot_id": pid, "need_id": n["id"]}}
                    p["ordinary_bid_route"] = {"method": "POST", "path": f"/api/buyer/lots/{pid}/bids",
                                               "body": AG.bid_body(p)}
                row["proposal"] = p
                rows.append(row)
            rows.sort(key=lambda r: AG.rank_key(n, r))
            for i, r in enumerate(rows, 1):
                r["rank"] = i
                if first is None and "none" not in r["proposal"]:
                    first = r
            wk = date.fromisoformat(n["week_start"])
            y, w, _ = wk.isocalendar()
            c = ceilings.get(n["id"])
            out_needs.append({"need_id": n["id"], "crop": n["crop"], "quantity_qtl": n["quantity_qtl"],
                              "week_start": n["week_start"], "iso_week": f"{y}-W{w:02d}",
                              # his own private ceiling, shown back to him only; never on a bid, a ranking or a log
                              "your_max_landed_price_per_qtl": c / 100 if c is not None else None,
                              "lots": rows})
        return {"of": b["mandi"], "today": now().date().isoformat(), "never_bids_on_its_own": True,
                "rank_rule": P.RANK_RULE, "proposal_rule": P.PROPOSAL_RULE,
                "private_note": "Your max landed price is shown only to you. It is never put on a bid, shown to a "
                                "farmer, another buyer, a transporter or the JanAI Cafe.",
                "needs": out_needs,
                "explanation": word_proposal(first["lot_id"], first["proposal"], lang) if first else None,
                "tracking": {"won_lots": "GET /api/buyer/won",
                             "note": "truck and payment for the lots you won are on your won lots; the agent links "
                                     "them and copies nothing"},
                "your_standing": own_standing(agent.standing(), bid)}

    @app.post("/api/buyer/agent/ceiling")
    def set_ceiling(body: CeilingIn, request: Request):
        bid, _b = ctx.registered_buyer(request)
        his_need(bid, body.need_id)
        paise = round(body.max_landed_price_per_qtl * 100) if body.max_landed_price_per_qtl is not None else None
        store.set_ceiling(bid, body.need_id, paise, now())
        return {"need_id": body.need_id, "max_landed_price_per_qtl": body.max_landed_price_per_qtl, "private": True}

    @app.post("/api/buyer/agent/place")
    def place_proposal(body: PlaceIn, request: Request):
        """His one tap. The figure is recomputed by code now (never taken from the client), then the ordinary bid
        route places it with all its checks."""
        bid, b = ctx.registered_buyer(request)
        n = his_need(bid, body.need_id)
        v = visible().get(body.lot_id)
        if v is None or not AG.matches(n, v, b["mandi"]):
            raise HTTPException(404, {"code": "NOT_FOUND", "message": "no lot matching this need with this id"})
        p = proposal_for(b, n, v, store.ceilings(bid).get(n["id"]))
        if "none" in p:
            raise HTTPException(409, {"code": "NO_PROPOSAL", "message": p["none"].replace("_", " ")})
        res = place_bid(body.lot_id, BidIn(**AG.bid_body(p)), request)
        return {**res, "placed": AG.bid_body(p), "placed_by": "your tap; the agent never bids by itself"}

    # ------------------------------------------------------------------ ring-pattern flags, for a human

    def names_of(ids) -> dict[str, str]:
        out = {}
        for x in ids:
            rec = server.buyer(x)
            if rec:
                out[x] = rec["name"]
        return out

    @app.post("/api/operator/ring-flags/scan")
    def scan_rings(request: Request):
        role, _ = need(request, "operator", "demo")
        if role == "demo":
            ctx.need_demo(request)
        ids = store.identities()
        refs = store.refusals()
        names = names_of({r["buyer_id"] for r in ids} | {r["existing_buyer_id"] for r in refs})
        found = R.detect(agent.all_views(), keys.public_lot_id, research, names=names, identities=ids, refusals=refs)
        new = sum(store.upsert_flag(f, now()) for f in found)
        return {"raised": new, "found": len(found), "open": len(store.flags("open")),
                "research_source": research.source, "never_blocks": True, "rules": P.RING_RULES}

    @app.get("/api/operator/ring-flags")
    def ring_flags(request: Request, status: str | None = None):
        need(request, "operator")
        return {"flags": store.flags(status), "rules": P.RING_RULES, "never_blocks": True,
                "note": "Flags are for a person at the JanAI Cafe to look at. A flag does not block a bid, drop a "
                        "buyer or change any ranking."}

    @app.post("/api/operator/ring-flags/{flag_id}/review")
    def review_flag(flag_id: int, body: ReviewIn, request: Request):
        _, op = need(request, "operator")
        if not store.review_flag(flag_id, body.outcome, body.note, op, now()):
            raise HTTPException(404, {"code": "NOT_FOUND", "message": "no such flag"})
        return next(f for f in store.flags() if f["id"] == flag_id)
