"""Call Bele: the third channel next to tap and voice, for a farmer with no smartphone. THE TELEPHONE LINE IS
SIMULATED in this prototype (a handset drawn in the browser); there is no carrier, number or provider behind it.

The call is a thin script over the same engine and the same consent gates as the app. It reads `pending()` to know
which question is open, says the case's own agent line (the same consent read-back, the same offers read as what
reaches his hand, the same confirm read-back, the same slip), and turns a key press or a heard answer into one
`apply_reply(case_id, reply, channel="call")`. There is no second path that approves anything.

Identity: the caller id alone proves nothing. A farmer sets a 4 digit call PIN once with his person key (after the
one-time code to his own number); changing it, or unlocking it after 3 wrong tries, needs a fresh one-time code.
A call opens his sale only with caller id + PIN. Without a PIN the call says so and ends: never number-only.

The call carries only the core sale. Passbook, storage loan, supply calendar, village load, and a dispute over the
lender's figure stay in the app and at the JanAI Cafe; the call says so in one line where they would come up.

Every call's state (which question was asked, for which amount, how many tries) is a row in the `calls` table, so a
restart mid-call loses nothing. See docs/CALL_CHANNEL.md.
"""

from __future__ import annotations

import logging
import secrets
from datetime import timedelta
from typing import Any

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from bele import constants as C
from bele.agent import messages as MSG
from bele.agent.case import TERMINAL, CaseView, DuesIn, Lot, State
from bele.agent.orchestrator import ApprovalNeeded
from bele.lang import DEFAULT as DEFAULT_LANG, en_messages, get as get_lang
from bele.repos.calls import CallStore

log = logging.getLogger("bele.call")

# What the stage demo's "sample caller" is heard to say (BELE_DEMO=1 only; the audio is skipped and the screen says
# so). The same lot as the phone screen's sample: 20 quintal maize, ready next week, owes Manjunath 15,000 at 2
# rupees per hundred per month for 4 months, quoted 1,480. Every field grounded, as a clear voice note would be.
SAMPLE_HEARD = {"crop": "maize", "quantity": 20, "quantity_unit": "quintal", "ready_when": "next week",
                "has_dues": True, "trader_name": "Manjunath", "dues_rupees": 15000, "dues_months": 4,
                "interest_rate_pct_per_year": 24, "trader_quote_per_qtl": 1480}
SAMPLE_UTTERANCE = "sample caller on the stage demo: audio skipped, the sample lot used as heard"

YES_NO = ("consent", "tell_trader", "confirm", "payout")


class CallStartIn(BaseModel):
    model_config = ConfigDict(populate_by_name=True)
    caller_id: str = Field(alias="from", pattern=r"^[6-9]\d{9}$")  # simulated caller id: a real line gets it from the carrier


class KeysIn(BaseModel):
    digits: str = Field(pattern=r"^[0-9*#]{1,8}$")
    turn: int  # the prompt this answers; an answer to an earlier prompt is refused


class PinIn(BaseModel):
    pin: str = Field(pattern=r"^\d{4}$")
    code: str | None = Field(default=None, pattern=r"^\d{6}$")  # a fresh one-time code: needed to change or unlock


def _err(status: int, code: str, message: str, **extra: Any) -> HTTPException:
    return HTTPException(status, {"code": code, "message": message, **extra})


