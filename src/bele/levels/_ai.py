"""One door to the language model for every level, and one meter.

The split of the final spec: the model understands and words things; code decides every rupee, every winner, every
release and every refusal. So this helper only ever returns DATA to be checked by code, never an action.

    res = ctx.ai.ask_json("quality", "read_meter", prompt, schema, images=[(jpeg_bytes, "image/jpeg")])
    if res.mode == "live":  use res.data (a dict that matches the schema), then check it in code
    else:                   res.data is None: take the level's fallback path and label the answer
                            {"ai": true, "mode": "fallback", "note": FALLBACK_NOTE}

With no GEMINI_API_KEY (or when every model fails) the mode is "fallback": nothing is invented, and the caller says
so on screen. Every call, live or fallback, is one row in the table `ai_usage`, with the tokens the provider reported.
The same table receives the tokens of the existing voice calls (voice/gemini.py) and the characters and audio seconds
of the Azure voice (voice/azure.py) through their `on_usage` hooks, so a sale's AI cost is read from one place:
`ctx.ai.meter.summary()` and GET /api/ai/usage (the Cafe's key).

Keys only ever come from the environment (.env). Nothing here reads, stores or prints a key.
"""

from __future__ import annotations

import base64
import json
import time
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from fastapi import Request  # at module level: with postponed annotations FastAPI resolves it from here
from sqlalchemy import text

# who may read each GET endpoint of this module (the privacy matrix in eval/http_attacks.py reads this; see
# levels.declared_gets)
GETS = {"public": {"/api/ai/status"}, "operator": {"/api/ai/usage"}}

FALLBACK_NOTE = "prototype fallback: no AI key on this server, so this part did not use the language model"


@dataclass(frozen=True)
class AIResult:
    data: dict | None
    mode: str  # "live" | "fallback"
    model: str | None
    tokens_in: int
    tokens_out: int
    seconds: float
    reason: str | None = None  # why it fell back: "no key" or the provider's error, shortened

    @property
    def live(self) -> bool:
        return self.mode == "live"

    def label(self) -> dict[str, Any]:
        """What a response carries beside anything the model produced."""
        out: dict[str, Any] = {"ai": True, "mode": self.mode, "model": self.model}
        if not self.live:
            out["note"] = FALLBACK_NOTE
        return out


