"""Lyzr AI agents as a second provider behind the one AI door (levels/_ai.py).

What goes to Lyzr: only text-in, JSON-out understanding and wording purposes that are switched on (BELE_LYZR=1, and
BELE_LYZR_PURPOSES to narrow the list). Audio and images always stay on Gemini, speech out stays on Azure, and every
money and consent rule stays in Bele's code. A Lyzr answer is DATA: it must match the purpose's schema here, then the
level's own checker runs on it exactly as it does on a Gemini answer. On any Lyzr failure the same call goes to Gemini,
so turning Lyzr on can never make an answer worse than it is today.

One Lyzr agent per level (bele-seller, bele-buyers, bele-escrow, bele-retention), created once with
scripts/lyzr_agents.py and looked up by name on first use. The key only ever comes from the environment.
"""

from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any

BASE = "https://agent-prod.studio.lyzr.ai"
AGENT_PREFIX = "bele-"
LEVELS = ("seller", "buyers", "escrow", "retention",
          # the Cafe flows (levels/flows): one agent per kind of step, chained and checked by Bele's flow engine
          "flow_prices", "flow_triage", "flow_writer", "flow_recovery", "flow_rings")
# the purposes that are text in, JSON out, in the levels named above (quality reads photos and stays on Gemini)
TEXT_PURPOSES = frozenset({"farmer_ask_intent", "counter_ask_message", "outreach_message", "advisor_terms",
                           "advisor_word", "vehicle_draft", "need_from_speech", "word_proposal",
                           "flow_price_notes", "flow_triage", "flow_plan_lines", "flow_hold_read", "flow_call_script",
                           "flow_diagnose", "flow_next_step", "flow_ring_read", "flow_ring_note",
                           "listing_from_call"})
DESCRIBE = {"flow_prices": "Cafe price analyst: today's mandi price against its 30-day average, and the sell-or-store "
                           "rule on stored crop. JSON out",
            "flow_triage": "Cafe case triager: one offered action per open lot, ranked. JSON out",
            "flow_writer": "Cafe writer: the operator's plan lines and call scripts. JSON out",
            "flow_recovery": "Cafe recovery: diagnoses a stuck sale from its timeline and picks the next step. JSON out",
            "flow_rings": "Cafe ring reviewer: reads a bid-ring pattern flag and drafts the human reviewer's note. JSON out"}
# manager agents: the teams as Lyzr shows them in Studio; Bele's flow engine runs the steps in order and checks each
MANAGERS = {"cafe-manager": ("Bele JanAI Cafe flows: morning run, sell or hold, recovery, ring review",
                             ("flow_prices", "flow_triage", "flow_writer", "flow_recovery", "flow_rings")),
            "sale-manager": ("Bele sale levels: seller, buyers, escrow, retention",
                             ("seller", "buyers", "escrow", "retention"))}

ROLE = ("You are one part of Bele, a selling service for small farmers in Karnataka. Bele's own code decides every "
        "price, winner, payment and consent; you only understand text and word short messages, and your answer is "
        "checked by code before anyone sees it.")
INSTRUCTIONS = ("Do exactly the task in the message. Use only facts given in the message; never invent a number, a "
                "name or a date. Never promise or predict a price, a sale, a payment or a profit. Return only one JSON "
                "object that matches the JSON schema given in the message: no prose, no code fence.")


def agent_spec(level: str, provider: str, model: str) -> dict:
    return {"name": AGENT_PREFIX + level,
            "description": DESCRIBE.get(level, f"Bele {level} level: understanding and wording, JSON out"),
            "agent_role": ROLE, "agent_goal": f"Serve the {level} level of Bele with checked JSON answers.",
            "agent_instructions": INSTRUCTIONS, "provider_id": provider, "model": model, "temperature": 0,
            "top_p": 1, "features": [], "tools": [], "response_format": {"type": "json_object"},
            "store_messages": False}


def conforms(data: Any, schema: dict) -> bool:
    """Does `data` match a Gemini-style response schema (OBJECT, STRING, NUMBER, INTEGER, BOOLEAN, ARRAY; enum,
    nullable, required)? Strict on types and enums, ignores extra keys."""
    if data is None:
        return bool(schema.get("nullable"))
    t = str(schema.get("type", "")).upper()
    if t == "OBJECT":
        if not isinstance(data, dict):
            return False
        props = schema.get("properties", {})
        if any(k not in data for k in schema.get("required", [])):
            return False
        return all(conforms(data[k], s) for k, s in props.items() if k in data)
    if t == "ARRAY":
        return isinstance(data, list) and all(conforms(x, schema.get("items", {})) for x in data)
    if t == "STRING":
        ok = isinstance(data, str)
    elif t == "INTEGER":
        ok = isinstance(data, int) and not isinstance(data, bool)
    elif t == "NUMBER":
        ok = isinstance(data, (int, float)) and not isinstance(data, bool)
    elif t == "BOOLEAN":
        ok = isinstance(data, bool)
    else:
        ok = True
    return ok and ("enum" not in schema or data in schema["enum"])


