"""Call Bele from the app: a live voice call with the Bele voice agent (Lyzr Voice, realtime, kn/te/hi/en), for a
farmer who would rather talk than tap. Real audio, a real model; no telephone line (the phone line stays simulated,
api/call.py, with its caller id + keypad PIN).

    POST /api/voicecall/session        his verified number: start a call, returns the room URL and a short-lived token
    POST /api/voicecall/end            his verified number: end his own call
    POST /api/voicecall/listing        his verified number: his own lines from the call -> the listing drafts

Who is calling is known because he is signed in: the session is started by this server with his person key, and the
voice service is told only an opaque id (a keyed hash), never his name, number or farmer id. The Lyzr key never
leaves this server.

The call itself decides nothing. It explains Bele and hears what he wants to sell. Filling the sale uses the same
listening rules and the same span checks as a voice note: every field must be found in HIS lines as this server
received them, every figure in its span. The draft then goes to the same read-back and his own Yes as typing or a
voice note. Nothing is listed by the call.
"""

from __future__ import annotations

import hashlib
import json
import os
import threading
import time
import urllib.error
import urllib.request
from typing import Any, Literal

from fastapi import HTTPException, Request  # module level: postponed annotations
from pydantic import BaseModel, ConfigDict, Field

from bele.levels.voicecall import params as P

GETS: dict[str, set[str]] = {}  # POST only; nothing here is read back by GET


def _err(status: int, code: str, message: str) -> HTTPException:
    return HTTPException(status, {"code": code, "message": message})


class EndIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    room: str = Field(min_length=1, max_length=200)


class SessionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    lang: Literal["kn", "te", "hi", "en"] | None = None  # the language on his screen; the call hears and writes in it


class ListingIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    said: str = Field(min_length=1, max_length=P.SAID_MAX_CHARS)  # his own lines only, as the call transcribed them
    lang: Literal["kn", "te", "hi", "en"] | None = None
    home_mandi: str = Field(default="Davangere", max_length=60)
    village_cluster: str = Field(default="Mayakonda", max_length=60)


class LyzrVoice:
    """Start and end one Lyzr voice session. Tests pass a fake `transport(path, body) -> dict`."""

    def __init__(self, api_key: str, agent_id: str, transport: Any = None) -> None:
        self._key, self.agent_id = api_key, agent_id
        self._transport = transport or self._http

    @classmethod
    def from_env(cls) -> "LyzrVoice | None":
        key, agent = os.environ.get("LYZR_API_KEY"), os.environ.get("BELE_VOICE_AGENT_ID")
        return cls(key, agent) if key and agent else None

    def _http(self, path: str, body: dict) -> dict:
        req = urllib.request.Request(P.LYZR_VOICE_BASE + path, data=json.dumps(body).encode(), method="POST",
                                     headers={"x-api-key": self._key, "Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=P.TIMEOUT_S) as r:
            raw = r.read()
        return json.loads(raw) if raw else {}

    def start(self, identity: str, lang: str | None = None) -> dict:
        body: dict = {"agentId": self.agent_id, "userIdentity": identity}
        if lang in P.VOICE_LANGS:  # the whole engine, with his language: the call transcribes him in his own script
            body["agentConfig"] = {"engine": {**P.VOICE_ENGINE, "language": lang}}
        return self._transport("/v1/sessions/start", body)

    def end(self, room: str) -> None:
        self._transport("/v1/sessions/end", {"roomName": room})


def mount(app: Any, ctx: Any) -> None:
    lock = threading.Lock()
    rooms: dict[str, tuple[str, float]] = {}  # room -> (farmer id, started at on the monotonic clock)
    starts: dict[str, list[float]] = {}  # farmer id -> start times in the last hour

    def service() -> LyzrVoice:
        v = getattr(app.state, "lyzr_voice", None)
        if v is None:
            v = LyzrVoice.from_env()
            app.state.lyzr_voice = v
        if v is None:
            raise _err(503, "VOICE_AGENT_OFF", "the Bele voice agent is not set up on this server")
        return v

    def opaque(fid: str) -> str:
        return "bele-" + hashlib.sha256(ctx.keys._sig(f"voicecall:{fid}").encode()).hexdigest()[:16]

    @app.post("/api/voicecall/session")
    def start(request: Request, body: SessionIn | None = None):
        fid, f = ctx.person(request)
        lang = (body.lang if body else None) or f.get("lang") or "kn"
        v = service()
        now = time.monotonic()
        with lock:
            recent = [t for t in starts.get(fid, []) if now - t < 3600]
            if len(recent) >= P.SESSIONS_PER_HOUR:
                raise _err(429, "TOO_MANY_CALLS", f"at most {P.SESSIONS_PER_HOUR} calls an hour; try again later")
            for room, (owner, at) in list(rooms.items()):  # one open call per farmer: an old one is closed first
                if owner == fid or now - at > P.SESSION_MINUTES * 60:
                    rooms.pop(room, None)
                    try:
                        v.end(room)
                    except Exception:  # noqa: BLE001  the old room may already be gone
                        pass
        try:
            s = v.start(opaque(fid), lang)
        except (urllib.error.URLError, TimeoutError, ValueError, OSError) as e:
            raise _err(502, "VOICE_AGENT_DOWN", f"the voice agent did not answer ({type(e).__name__})") from None
        room, url, token = s.get("roomName"), s.get("livekitUrl"), s.get("userToken")
        if not (room and url and token):
            raise _err(502, "VOICE_AGENT_DOWN", "the voice agent did not start a call")
        with lock:
            rooms[room] = (fid, now)
            starts[fid] = recent + [now]
        # only what the browser needs to join: never the agent config, the key, or his number
        return {"room": room, "url": url, "token": token, "lang": lang,
                "minutes": P.SESSION_MINUTES}

    @app.post("/api/voicecall/end")
    def end(body: EndIn, request: Request):
        fid, _ = ctx.person(request)
        with lock:
            owner = rooms.get(body.room)
            if owner is None or owner[0] != fid:
                raise _err(404, "NOT_FOUND", "no open call of yours with that room")
            rooms.pop(body.room, None)
        try:
            service().end(body.room)
        except HTTPException:
            raise
        except Exception:  # noqa: BLE001  the room ends by itself; the farmer's hang-up is done either way
            pass
        return {"ended": True}

    @app.post("/api/voicecall/listing")
    def listing(body: ListingIn, request: Request):
        """His own lines from the call -> the same drafts as a voice note, checked the same way. Nothing is listed."""
        from bele.voice.gemini import call_listing_prompt, draft_of, listing_checks, listing_schema

        _, f = ctx.person(request)
        lang = body.lang or f.get("lang") or "kn"
        said = body.said.strip()
        res = ctx.ai.ask_json("seller", "listing_from_call", call_listing_prompt(said, lang), listing_schema(lang))
        if res.data is None:
            # no model: the screen falls back to the typed line reader and the form, said so
            return {"transcript": said, "english": "", "draft_lot": None, "draft_dues": None, "checks": [],
                    "unconfirmed": [], "model": None, "lang": lang, "fell_back": res.reason or "no model"}
        raw = dict(res.data)
        checks = listing_checks(raw, said, lang)  # against HIS lines as received here, not the model's copy
        unconfirmed = [c.name for c in checks if not c.grounded]
        draft, dues, unconfirmed = draft_of(raw, unconfirmed, body.home_mandi, body.village_cluster)
        return {"transcript": said, "english": raw.get("english", ""), "draft_lot": draft, "draft_dues": dues,
                "checks": [c.__dict__ for c in checks], "unconfirmed": unconfirmed, "model": res.model, "lang": lang}