class Meter:
    """Counts every model and speech call in one table on the app's own database."""

    def __init__(self, engine, clock=None) -> None:
        self.engine, self.clock = engine, clock
        with engine.begin() as c:
            c.execute(text(
                "CREATE TABLE IF NOT EXISTS ai_usage (id INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT NOT NULL, "
                "level TEXT NOT NULL, purpose TEXT NOT NULL, provider TEXT NOT NULL, model TEXT, mode TEXT NOT NULL, "
                "tokens_in INTEGER NOT NULL DEFAULT 0, tokens_out INTEGER NOT NULL DEFAULT 0, "
                "characters INTEGER NOT NULL DEFAULT 0, audio_seconds REAL NOT NULL DEFAULT 0, "
                "seconds REAL NOT NULL DEFAULT 0, case_id TEXT)"))

    def _now(self) -> str:
        return (self.clock.now() if self.clock else datetime.now()).isoformat(timespec="seconds")

    def record(self, level: str, purpose: str, provider: str, model: str | None, mode: str, *, tokens_in: int = 0,
               tokens_out: int = 0, characters: int = 0, audio_seconds: float = 0.0, seconds: float = 0.0,
               case_id: str | None = None) -> None:
        with self.engine.begin() as c:
            c.execute(text(
                "INSERT INTO ai_usage (at, level, purpose, provider, model, mode, tokens_in, tokens_out, characters, "
                "audio_seconds, seconds, case_id) VALUES (:at, :level, :purpose, :provider, :model, :mode, :ti, :to, "
                ":ch, :au, :s, :cid)"),
                {"at": self._now(), "level": level, "purpose": purpose, "provider": provider, "model": model,
                 "mode": mode, "ti": int(tokens_in), "to": int(tokens_out), "ch": int(characters),
                 "au": float(audio_seconds), "s": round(float(seconds), 3), "cid": case_id})

    def on_usage(self, provider: str, model: str, usage: dict, seconds: float) -> None:
        """The hook voice/gemini.py and voice/azure.py call for the calls they make themselves."""
        self.record("voice", "listen_or_speak", provider, model, "live",
                    tokens_in=usage.get("promptTokenCount", 0), tokens_out=usage.get("candidatesTokenCount", 0),
                    characters=usage.get("characters", 0), audio_seconds=usage.get("audio_seconds", 0.0),
                    seconds=seconds)

    def summary(self, case_id: str | None = None) -> dict[str, Any]:
        where, args = ("WHERE case_id = :cid", {"cid": case_id}) if case_id else ("", {})
        with self.engine.begin() as c:
            rows = c.execute(text(
                "SELECT level, purpose, provider, model, mode, COUNT(*), SUM(tokens_in), SUM(tokens_out), "
                f"SUM(characters), SUM(audio_seconds), SUM(seconds) FROM ai_usage {where} "
                "GROUP BY level, purpose, provider, model, mode ORDER BY level, purpose, provider, model, mode"),
                args).all()
        by = [{"level": r[0], "purpose": r[1], "provider": r[2], "model": r[3], "mode": r[4], "calls": r[5],
               "tokens_in": r[6] or 0, "tokens_out": r[7] or 0, "characters": r[8] or 0,
               "audio_seconds": round(r[9] or 0.0, 2), "seconds": round(r[10] or 0.0, 3)} for r in rows]
        return {"calls": sum(x["calls"] for x in by), "live_calls": sum(x["calls"] for x in by if x["mode"] == "live"),
                "fallback_calls": sum(x["calls"] for x in by if x["mode"] == "fallback"),
                "tokens_in": sum(x["tokens_in"] for x in by), "tokens_out": sum(x["tokens_out"] for x in by),
                "characters": sum(x["characters"] for x in by),
                "audio_seconds": round(sum(x["audio_seconds"] for x in by), 2), "by": by}


def session_id(level: str, purpose: str, case_id: str | None) -> str:
    """The Lyzr session for a call: long enough for Lyzr (it answers "Session not found" to short ids such as a
    9-character case id) and never the case id itself, which stays on this server."""
    import hashlib

    tail = hashlib.sha256(f"{case_id or purpose}".encode()).hexdigest()[:16]
    return f"bele-{level}-{tail}"


