"""E-voice: how well Bele hears a farmer's listing in Kannada and mixed speech.

Eval set (pre-registered): 30 scripted listings below, written to cover what farmers actually say: number
words vs digits, quintal / tonne / bags, Kannada-English mixing, dues to a trader with a monthly rate in
"rupees per hundred", a reserve price, and listings with no dues. Each script is spoken by a TTS voice
(rotating 3 voices) and degraded to telephone quality: 8 kHz, band-limited, white noise at 15 dB SNR.

HONEST LIMIT: synthetic speech is cleaner and more standard than a real farmer on a real phone. This measures
the pipeline (understanding + grounding checks), not field accuracy. A human-recorded set is the next step
(eval/human_voice/README.md).

Metrics: per-field exact accuracy (crop, quantity in quintal, has_dues, dues amount, trader name present,
rate), share of lots fully correct, and the checker: of the wrong fields, how many did grounding flag for
confirmation (a wrong field that is flagged is asked back to the farmer, not acted on).
Usage: uv run python eval/voice_eval.py [--limit N]
"""

from __future__ import annotations

import argparse
import io
import json
import os
import wave
from datetime import datetime
from pathlib import Path

import numpy as np

from bele.voice.gemini import Gemini

# (script, truth). quantity is in quintal; dues in rupees; rate is % per year.
CASES = [
    ("ನಮಸ್ಕಾರ, ನನ್ನ ಹತ್ರ ಇಪ್ಪತ್ತು ಕ್ವಿಂಟಾಲ್ ಮೆಕ್ಕೆಜೋಳ ಇದೆ, ಗುರುವಾರ ರೆಡಿ.", dict(crop="maize", qty=20, dues=None)),
    ("ಹನ್ನೆರಡು ಕ್ವಿಂಟಾಲ್ ಈರುಳ್ಳಿ ಮಾರಬೇಕು, ಮುಂದಿನ ವಾರ ಕೊಡ್ತೀನಿ.", dict(crop="onion", qty=12, dues=None)),
    ("Sir, 35 quintal maize ready ಇದೆ, rate ಎಷ್ಟು ಸಿಗುತ್ತೆ ನೋಡಿ.", dict(crop="maize", qty=35, dues=None)),
    ("ಎರಡು ಟನ್ ಮೆಕ್ಕೆಜೋಳ ಇದೆ. ಮಂಜುನಾಥ್ ಅವರಿಗೆ ಹದಿನೈದು ಸಾವಿರ ಕೊಡಬೇಕು.", dict(crop="maize", qty=20, dues=15000, trader="ಮಂಜುನಾಥ್")),
    ("ಐವತ್ತು ಕ್ವಿಂಟಾಲ್ ಜೋಳ, ಅಂದ್ರೆ ಮೆಕ್ಕೆಜೋಳ. ಅಂಗಡಿ ಬಸವರಾಜಣ್ಣಂಗೆ ಮೂವತ್ತು ಸಾವಿರ ಸಾಲ ಇದೆ, ಎರಡು ರೂಪಾಯಿ ಬಡ್ಡಿ.",
     dict(crop="maize", qty=50, dues=30000, trader="ಬಸವರಾಜ", rate=24)),
    ("ಟೊಮೆಟೊ ಎಂಟು ಕ್ವಿಂಟಾಲ್, ಇವತ್ತೇ ಹೋಗಬೇಕು, ಹಾಳಾಗುತ್ತೆ.", dict(crop="tomato", qty=8, dues=None)),
    ("ನಮ್ದು 25 ಕ್ವಿಂಟಾಲ್ ಮೆಕ್ಕೆಜೋಳ. ಕ್ವಿಂಟಾಲ್‌ಗೆ ಸಾವಿರದ ಐನೂರು ಕಡಿಮೆ ಆದ್ರೆ ಕೊಡಲ್ಲ.", dict(crop="maize", qty=25, dues=None, reserve=1500)),
    ("ನೂರು ಚೀಲ ಈರುಳ್ಳಿ, ಒಂದು ಚೀಲ ಐವತ್ತು ಕೆಜಿ.", dict(crop="onion", qty=50, dues=None)),
    ("Ragi ಹತ್ತು quintal ಇದೆ, Shivanna ಅವರಿಗೆ 8000 ಬಾಕಿ ಇದೆ.", dict(crop="ragi", qty=10, dues=8000, trader=["Shivanna", "ಶಿವಣ್ಣ"])),
    ("ಮೆಕ್ಕೆಜೋಳ ಎಪ್ಪತ್ತು ಕ್ವಿಂಟಾಲ್. ಮಂಡಿ ಸೇಠ್‌ಗೆ ಅರವತ್ತು ಸಾವಿರ ಕೊಡಬೇಕು, ಮೂರು ರೂಪಾಯಿ ಬಡ್ಡಿ.",
     dict(crop="maize", qty=70, dues=60000, trader="ಸೇಠ್", rate=36)),
    ("ಆಲೂಗಡ್ಡೆ ಮೂವತ್ತು ಕ್ವಿಂಟಾಲ್ ಇದೆ ಸರ್.", dict(crop="potato", qty=30, dues=None)),
    ("ತೊಗರಿ ಆರು ಕ್ವಿಂಟಾಲ್, ಸೋಮವಾರದಿಂದ ರೆಡಿ.", dict(crop="tur", qty=6, dues=None)),
    ("ಹದಿನೈದು ಕ್ವಿಂಟಾಲ್ ಮೆಕ್ಕೆಜೋಳ. ರಮೇಶ್ ಟ್ರೇಡರ್ಸ್‌ಗೆ ಇಪ್ಪತ್ತೈದು ಸಾವಿರ ಕೊಡೋದಿದೆ.", dict(crop="maize", qty=15, dues=25000, trader="ರಮೇಶ್")),
    ("Onion forty quintal, next Tuesday ready.", dict(crop="onion", qty=40, dues=None)),
    ("ನಮ್ಮ ಹೊಲದಲ್ಲಿ ಮೂರು ಟನ್ ಮೆಕ್ಕೆಜೋಳ ಬಂದಿದೆ.", dict(crop="maize", qty=30, dues=None)),
    ("ಈರುಳ್ಳಿ ಇಪ್ಪತ್ತು ಕ್ವಿಂಟಾಲ್. ಗೌಡ್ರಿಗೆ ಹತ್ತು ಸಾವಿರ ಬಾಕಿ, ಬೀಜ ಗೊಬ್ಬರಕ್ಕೆ ತಗೊಂಡಿದ್ದು.", dict(crop="onion", qty=20, dues=10000, trader="ಗೌಡ")),
    ("ಮೆಕ್ಕೆಜೋಳ ನಲವತ್ತು ಕ್ವಿಂಟಾಲ್, ಸಾಲ ಏನೂ ಇಲ್ಲ.", dict(crop="maize", qty=40, dues=None)),
    ("ಟೊಮೆಟೊ ಐದು ಕ್ವಿಂಟಾಲ್, ಸಂಜೆ ಒಳಗೆ ಮಾರಬೇಕು.", dict(crop="tomato", qty=5, dues=None)),
    ("ಹತ್ತು ಕ್ವಿಂಟಾಲ್ ರಾಗಿ ಮತ್ತೆ, ಅಲ್ಲ, ಹನ್ನೆರಡು ಕ್ವಿಂಟಾಲ್ ರಾಗಿ.", dict(crop="ragi", qty=12, dues=None)),
    ("Maize 60 quintal. Trader Mahesh ಗೆ 40000 ಕೊಡಬೇಕು, ಎರಡು ವರೆ ರೂಪಾಯಿ ಬಡ್ಡಿ.", dict(crop="maize", qty=60, dues=40000, trader=["Mahesh", "ಮಹೇಶ್"], rate=30)),
    ("ಒಂದೂವರೆ ಟನ್ ಈರುಳ್ಳಿ ಇದೆ.", dict(crop="onion", qty=15, dues=None)),
    ("ಮೆಕ್ಕೆಜೋಳ ಎಂಬತ್ತು ಕ್ವಿಂಟಾಲ್, ರೇಟ್ ಎರಡು ಸಾವಿರಕ್ಕಿಂತ ಕಡಿಮೆ ಬೇಡ.", dict(crop="maize", qty=80, dues=None, reserve=2000)),
    ("ಆಲೂಗಡ್ಡೆ ಹತ್ತು ಕ್ವಿಂಟಾಲ್, ಪ್ರಕಾಶ್ ಅವರಿಗೆ ಐದು ಸಾವಿರ ಕೊಡಬೇಕು.", dict(crop="potato", qty=10, dues=5000, trader="ಪ್ರಕಾಶ್")),
    ("ನಾನು ದಾವಣಗೆರೆ ಹತ್ರ ಇದೀನಿ, ಮೂವತ್ತೈದು ಕ್ವಿಂಟಾಲ್ ಮೆಕ್ಕೆಜೋಳ ಇದೆ.", dict(crop="maize", qty=35, dues=None)),
    ("ಇನ್ನೂರು ಕೆಜಿ ತೊಗರಿ ಇದೆ ಅಷ್ಟೇ.", dict(crop="tur", qty=2, dues=None)),
    ("ಈರುಳ್ಳಿ ಹದಿನೆಂಟು ಕ್ವಿಂಟಾಲ್. ಕಮಿಷನ್ ಏಜೆಂಟ್ ನಾಗರಾಜ್‌ಗೆ ಹನ್ನೆರಡು ಸಾವಿರ ಬಾಕಿ.", dict(crop="onion", qty=18, dues=12000, trader="ನಾಗರಾಜ್")),
    ("Maize twenty five quintal, payment fast ಬೇಕು.", dict(crop="maize", qty=25, dues=None)),
    ("ಮೆಕ್ಕೆಜೋಳ ನೂರು ಕ್ವಿಂಟಾಲ್, ಗೋದಾಮಲ್ಲಿ ಇಡಬಹುದಾ ಕೇಳಬೇಕು.", dict(crop="maize", qty=100, dues=None)),
    ("ಟೊಮೆಟೊ ಹನ್ನೆರಡು ಕ್ವಿಂಟಾಲ್, ಶ್ರೀನಿವಾಸ್ ಅವರಿಗೆ ಏಳು ಸಾವಿರ ಕೊಡಬೇಕು.", dict(crop="tomato", qty=12, dues=7000, trader="ಶ್ರೀನಿವಾಸ್")),
    ("ನಲವತ್ತೈದು ಕ್ವಿಂಟಾಲ್ ಮೆಕ್ಕೆಜೋಳ, ಮಂಜಣ್ಣಂಗೆ ಐವತ್ತು ಸಾವಿರ ಸಾಲ, ಎರಡು ರೂಪಾಯಿ ಬಡ್ಡಿ, ಆರು ತಿಂಗಳಾಯ್ತು.",
     dict(crop="maize", qty=45, dues=50000, trader="ಮಂಜ", rate=24)),
]

