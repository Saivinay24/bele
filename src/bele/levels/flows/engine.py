"""The flow engine: a fixed chain of steps, each one a call through the AI door (a Lyzr agent when BELE_LYZR=1,
else Gemini), each answer checked by code before the next step sees it, and a code rule for every step so a flow
always finishes. The trace says, step by step, who did it (which model, or "rule"), how long it took, and why a
model answer was refused.

    run(ai, "morning_run", STEPS, facts) -> {"flow", "steps": [...], "out": {...}, "facts_sent": facts}

What a flow may never do, and the checks that hold it to that:
  * no figure that is not in the facts it was given (numbers_ok)
  * no word that decides or promises: accept, approve, release, guarantee, will rise ... (words_ok)
  * English only on the operator's screen; a farmer hears only Bele's reviewed templates (english_ok)
  * a reference (L1, B2) or an action that code did not offer is refused (each flow's own check)
A flow ends in proposals. A person taps each one, and the tap goes to an endpoint that already existed, with every
rule it had (a cosign still needs the farmer's yes; a re-list still needs his yes to sell).
"""

from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass
from typing import Any, Callable

# words a flow's text must never carry: it proposes, a person decides, code moves money
DECIDING = ("accept on", "accept for", "accepted for", "approve", "approved", "release the", "release money",
            "released", "guarantee", "promise", "will rise", "will fall", "will go up", "will go down", "sure to",
            "definitely", "certainly")
INDIC = re.compile(r"[ऀ-෿]")
NUM = re.compile(r"\d[\d,]*(?:\.\d+)?")


def numbers_in(text: str) -> set[float]:
    out = set()
    for m in NUM.findall(text or ""):
        try:
            out.add(round(float(m.replace(",", "")), 2))
        except ValueError:
            pass
    return out


def numbers_of(obj: Any) -> set[float]:
    """Every number written anywhere in the facts (values and inside strings), plus its whole-number rounding."""
    out: set[float] = set()
    if isinstance(obj, bool) or obj is None:
        return out
    if isinstance(obj, (int, float)):
        out |= {round(float(obj), 2), float(round(obj)), round(float(obj), 1)}
    elif isinstance(obj, str):
        out |= numbers_in(obj)
    elif isinstance(obj, dict):
        for v in obj.values():
            out |= numbers_of(v)
    elif isinstance(obj, (list, tuple)):
        for v in obj:
            out |= numbers_of(v)
    return out


def strip_refs(text: str, refs: set[str]) -> str:
    for r in sorted(refs, key=len, reverse=True):
        text = re.sub(rf"\b{re.escape(r)}\b", " ", text)
    return text


def text_problems(text: str, facts: Any, refs: set[str], extra_banned: tuple[str, ...] = (), limit: int = 320) -> list[str]:
    """The three checks every sentence a flow writes goes through."""
    p: list[str] = []
    if not isinstance(text, str) or not text.strip():
        return ["empty text"]
    if len(text) > limit:
        p.append(f"longer than {limit} characters")
    if INDIC.search(text):
        p.append("not English (the operator screen is English; a farmer hears only reviewed templates)")
    low = text.lower()
    bad = [w for w in DECIDING + extra_banned if w in low]
    if bad:
        p.append("uses a deciding or promising word: " + ", ".join(bad))
    extra = numbers_in(strip_refs(text, refs)) - numbers_of(facts)
    if extra:
        p.append("a figure that is not in the facts: " + ", ".join(f"{x:g}" for x in sorted(extra)))
    return p


@dataclass(frozen=True)
class Step:
    name: str  # what the step does, shown on the trace
    agent: str  # the Lyzr agent level (bele-<agent>) and the meter's level
    purpose: str
    out: str  # the key its answer is kept under, for the steps after it
    schema: dict
    prompt: Callable[[dict], str]  # state -> the message
    check: Callable[[dict, dict], list[str]]  # (answer, state) -> problems; empty = accepted
    rule: Callable[[dict], dict]  # state -> the same shape, by code


def run(ai: Any, flow: str, steps: list[Step], facts: dict, *, case_id: str | None = None) -> dict[str, Any]:
    state: dict[str, Any] = {"facts": facts}
    trace = []
    for s in steps:
        t0 = time.monotonic()
        res = ai.ask_json(s.agent, s.purpose, s.prompt(state), s.schema, case_id=case_id)
        problems: list[str] = []
        if res.live:
            try:
                problems = s.check(res.data or {}, state)
            except Exception as e:  # noqa: BLE001  a malformed answer is a refused answer, never a crash
                problems = [f"check could not read the answer: {str(e)[:80]}"]
        if res.live and not problems:
            state[s.out], by = res.data, res.model
        else:
            state[s.out], by = s.rule(state), "rule"
        trace.append({"step": s.name, "agent": "bele-" + s.agent, "by": by, "model_tried": res.model,
                      "seconds": round(time.monotonic() - t0, 2),
                      "refused": problems or None, "fell_back": None if res.live else (res.reason or "no model")})
    return {"flow": flow, "steps": trace, "state": {k: v for k, v in state.items() if k != "facts"},
            "facts_sent": facts, "by_model": sum(1 for t in trace if t["by"] != "rule"), "by_rule":
                sum(1 for t in trace if t["by"] == "rule")}


def facts_text(facts: dict) -> str:
    return json.dumps(facts, ensure_ascii=False, separators=(",", ":"))