class AI:
    def __init__(self, meter: Meter, gemini: Any | None, lyzr: Any | None = None) -> None:
        self.meter, self.gemini, self.lyzr = meter, gemini, lyzr

    @property
    def available(self) -> bool:
        return self.gemini is not None or self.lyzr is not None

    def status(self) -> dict[str, Any]:
        provider = "gemini" if self.gemini is not None else ("lyzr" if self.lyzr is not None else None)
        out: dict[str, Any] = {"mode": "live" if self.available else "fallback", "provider": provider,
                               "note": None if self.available else FALLBACK_NOTE}
        if self.lyzr is not None:
            out["lyzr"] = self.lyzr.status()
        return out

    def _ask_lyzr(self, level: str, purpose: str, prompt: str, schema: dict, case_id: str | None) -> AIResult | None:
        """The Lyzr agent for this level, when this purpose is routed there. None on any failure (the failure is one
        meter row), and the caller then asks Gemini exactly as before."""
        t0 = time.monotonic()
        try:
            a = self.lyzr.ask(level, prompt, schema, session=session_id(level, purpose, case_id))
        except Exception as e:  # noqa: BLE001  any Lyzr failure goes back to the Gemini path
            self.meter.record(level, purpose, "lyzr", None, "fallback", seconds=time.monotonic() - t0,
                              case_id=case_id)
            self.last_lyzr_error = str(e)[:160]
            return None
        self.meter.record(level, purpose, "lyzr", a.model, "live", tokens_in=a.tokens_in, tokens_out=a.tokens_out,
                          seconds=a.seconds, case_id=case_id)
        return AIResult(a.data, "live", "lyzr:" + a.model, a.tokens_in, a.tokens_out, a.seconds)

    def ask_json(self, level: str, purpose: str, prompt: str, schema: dict, *,
                 images: list[tuple[bytes, str]] | tuple = (), audio: tuple[bytes, str] | None = None,
                 case_id: str | None = None) -> AIResult:
        """One model call that must answer in JSON matching `schema` (Gemini response schema). Images and audio are
        (bytes, mime type). Returns mode "fallback" with data None when there is no key or the call fails; it never
        raises and never makes anything up."""
        if self.lyzr is not None and not audio and not images and self.lyzr.routes(level, purpose):
            res = self._ask_lyzr(level, purpose, prompt, schema, case_id)
            if res is not None:
                return res
        t0 = time.monotonic()
        if self.gemini is None:
            self.meter.record(level, purpose, "none", None, "fallback", case_id=case_id)
            return AIResult(None, "fallback", None, 0, 0, 0.0, "no key")
        parts: list[dict] = [{"inline_data": {"mime_type": mime, "data": base64.b64encode(b).decode()}}
                             for b, mime in ([audio] if audio else []) + list(images)]
        parts.append({"text": prompt})
        body = {"contents": [{"parts": parts}],
                "generationConfig": {"responseMimeType": "application/json", "responseSchema": schema,
                                     "temperature": 0}}
        hook, self.gemini.on_usage = self.gemini.on_usage, None  # this call is counted here, under its own level
        try:
            d = self.gemini._call(self.gemini.models, body)
            data = json.loads(d["candidates"][0]["content"]["parts"][0]["text"])
            if not isinstance(data, dict):
                raise ValueError("the model did not return an object")
        except Exception as e:  # noqa: BLE001  any failure is a fallback, said out loud
            secs = time.monotonic() - t0
            self.meter.record(level, purpose, "gemini", None, "fallback", seconds=secs, case_id=case_id)
            return AIResult(None, "fallback", None, 0, 0, secs, str(e)[:160])
        finally:
            self.gemini.on_usage = hook
        u, secs = d.get("usageMetadata") or {}, time.monotonic() - t0
        ti, to = int(u.get("promptTokenCount", 0)), int(u.get("candidatesTokenCount", 0))
        model = self.gemini.last_model
        self.meter.record(level, purpose, "gemini", model, "live", tokens_in=ti, tokens_out=to, seconds=secs,
                          case_id=case_id)
        return AIResult(data, "live", model, ti, to, secs)


def attach(app: Any, ctx: Any) -> AI:
    """Build the meter and the helper on the app's database, hook the existing voice clients, and add the Cafe's
    read-only usage endpoint. Called once by mount_levels before any level mounts."""
    meter = Meter(ctx.agent.store.engine, ctx.clock)
    for client in (ctx.voice, ctx.speaker):
        if client is not None and hasattr(client, "on_usage"):
            client.on_usage = meter.on_usage
    from bele.levels._lyzr import Lyzr

    ai = AI(meter, ctx.voice, Lyzr.from_env() if getattr(app.state, "ai_enabled", True) else None)
    ctx.ai = ai
    app.state.ai = ai

    @app.get("/api/ai/status")
    def ai_status():
        """Public: is the language model live on this server, or is every AI part in the labelled fallback mode."""
        return ai.status()

    @app.get("/api/ai/usage")
    def ai_usage(request: Request, case_id: str | None = None):
        """The Cafe's key only: calls, tokens, characters and audio seconds, grouped by level, purpose and model."""
        ctx.need(request, "operator")
        return meter.summary(case_id)

    return ai
