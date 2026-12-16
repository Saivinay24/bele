"""C-call: time per call on the sample lot, through the call API (Call Bele; the telephone line is simulated).

Drives the stage demo's sample lot (20 quintal maize, owes Manjunath 15,000) from the first ring to an accepted
sale, and then the payout call, exactly as a caller would: start, PIN, the lot after the tone (the stage demo's
sample caller: audio skipped), 1 to the read-back, 1 to the lender question, call again, 1 for the best offer, 1 to
the read-back, call again, 1 to the slip.

Per step it records what is measured, nothing else:
  * the prompt's length in characters (farmer's language and English mirror), and the server's own processing time
    for the step (x-elapsed-ms, voice off for the walk itself);
  * ONLY when a speech service is configured and answers: the prompt's real audio duration, read from the WAV header
    the service returned, and how long it took to make. Otherwise `audio_seconds` is null and `audio_reason` says why;
  * ONLY when a speech-to-text service is configured and answers: hearing latency on one recorded test clip
    (eval/voice_set). Otherwise null, with the reason.
Durations are never estimated from character counts.

Usage: uv run python eval/call_walk.py [--lang kn|te|hi]
Writes evidence/C-call_<YYYYMMDD-HHMMSS>.json (never overwrites an older file).
"""

from __future__ import annotations

import argparse
import io
import json
import os
import sys
import tempfile
import time
import wave
from datetime import datetime
from pathlib import Path

from fastapi.testclient import TestClient

from bele.adapters.simulated import PriceBook
from bele.api.app import create_app
from bele.domain.decision import PriceRange
from bele.forecast.service import FixedRanges
from bele.wiring import DEMO_PRICES

ROOT = Path(__file__).resolve().parent.parent
FLAT = FixedRanges({("maize", "Davangere"): [PriceRange(28, 1400, 1550, 1700, 0.81), PriceRange(56, 1380, 1560, 1750, 0.83)]})
PHONE, PIN = "9900011122", "2580"