def mount_call(app: FastAPI, x: Any) -> None:
    agent, server, keys, clock, lock = x.agent, x.server, x.keys, x.clock, x.lock
    calls = CallStore(agent.store.engine)

    # ------------------------------------------------------------------ sentences

    def line(lang: str, key: str, **kw) -> tuple[str, str]:
        local = {k: MSG.names(v, lang) if isinstance(v, str) else v for k, v in kw.items()}
        return get_lang(lang).messages[key].format(**local), en_messages()[key].format(**kw)

    def join(parts) -> tuple[str, str]:
        parts = [p for p in parts if p and p[0]]
        return " ".join(p[0].strip() for p in parts), " ".join(p[1].strip() for p in parts)

    def agent_line(v: CaseView, since: int | None = None) -> tuple[str, str]:
        """The agent's newest line on the case file, in the case's language and its English mirror. With `since` (an
        event seq), every agent line after it, in order: what he would have read on the app after his answer."""
        said = [(e.data.get("text", e.data.get("kn", "")), e.data.get("en", "")) for e in v.events
                if e.type == "said" and e.actor == "agent" and (since is None or e.seq > since)]
        if since is not None and said:
            return join(said)
        return said[-1] if said else ("", "")

    def offers_line(v: CaseView) -> tuple[str, str]:
        """The offers exactly as the app said them (best offer in full, ending on what reaches his hand; one line for
        each other), minus the two things the call does not carry: the storage option and the village load. When
        storing was the advice he is told that choice exists at the Cafe."""
        lang, ev = v.lang, v.events
        at = max((i for i, e in enumerate(ev) if e.type == "options_presented"), default=None)
        again = at is None or any(e.type in ("sale_cancelled", "back_to_farmer") for e in ev[at + 1:])
        who = v.dues.trader_name if v.dues else None
        if again:  # offers said again after a cancel or a buyer backing out: the agent says them without advice
            s, en = MSG.at(lang).options(v.ranking, None, None, v.lot.reserve_price_per_qtl, who)
            s = MSG.names(s, lang)
        else:
            s, en = next(((e.data.get("text", e.data.get("kn", "")), e.data.get("en", "")) for e in ev[at + 1:]
                          if e.type == "said" and e.actor == "agent"), agent_line(v))
        rec = v.recommendation or {}
        tail = []
        if not again and rec.get("village_load"):
            vl = rec["village_load"]
            a, b = MSG.at(lang).village_load(vl["lots"] - 1, vl["shared_truck_gain_paise"] / 100, vl["buyer_name"])
            s, en = s.replace(" " + MSG.names(a, lang), ""), en.replace(" " + b, "")
        if not again and rec.get("action") == "store" and rec.get("low") is not None:
            a, b = MSG._pair(lang, "options_store", days=rec["horizon_days"], low=MSG.rs(rec["low"]))
            if a not in s:
                log.warning("call: storage line not found in the offers of %s", v.case_id)
            s, en = s.replace(a, ""), en.replace(b, "")
            tail.append(line(lang, "call_store_at_cafe"))
        return join([(s, en), *tail])

    # ------------------------------------------------------------------ the call key

    def issue(call_id: str, exp) -> str:
        return keys.issue("call", f"{call_id}~{int(exp.timestamp())}")

    def need_call(request: Request, call_id: str) -> dict:
        h = request.headers.get("authorization", "")
        tok = h[7:].strip() if h.lower().startswith("bearer ") else request.headers.get("x-bele-key")
        who = keys.read(tok)
        if who is None:
            raise _err(401, "UNAUTHENTICATED", "a call key is needed for this")
        role, subject = who
        if role != "call":
            raise _err(403, "FORBIDDEN", f"a {role} key cannot drive a call")
        cid, _, exp = subject.partition("~")
        if cid != call_id:
            raise _err(403, "FORBIDDEN", "this call key is for another call")
        row = calls.get(call_id)
        if row is None:
            raise _err(404, "NOT_FOUND", "no such call")
        now = clock.now()
        if not exp.isdigit() or now.timestamp() > int(exp) or now > row["expires_at"]:
            raise _err(401, "CALL_KEY_EXPIRED", "this call has timed out; call again (the sale waits where it was)")
        return row

    def live(request: Request, call_id: str, turn: int | None) -> dict:
        row = need_call(request, call_id)
        if row["ended"]:
            raise _err(409, "CALL_ENDED", "this call has ended")
        if turn is not None and turn != row["turn"]:
            raise _err(409, "STALE_TURN", "that answer was for an earlier question")
        return row

    def out(row: dict) -> dict:
        p, cid, turn = row["prompt"], row["call_id"], row["turn"]
        res = {"call_id": cid, "state": "ended" if row["ended"] else row["step"], "turn": turn,
               "prompt": {"text": p["text"], "en": p["en"], "lang": p["lang"],
                          "audio": f"/api/call/{cid}/say?part=prompt&turn={turn}"},
               "expects": "none" if row["ended"] else p["expects"],
               "hold": ({**p["hold"], "audio": f"/api/call/{cid}/say?part=hold&turn={turn}"} if p.get("hold") else None),
               "ended": bool(row["ended"]), "end_reason": row["end_reason"], "line": "simulated"}
        if x.demo_on and row["case_id"]:
            res["case_id"] = row["case_id"]  # stage demo only: the jury can open the case file of the call
        return res

    # ------------------------------------------------------------------ saying the next thing

    def say(row: dict, lang: str, parts, expects: str, step: str, *, asked: dict | None = None,
            case_id: str | None = None, tries: int = 0, end: str | None = None, **extra) -> dict:
        text, en = join(parts)
        listening = expects in ("speech", "keys_or_speech")
        prompt = {"text": text, "en": en, "lang": lang, "expects": "none" if end else expects,
                  "hold": dict(zip(("text", "en"), line(lang, "call_hold"))) if listening and not end else None}
        upd = {"prompt": prompt, "step": "end" if end else step, "asked": asked, "turn": row["turn"] + 1,
               "tries": tries, "ended": bool(end), "end_reason": end, "lang": lang, **extra}
        if case_id is not None:
            upd["case_id"] = case_id
        calls.update(row["call_id"], **upd)
        return calls.get(row["call_id"])

    def asked_of(v: CaseView, p: dict | None) -> dict:
        return {"case_id": v.case_id, "kind": (p or {}).get("kind"), "action": (p or {}).get("action"),
                "amount_paise": (p or {}).get("amount_paise"), "state": v.state.value}

    def question(row: dict, v: CaseView, lead=(), tries: int = 0, since: int | None = None) -> dict:
        """Say what the case is waiting on, in the case's language, and what to press; or end the call politely when
        nothing on the call can move it now."""
        lang, p = v.lang, x.pending(v)
        kind = (p or {}).get("kind")
        asked = asked_of(v, p)
        ask = dict(asked=asked, case_id=v.case_id, tries=tries)
        said = agent_line(v, since)
        if kind in ("consent", "tell_trader", "payout") or (kind == "confirm" and p["action"] == "sell"):
            return say(row, lang, [*lead, said, line(lang, "call_keys_yes_no")], "keys_or_speech",
                       "confirm" if kind == "confirm" else kind, **ask)
        if kind == "choose" and p["options"]:
            n = len(p["options"])
            menu = line(lang, "call_keys_choose_1") if n == 1 else line(lang, "call_keys_choose_n", n=n)
            return say(row, lang, [*lead, offers_line(v), menu], "keys_or_speech", "choose", **ask)
        end = dict(case_id=v.case_id, asked=asked)
        if kind == "dues_dispute":
            return say(row, lang, [*lead, line(lang, "call_dispute_cafe", t=p["trader_name"])], "none", "end",
                       end="lender's figure disputed: settled at the Cafe", **end)
        if kind == "loan_payout" or (kind == "confirm" and p["action"] == "store") or v.state is State.STORED:
            return say(row, lang, [*lead, line(lang, "call_not_on_call")], "none", "end",
                       end="storage is not on the call", **end)
        if kind == "weigh":  # weigh first: "I am here" and the slip weight are typed in the app or at the Cafe
            return say(row, lang, [*lead, said, line(lang, "call_weigh_app")], "none", "end",
                       end="harvest day: weighed in the app", **end)
        if v.state is State.PAID:
            return say(row, lang, [*lead, said, line(lang, "call_goodbye")], "none", "end", end="paid", **end)
        if v.state is State.STOPPED:
            return say(row, lang, [*lead, said], "none", "end", end="handed to the Cafe", **end)
        if v.state in (State.DRAFT, State.ASK_TRADER, State.BIDDING) or kind == "choose":
            return say(row, lang, [*lead, said, line(lang, "call_wait_bids")], "none", "end",
                       end="waiting for bids", **end)
        return say(row, lang, [*lead, said, line(lang, "call_wait_money")], "none", "end",
                   end="waiting for the next step", **end)

    def listing_prompt(row: dict, lang: str, lead=(), tries: int = 0, **extra) -> dict:
        return say(row, lang, [*lead, line(lang, "call_say_lot")], "speech", "listing", tries=tries, **extra)

    def retry(row: dict, v: CaseView | None, lead=()) -> dict:
        """Unclear speech or a wrong key: the same question again, up to CALL_MAX_TRIES bad answers, then the call
        ends and nothing is committed."""
        lang = v.lang if v else row["lang"]
        tries = row["tries"] + 1
        if tries >= C.CALL_MAX_TRIES:
            return say(row, lang, [line(lang, "call_too_many")], "none", "end", end="unclear answers", tries=tries)
        sorry = [*lead, line(lang, "call_repeat")]
        if row["step"] == "pin":
            return say(row, lang, [*sorry, line(lang, "call_pin", n=C.CALL_PIN_DIGITS)], "pin", "pin", tries=tries)
        if row["step"] == "listing" or v is None:
            return listing_prompt(row, lang, sorry, tries=tries)
        return question(row, v, sorry, tries=tries)

    def open_case(fid: str) -> CaseView | None:
        mine = sorted(((at, cid) for cid, f, at in agent.store.list_cases() if f == fid), reverse=True)
        for _at, cid in mine:
            v = agent.view(cid)
            if v.state not in TERMINAL and v.state is not State.STORED:
                return v
        return None

    def opened(row: dict, fid: str) -> dict:
        """PIN right: resume his open lot at whatever question is pending, else ask what he wants to sell."""
        v = open_case(fid)
        if v is not None:
            v = x.run(v.case_id)
            return question(row, v)
        f = server.farmer(fid) or {}
        return listing_prompt(row, f.get("lang") or row["lang"])

    # ------------------------------------------------------------------ answers

    def answer(row: dict, intent: str, option: int | None, heard: str | None) -> dict:
        v = x.get(row["case_id"])
        p = x.pending(v)
        if asked_of(v, p) != row["asked"]:
            # the lot moved on since the question was asked (answered in the app, the clock ran): nothing is applied,
            # the question that is open now is asked instead
            return question(row, v)
        since = v.events[-1].seq if v.events else None
        try:
            after = x.apply_reply(v.case_id, x.ReplyIn(intent=intent, option=option), "call", heard)
        except (ValueError, ApprovalNeeded):
            return retry(row, v)
        kind = (p or {}).get("kind")
        if intent == "no" and (x.pending(after) or {}).get("kind") == kind:
            # his no leaves the same question open: nothing more on this call
            lang = after.lang
            if kind == "consent":
                return say(row, lang, [line(lang, "call_not_on_call")], "none", "end", end="no to the read-back",
                           asked=asked_of(after, x.pending(after)))
            if kind == "payout":
                return say(row, lang, [agent_line(after), line(lang, "call_goodbye")], "none", "end",
                           end="payout held", asked=asked_of(after, x.pending(after)))
            return say(row, lang, [line(lang, "call_wait_money")], "none", "end", end="no offer taken",
                       asked=asked_of(after, x.pending(after)))
        return question(row, after, since=since)

    def keys_to_intent(row: dict, v: CaseView, digits: str) -> tuple[str, int | None] | None:
        step = row["step"]
        if step in YES_NO:
            return {"1": ("yes", None), "2": ("no", None)}.get(digits)
        if step == "choose":
            n = len((x.pending(v) or {}).get("options") or [])
            return ("choose_option", int(digits)) if digits.isdigit() and 1 <= int(digits) <= n else None
        return None

    def pin_hash(fid: str, pin: str) -> str:
        return keys._sig(f"callpin:{fid}:{pin}")

    # ------------------------------------------------------------------ routes

    @app.post("/api/farmers/call-pin")
    def set_call_pin(body: PinIn, request: Request):
        """He sets his call PIN with his person key (proved by the one-time code to his own number), in the app or at
        the JanAI Cafe. Stored only as a keyed hash. Changing it, or unlocking it after wrong tries, needs a fresh
        one-time code too."""
        fid, f = x.person(request)
        pin = body.pin
        if len(set(pin)) == 1 or pin in "0123456789" or pin in "9876543210" or pin == f["phone_last4"]:
            raise _err(422, "WEAK_PIN", "choose a PIN that is not one digit repeated, a run like 1234, or the end of "
                                        "your number")
        cur = calls.pin(fid)
        if cur is not None:
            if not body.code:
                raise _err(403, "CODE_NEEDED", ("your call PIN is locked; " if cur["locked"] else "a call PIN is already "
                                                "set; ") + "send a one-time code to your number and give it with the new PIN")
            res = server.try_otp(fid, keys._sig(f"otp:{fid}:{body.code}"), clock.now(), C.OTP_MAX_TRIES)
            if res != "ok":
                raise _err(403, "BAD_CODE", {"wrong": "that code is not right", "expired": "the code has expired; ask "
                                             "for a new one", "locked": "too many wrong tries; ask for a new code"}[res], reason=res)
        calls.set_pin(fid, pin_hash(fid, pin), clock.now())
        return {"call_pin": "set", "phone_last4": f["phone_last4"], "locked": False}

    @app.post("/api/call/start")
    def call_start(body: CallStartIn):
        """The phone rings at Bele. The simulated caller id is the only thing a call starts with."""
        fid = x.farmer_id_of(body.caller_id)
        f = server.farmer(fid)
        now = clock.now()
        exp = now + timedelta(minutes=C.CALL_KEY_TTL_MINUTES)
        call_id = "K" + secrets.token_hex(6).upper()
        lang = (f or {}).get("lang") or DEFAULT_LANG
        calls.create(call_id, fid, lang, "pin", {"text": "", "en": "", "lang": lang, "expects": "pin", "hold": None},
                     now, exp)
        row = calls.get(call_id)
        with lock:
            pin = calls.pin(fid) if f else None
            if f is None:
                row = say(row, lang, [line(lang, "call_not_registered")], "none", "end", end="number not registered")
            elif pin is None:
                row = say(row, lang, [line(lang, "call_no_pin")], "none", "end", end="no call PIN set")
            elif pin["locked"]:
                row = say(row, lang, [line(lang, "call_pin_locked", n=C.CALL_PIN_MAX_TRIES)], "none", "end",
                          end="call PIN locked")
            else:
                row = say(row, lang, [line(lang, "call_hello"), line(lang, "call_pin", n=C.CALL_PIN_DIGITS)], "pin", "pin")
        return {**out(row), "call_key": issue(call_id, exp), "expires_at": exp.isoformat()}

    @app.get("/api/call/{call_id}")
    def call_state(call_id: str, request: Request):
        return out(need_call(request, call_id))

    @app.post("/api/call/{call_id}/keys")
    def call_keys(call_id: str, body: KeysIn, request: Request):
        with lock:
            row = live(request, call_id, body.turn)
            if row["step"] == "pin":
                if not (body.digits.isdigit() and len(body.digits) == C.CALL_PIN_DIGITS):
                    return out(retry(row, None))
                res = calls.try_pin(row["from_id"], pin_hash(row["from_id"], body.digits), C.CALL_PIN_MAX_TRIES)
                lang = row["lang"]
                if res == "ok":
                    calls.update(call_id, farmer_id=row["from_id"])
                    return out(opened(calls.get(call_id), row["from_id"]))
                if res == "wrong":
                    return out(say(row, lang, [line(lang, "call_pin_wrong")], "pin", "pin", tries=row["tries"]))
                if res == "locked":
                    return out(say(row, lang, [line(lang, "call_pin_locked", n=C.CALL_PIN_MAX_TRIES)], "none", "end",
                                   end="call PIN locked"))
                return out(say(row, lang, [line(lang, "call_no_pin")], "none", "end", end="no call PIN set"))
            if row["step"] == "listing":
                return out(retry(row, None))
            v = x.get(row["case_id"])
            it = keys_to_intent(row, v, body.digits)
            if it is None:
                return out(retry(row, v))
            return out(answer(row, it[0], it[1], None))

    @app.post("/api/call/{call_id}/speech")
    async def call_speech(call_id: str, request: Request, turn: int = Form(...), audio: UploadFile | None = File(None),
                          sample: bool = Form(False)):
        """What he says after the tone. `sample` is the stage demo's sample caller (BELE_DEMO=1 only): the audio is
        skipped and the sample lot is taken as heard."""
        row = live(request, call_id, turn)
        if row["step"] not in ("listing", *YES_NO, "choose"):
            raise _err(409, "NOT_LISTENING", "Bele is not listening for speech now; use the keypad")
        if sample:
            if not x.demo_on:
                raise _err(404, "NOT_FOUND", "the sample caller exists only on the stage demo (BELE_DEMO=1)")
            if row["step"] != "listing":
                raise _err(409, "NOT_LISTENING", "the sample caller only says the sample lot; answer with the keypad")
        voice = app.state.voice
        data = b""
        if not sample:
            if audio is None:
                raise _err(422, "INVALID_INPUT", "audio: what he said is needed")
            if voice is None:
                raise _err(503, "VOICE_OFF", "speech is off on this server; use the keypad")
            data = await audio.read()
            if len(data) > 8_000_000:
                raise ValueError("voice note too long")
        mime = (audio.content_type if audio else None) or "audio/webm"
        if row["step"] == "listing":
            lang = row["lang"]
            raw, unconfirmed, transcript = SAMPLE_HEARD, [], SAMPLE_UTTERANCE
            if not sample:
                try:
                    h = voice.hear_listing(data, mime, lang)  # outside the lock: the speech service takes seconds
                    raw, unconfirmed, transcript = h.raw, list(h.unconfirmed), h.transcript[:500]
                except RuntimeError as e:
                    log.warning("call: hearing failed: %s", str(e)[:120])
                    raw, unconfirmed, transcript = {}, ["heard"], ""
            with lock:
                row = live(request, call_id, turn)
                return out(listed(row, raw, unconfirmed, transcript))
        v = x.get(row["case_id"])
        try:
            heard = voice.hear_intent(data, agent_line(v)[1] or "Shall I go ahead?", mime, v.lang)
        except RuntimeError as e:
            log.warning("call: hearing failed: %s", str(e)[:120])
            heard = {"intent": "unclear", "transcript": ""}
        with lock:
            row = live(request, call_id, turn)
            v = x.get(row["case_id"])
            intent = heard.get("intent")
            if intent == "store":
                return out(retry(row, v, [line(v.lang, "call_store_at_cafe")]))
            if intent not in ("yes", "no", "choose_option"):
                return out(retry(row, v))  # unclear, a question, or cancel (not on the call)
            if (intent == "choose_option") != (row["step"] == "choose"):
                return out(retry(row, v))
            return out(answer(row, intent, heard.get("option_number"), (heard.get("transcript") or "")[:200]))

    def listed(row: dict, raw: dict, unconfirmed: list[str], transcript: str) -> dict:
        """List the lot heard on the call, or ask once more. Anything the grounding check could not confirm is not
        listed from a call: there is no form to correct it on."""
        from bele.voice.gemini import qty_quintal

        fid, lang = row["farmer_id"], row["lang"]
        f = server.farmer(fid)
        last = max(((at, cid) for cid, ff, at in agent.store.list_cases() if ff == fid), default=None)
        place = agent.view(last[1]).lot if last else None
        problems = list(unconfirmed)
        lot = dues = None
        try:
            lot_in = x.LotIn(crop=raw.get("crop") or "", quantity_qtl=qty_quintal(raw) or 0,
                             ready_date=raw.get("ready_when"), grade=None,
                             home_mandi=place.home_mandi if place else C.CALL_DEFAULT_MANDI,
                             village_cluster=place.village_cluster if place else C.CALL_DEFAULT_CLUSTER,
                             reserve_price_per_qtl=raw.get("reserve_price_per_qtl"),
                             moisture_pct=raw.get("moisture_pct"), trader_quote_per_qtl=raw.get("trader_quote_per_qtl"))
            lot = Lot(**lot_in.model_dump())
            if raw.get("has_dues") or raw.get("dues_rupees"):
                months, rate = raw.get("dues_months"), raw.get("interest_rate_pct_per_year")
                if not raw.get("dues_rupees"):
                    problems.append("dues_rupees")
                if not months:
                    problems.append("dues_months")  # months are never assumed
                if not rate:
                    problems.append("interest_rate")
                if not problems:
                    # the lender as in the voice route: T01 is the one lender the simulated network has
                    d = x.DuesInApi(trader_id="T01", trader_name=raw.get("trader_name") or "trader",
                                    principal_rupees=raw["dues_rupees"], rate_pa=rate / 100,
                                    days_outstanding=int(round(months * 30)))
                    dues = DuesIn(**d.model_dump())
        except (ValidationError, ValueError, TypeError) as e:
            problems.append(f"invalid: {str(e)[:80]}")
        if problems or lot is None:
            tries = row["listing_tries"] + 1
            if tries >= C.CALL_LISTING_TRIES:
                return say(row, lang, [line(lang, "call_go_cafe")], "none", "end", end="not sure what was said: nothing listed",
                           listing_tries=tries)
            return say(row, lang, [line(lang, "call_say_again")], "speech", "listing", listing_tries=tries)
        cid = x.list_lot(fid, f, lot, dues, transcript, lang)
        return question(row, x.run(cid))

    @app.post("/api/call/{call_id}/hangup")
    def call_hangup(call_id: str, request: Request):
        with lock:
            row = need_call(request, call_id)
            if not row["ended"]:
                calls.update(call_id, ended=True, end_reason="caller hung up", step="end")
            return out(calls.get(call_id))

    @app.get("/api/call/{call_id}/say")
    def call_say(call_id: str, request: Request, part: str = "prompt"):
        """The current prompt (or hold line) of this call as speech. Only the text the server chose for this call is
        ever spoken here: a call key cannot spend the speech service on anything else."""
        row = need_call(request, call_id)
        p = row["prompt"]
        if part not in ("prompt", "hold"):
            raise _err(422, "INVALID_INPUT", "part: prompt or hold")
        text = p["text"] if part == "prompt" else (p.get("hold") or {}).get("text")
        if not text:
            raise _err(404, "NOT_FOUND", "nothing to say")
        speaker, voice = app.state.speaker, app.state.voice
        if speaker is None and voice is None:
            raise _err(503, "VOICE_OFF", "speech is off on this server; the caption is on screen")
        for name, speak in (("azure", speaker.speak if speaker else None), ("gemini", voice.speak if voice else None)):
            if speak is None:
                continue
            try:
                return Response(speak(text, p["lang"]), media_type="audio/wav",
                                headers={"x-bele-voice": name, "x-bele-lang": p["lang"]})
            except RuntimeError as e:
                log.warning("call tts failed (%s): %s", name, str(e)[:120])
        raise _err(503, "VOICE_BUSY", "the speech service is busy; the caption is on screen")