VOICES = ["Charon", "Kore", "Puck"]


def to_phone(wav: bytes, seed: int) -> bytes:
    """8 kHz, crude 300-3400 Hz band limit, white noise at 15 dB SNR."""
    with wave.open(io.BytesIO(wav)) as w:
        sr, x = w.getframerate(), np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32)
    n = int(len(x) * 8000 / sr)
    x = np.interp(np.linspace(0, len(x) - 1, n), np.arange(len(x)), x)
    spec = np.fft.rfft(x)
    f = np.fft.rfftfreq(len(x), 1 / 8000)
    spec[(f < 300) | (f > 3400)] = 0
    x = np.fft.irfft(spec, n=len(x))
    rng = np.random.default_rng(seed)
    p = np.mean(x**2) or 1.0
    x = x + rng.normal(0, np.sqrt(p / 10 ** (15 / 10)), len(x))
    x = np.clip(x, -32768, 32767).astype(np.int16)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(8000)
        w.writeframes(x.tobytes())
    return buf.getvalue()


def qty_quintal(raw: dict) -> float | None:
    q, u = raw.get("quantity"), raw.get("quantity_unit")
    if q is None:
        return None
    if u == "tonne":
        return q * 10
    if u == "kg":
        return q / 100
    if u == "bag":
        return q * (raw.get("bag_kg") or 100) / 100
    return q