def _json_schema(schema: dict) -> dict:
    """The Gemini schema in lower-case JSON Schema words, which every Lyzr model reads well."""
    out: dict[str, Any] = {}
    for k, v in schema.items():
        if k == "type":
            out[k] = str(v).lower()
        elif k == "properties":
            out[k] = {p: _json_schema(s) for p, s in v.items()}
        elif k == "items":
            out[k] = _json_schema(v)
        else:
            out[k] = v
    return out


@dataclass
class LyzrAnswer:
    data: dict
    model: str
    tokens_in: int
    tokens_out: int
    seconds: float


class LyzrError(Exception):
    pass


class Lyzr:
    def __init__(self, api_key: str, purposes: frozenset[str] = TEXT_PURPOSES, timeout: float = 20.0,
                 transport: Any = None) -> None:
        self._key, self.purposes, self.timeout = api_key, purposes, timeout
        self._agents: dict[str, dict] | None = None  # level -> {"id", "model"}
        self._transport = transport or self._http  # tests pass a fake

    @classmethod
    def from_env(cls) -> "Lyzr | None":
        key = os.environ.get("LYZR_API_KEY")
        if not key or os.environ.get("BELE_LYZR") != "1":
            return None
        only = {p.strip() for p in os.environ.get("BELE_LYZR_PURPOSES", "").split(",") if p.strip()}
        return cls(key, frozenset(only & TEXT_PURPOSES) if only else TEXT_PURPOSES)

    def routes(self, level: str, purpose: str) -> bool:
        return level in LEVELS and purpose in self.purposes

    def _http(self, method: str, path: str, body: dict | None = None) -> Any:
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(BASE + path, data=data, method=method,
                                     headers={"x-api-key": self._key, "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                return json.loads(r.read().decode())
        except urllib.error.HTTPError as e:
            raise LyzrError(f"HTTP {e.code}: {e.read().decode()[:120]}") from None
        except Exception as e:  # noqa: BLE001
            raise LyzrError(str(e)[:120]) from None

    def agents(self) -> dict[str, dict]:
        if self._agents is None:
            found = self._transport("GET", "/v3/agents/")
            self._agents = {a["name"][len(AGENT_PREFIX):]: {"id": a.get("_id") or a.get("agent_id"),
                                                             "model": f"{a.get('provider_id')}/{a.get('model')}"}
                            for a in (found if isinstance(found, list) else [])
                            if str(a.get("name", "")).startswith(AGENT_PREFIX)}
        return self._agents

    def status(self) -> dict[str, Any]:
        return {"on": True, "purposes": sorted(self.purposes)}

    def ask(self, level: str, prompt: str, schema: dict, session: str) -> LyzrAnswer:
        agent = self.agents().get(level)
        if not agent:
            raise LyzrError(f"no Lyzr agent named {AGENT_PREFIX}{level}; run scripts/lyzr_agents.py")
        msg = (prompt + "\n\nReturn only one JSON object that matches this JSON schema:\n" +
               json.dumps(_json_schema(schema), ensure_ascii=False))
        t0 = time.monotonic()
        out = self._transport("POST", "/v3/inference/chat/", {"user_id": "bele-server", "agent_id": agent["id"],
                                                               "session_id": session, "message": msg})
        secs = time.monotonic() - t0
        raw = out.get("response") if isinstance(out, dict) else None
        if not isinstance(raw, str):
            raise LyzrError("no response text")
        raw = raw.strip()
        if raw.startswith("```"):
            raw = raw.strip("`").removeprefix("json").strip()
        try:
            data = json.loads(raw)
        except ValueError:
            raise LyzrError("answer was not JSON") from None
        if not isinstance(data, dict) or not conforms(data, schema):
            raise LyzrError("answer did not match the schema")
        return LyzrAnswer(data, agent["model"], int(out.get("prompt_tokens") or 0),
                          int(out.get("completion_tokens") or 0), secs)