def wav_seconds(data: bytes) -> float:
    with wave.open(io.BytesIO(data)) as w:
        return w.getnframes() / float(w.getframerate())


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--lang", default="kn", choices=["kn", "te", "hi"])
    args = ap.parse_args()
    os.environ.setdefault("BELE_DEMO_IDS", "694")  # the same lot id as the tests: the same simulated bids
    tmp = Path(tempfile.mkdtemp(prefix="bele-call-walk-"))
    # the walk runs with voice OFF so its own steps are not slowed or changed by a speech service; speech is then
    # measured separately, on the very prompts the walk produced, with a second app that has voice as configured
    app = create_app(f"sqlite:///{tmp / 'walk.db'}", price_book=PriceBook(DEMO_PRICES, {"maize": "call walk"}),
                     ranges=FLAT, voice_enabled=False, demo=True)
    steps: list[dict] = []
    with TestClient(app) as c:
        demo = {"authorization": "Bearer " + c.post("/api/demo/session").json()["demo_key"]}
        sms = c.post("/api/farmers/otp", json={"phone": PHONE}).json()["simulated_sms"]
        person = {"x-bele-person": c.post("/api/farmers/verify", json={
            "phone": PHONE, "code": sms.split("code is ")[1][:6], "name": "Basavaraj", "lang": args.lang}).json()["person_key"]}
        c.post("/api/farmers/call-pin", json={"pin": PIN}, headers=person).raise_for_status()
        state: dict = {}

        def record(call_no: int, action: str, r) -> dict:
            r.raise_for_status()
            s = r.json()
            state.update(s)
            steps.append({"call": call_no, "action": action, "step": s["state"], "expects": s["expects"],
                          "ended": s["ended"], "prompt_lang": s["prompt"]["lang"],
                          "prompt_chars": len(s["prompt"]["text"]), "prompt_chars_en": len(s["prompt"]["en"]),
                          "hold_chars": len(s["hold"]["text"]) if s["hold"] else None,
                          "server_ms": float(r.headers.get("x-elapsed-ms", "nan")),
                          "prompt": s["prompt"]["text"], "prompt_en": s["prompt"]["en"],
                          "hold": s["hold"]["text"] if s["hold"] else None})
            return s

        def ring(call_no: int) -> dict:
            r = c.post("/api/call/start", json={"from": PHONE})
            state["key"] = {"authorization": "Bearer " + r.json()["call_key"]}
            record(call_no, "ring", r)
            return press(call_no, PIN, "PIN")

        def press(call_no: int, digits: str, action: str) -> dict:
            return record(call_no, action, c.post(f"/api/call/{state['call_id']}/keys",
                                                  json={"digits": digits, "turn": state["turn"]}, headers=state["key"]))

        def advance_until(cid: str, target: str) -> int:
            n = 0
            while app.state.agent.view(cid).state.value != target and n < 12:
                c.post("/api/demo/advance", json={"minutes": 720}, headers=demo).raise_for_status()
                n += 1
            return n

        ring(1)
        record(1, "says the lot after the tone (sample caller, audio skipped)",
               c.post(f"/api/call/{state['call_id']}/speech", data={"turn": state["turn"], "sample": "1"},
                      headers=state["key"]))
        cid = state["case_id"]
        press(1, "1", "1: yes to the read-back")
        press(1, "1", "1: yes to asking the lender")
        bid_clock = advance_until(cid, "awaiting_farmer")
        ring(2)
        press(2, "1", "1: the best offer")
        sale = press(2, "1", "1: yes to the sale read-back")
        accepted = app.state.agent.view(cid).state.value
        pay_clock = advance_until(cid, "awaiting_payout_ok")
        ring(3)
        press(3, "1", "1: yes to the slip")
        v = app.state.agent.view(cid)

    # ---- speech: measured only when a service is configured here and answers
    speech_env = {"azure": bool(os.environ.get("AZURE_SPEECH_KEY")), "gemini": bool(os.environ.get("GEMINI_API_KEY"))}
    audio_reason = None
    hearing = {"seconds": None, "reason": None, "clip": None}
    if not any(speech_env.values()):
        audio_reason = "no speech service configured in this environment (AZURE_SPEECH_KEY and GEMINI_API_KEY unset)"
        hearing["reason"] = "no speech-to-text service configured (GEMINI_API_KEY unset)"
        for s in steps:
            s["audio_seconds"], s["audio_make_ms"], s["audio_reason"] = None, None, audio_reason
    else:
        voiced = create_app(f"sqlite:///{tmp / 'speech.db'}", price_book=PriceBook(DEMO_PRICES, {"maize": "call walk"}),
                            ranges=FLAT, demo=True)
        speakers = [(n, f) for n, f in (("azure", voiced.state.speaker and voiced.state.speaker.speak),
                                         ("gemini", voiced.state.voice and voiced.state.voice.speak)) if f]
        for s in steps:
            s["audio_seconds"] = s["audio_make_ms"] = s["audio_service"] = None
            for name, speak in speakers:
                t0 = time.perf_counter()
                try:
                    data = speak(s["prompt"], s["prompt_lang"])
                except RuntimeError as e:
                    s["audio_reason"] = f"{name} refused: {str(e)[:80]}"
                    continue
                s["audio_seconds"] = round(wav_seconds(data), 2)
                s["audio_make_ms"] = round((time.perf_counter() - t0) * 1000, 1)
                s["audio_service"], s["audio_reason"] = name, None
                break
        clips = sorted((ROOT / "eval" / "voice_set").glob("*.wav"))
        if voiced.state.voice is None:
            hearing["reason"] = "no speech-to-text service configured (GEMINI_API_KEY unset)"
        elif not clips:
            hearing["reason"] = "no recorded test clip in eval/voice_set"
        else:
            t0 = time.perf_counter()
            try:
                voiced.state.voice.hear_listing(clips[0].read_bytes(), "audio/wav", args.lang)
                hearing = {"seconds": round(time.perf_counter() - t0, 2), "reason": None, "clip": clips[0].name,
                           "note": "one synthetic phone-quality test clip, not a real farmer's call"}
            except RuntimeError as e:
                hearing["reason"] = f"speech-to-text refused: {str(e)[:80]}"

    measured = [s["audio_seconds"] for s in steps if s.get("audio_seconds") is not None]
    by_call = {}
    for n in sorted({s["call"] for s in steps}):
        mine = [s for s in steps if s["call"] == n]
        by_call[str(n)] = {"steps": len(mine), "prompt_chars": sum(s["prompt_chars"] for s in mine),
                           "key_presses_and_speech": len(mine) - 1,
                           "audio_seconds": round(sum(s["audio_seconds"] for s in mine), 1)
                           if all(s.get("audio_seconds") is not None for s in mine) else None}
    res = {"protocol": __doc__.strip(), "line": "simulated", "lang": args.lang, "lot": "stage sample lot (20 qtl maize, "
           "owes Manjunath 15,000)", "case_state_after_call_2": accepted, "final_state": v.state.value,
           "farmer_paise": (v.settlement or {}).get("farmer_paise"),
           "approvals": [{"gate": a["gate"], "amount_paise": a["amount_paise"], "channel": a["channel"]}
                         for a in v.approvals if a["by"] == "farmer"],
           "calls": len(by_call), "by_call": by_call,
           "demo_clock_skips_of_12h": {"to_offers": bid_clock, "to_slip": pay_clock},
           "speech_configured": speech_env,
           "audio_seconds_total": round(sum(measured), 1) if measured and len(measured) == len(steps) else None,
           "audio_reason": audio_reason, "hearing_latency": hearing, "steps": steps}
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    out = ROOT / "evidence" / f"C-call_{stamp}.json"
    if out.exists():
        sys.exit(f"{out} exists; not overwriting")
    out.write_text(json.dumps(res, indent=2, ensure_ascii=False))
    print(json.dumps({k: res[k] for k in ("lang", "case_state_after_call_2", "final_state", "farmer_paise", "calls",
                                          "by_call", "audio_seconds_total", "audio_reason", "hearing_latency")},
                     indent=2, ensure_ascii=False))
    print("saved", out.relative_to(ROOT))
    assert sale["ended"] and accepted in ("awaiting_funds", "sell_arranging", "awaiting_payout_ok") and v.state.value == "paid"


if __name__ == "__main__":
    main()