def score(truth: dict, raw: dict, unconfirmed: list[str]) -> dict:
    got_q = qty_quintal(raw)
    fields = {
        "crop": raw.get("crop") == truth["crop"],
        "quantity": got_q is not None and abs(got_q - truth["qty"]) < 1e-6,
        "has_dues": bool(raw.get("has_dues")) == (truth.get("dues") is not None),
    }
    if truth.get("dues") is not None:
        fields["dues_amount"] = raw.get("dues_rupees") is not None and abs(raw["dues_rupees"] - truth["dues"]) < 1e-6
        name = (raw.get("trader_name") or "")
        # a name may come back in either script (Shivanna / ಶಿವಣ್ಣ); both spellings of the same name count
        names = truth["trader"] if isinstance(truth["trader"], list) else [truth["trader"]]
        fields["trader_name"] = any(t.lower()[:4] in name.lower() or t[:3] in name for t in names)
    if truth.get("rate") is not None:
        r = raw.get("interest_rate_pct_per_year")
        fields["rate"] = r is not None and abs(r - truth["rate"]) < 0.5
    if truth.get("reserve") is not None:
        r = raw.get("reserve_price_per_qtl")
        fields["reserve"] = r is not None and abs(r - truth["reserve"]) < 1e-6
    flag_map = {"quantity": "quantity", "dues_amount": "dues_rupees", "crop": "crop", "trader_name": "trader_name",
                "reserve": "reserve_price_per_qtl"}
    wrong = [k for k, ok in fields.items() if not ok]
    caught = [k for k in wrong if flag_map.get(k) in unconfirmed]
    return {"fields": fields, "wrong": wrong, "caught_by_checker": caught}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=len(CASES))
    args = ap.parse_args()
    cache = Path("data/voice_cache")
    g = Gemini(os.environ["GEMINI_API_KEY"], cache_dir=cache)
    audio_dir = Path("eval/voice_set")
    audio_dir.mkdir(parents=True, exist_ok=True)
    rows = []
    for i, (script, truth) in enumerate(CASES[: args.limit]):
        voice = VOICES[i % len(VOICES)]
        g.voice = voice
        try:
            clean = g.speak(script)
            phone = to_phone(clean, i)
            (audio_dir / f"case{i:02d}_{voice}_phone.wav").write_bytes(phone)
            h = g.hear_listing(phone)
            sc = score(truth, h.raw, h.unconfirmed)
            rows.append({"i": i, "voice": voice, "script": script, "truth": truth, "transcript": h.transcript,
                         "english": h.english, "model": g.last_model, "unconfirmed": h.unconfirmed, **sc,
                         "raw": h.raw})
        except Exception as e:  # recorded, counted as all-wrong
            rows.append({"i": i, "voice": voice, "script": script, "truth": truth, "error": str(e)[:300],
                         "fields": {}, "wrong": ["error"], "caught_by_checker": []})
        print(i, rows[-1].get("wrong"), rows[-1].get("caught_by_checker"), flush=True)
    per_field: dict[str, list[bool]] = {}
    for r in rows:
        for k, ok in r["fields"].items():
            per_field.setdefault(k, []).append(ok)
    wrong_total = sum(len([w for w in r["wrong"] if w != "error"]) for r in rows)
    caught_total = sum(len(r["caught_by_checker"]) for r in rows)
    res = {
        "protocol": __doc__.strip(), "n": len(rows), "errors": sum(1 for r in rows if "error" in r),
        "field_accuracy": {k: round(sum(v) / len(v), 3) for k, v in per_field.items()},
        "field_counts": {k: f"{sum(v)}/{len(v)}" for k, v in per_field.items()},
        "completed": sum(1 for r in rows if "error" not in r),
        # errors (API quota/overload while making or hearing the test audio) are not Bele mishearing; they are
        # reported separately and excluded from the denominator
        "lots_fully_correct": f"{sum(1 for r in rows if not r['wrong'])}/{sum(1 for r in rows if 'error' not in r)}",
        "wrong_fields": wrong_total, "wrong_fields_flagged_by_checker": caught_total,
        "rows": rows,
    }
    stamp = datetime.now().strftime("%Y%m%d-%H%M")
    out = Path("evidence") / f"E-voice_{stamp}.json"
    out.write_text(json.dumps(res, indent=2, ensure_ascii=False, default=str))
    print(json.dumps({k: v for k, v in res.items() if k not in ("rows", "protocol")}, indent=2, ensure_ascii=False))
    print("saved", out)


if __name__ == "__main__":
    main()
