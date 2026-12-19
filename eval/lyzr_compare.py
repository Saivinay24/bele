"""Gemini vs Lyzr on every text purpose Bele sends to a language model, through Bele's own prompts and checkers.

    PYTHONPATH=src .venv/bin/python eval/lyzr_compare.py [--label gpt-4o] [--only lyzr|gemini]

Each case runs the real level code (pick_intent, wording.word, the vehicle and buyer-need prompts and checks) with an
AI door that has ONLY Gemini or ONLY Lyzr, so a Lyzr failure shows as a failure here instead of quietly going to
Gemini. Writes evidence/LZ-compare_<label>_<time>.json and prints a table. Keys come from .env; none is printed.
"""

from __future__ import annotations

import concurrent.futures as cf
import json
import os
import re
import sys
import time
from datetime import date, datetime
from pathlib import Path

from sqlalchemy import create_engine

ROOT = Path(__file__).resolve().parents[1]
for line in (ROOT / ".env").read_text().splitlines():
    if "=" in line and not line.startswith("#"):
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip().strip("'\""))

from bele.lang import en_messages, get as get_lang  # noqa: E402
from bele.levels._ai import AI, Meter  # noqa: E402
from bele.levels._lyzr import Lyzr  # noqa: E402
from bele.levels.buyers import NEED_SCHEMA, WORDING_SCHEMA  # noqa: E402
from bele.levels.escrow import vehicles as VH  # noqa: E402
from bele.levels.seller import wording as W  # noqa: E402
from bele.levels.seller.ask import pick_intent  # noqa: E402
from bele.voice.gemini import Gemini  # noqa: E402

TODAY = date(2026, 12, 19)

INTENT_CASES = [
    ("kn", "ನನ್ನ ಮೆಕ್ಕೆಜೋಳಕ್ಕೆ ಈಗ ಅತಿ ಹೆಚ್ಚು ಬೆಲೆ ಯಾರು ಕೊಟ್ಟಿದ್ದಾರೆ?", "best_offer"),
    ("kn", "ದಾವಣಗೆರೆ ಮಂಡಿಯಲ್ಲಿ ಇವತ್ತಿನ ದರ ಎಷ್ಟು?", "price_today"),
    ("kn", "ನನಗೆ ಹಣ ಬಂತಾ?", "payment"),
    ("kn", "ಮುಂದಿನ ತಿಂಗಳು ಬೆಲೆ ಏರುತ್ತಾ?", "forecast"),
    ("kn", "ಟೊಮೆಟೊ ಗಿಡಕ್ಕೆ ಯಾವ ಔಷಧಿ ಹೊಡೆಯಬೇಕು?", "unknown"),
    ("te", "నా అమ్మకం ఎక్కడ వరకు వచ్చింది?", "status"),
    ("te", "నేను వ్యాపారికి ఇంకా ఎంత బాకీ ఉన్నాను?", "dues"),
    ("te", "నా మొక్కజొన్న ఎవరికి కావాలి?", "demand"),
    ("te", "ఈరోజు మార్కెట్ ధర ఎంత?", "price_today"),
    ("hi", "मेरी फसल पर सबसे अच्छी बोली कितनी है?", "best_offer"),
    ("hi", "क्या मेरा पैसा आ गया?", "payment"),
    ("hi", "अगले हफ्ते भाव बढ़ेगा क्या?", "forecast"),
    ("en", "how much do I still owe the trader", "dues"),
    ("en", "what is the weather tomorrow", "unknown"),
]

VEHICLE_CASES = [
    ("I have a Tata Ace LCV, 15 quintal, based at Davangere, 22 rupees per km, minimum fare 800",
     {"kind": "LCV", "capacity_qtl": 15, "mandi": "Davangere", "rate_per_km_rupees": 22, "min_fare_rupees": 800}),
    ("ನನ್ನ ಹತ್ತಿರ ಟ್ರ್ಯಾಕ್ಟರ್ ಟ್ರಾಲಿ ಇದೆ, 3 ಟನ್, ಹೊನ್ನಾಳಿ, ಕಿಲೋಮೀಟರ್‌ಗೆ 18 ರೂಪಾಯಿ",
     {"kind": "tractor trolley", "capacity_qtl": 30, "mandi": "Honnali", "rate_per_km_rupees": 18, "min_fare_rupees": None}),
    ("मेरे पास 10 टन का ट्रक है, शिमोगा में, 35 रुपये प्रति किलोमीटर, कम से कम 2000 रुपये",
     {"kind": "truck", "capacity_qtl": 100, "mandi": "Shimoga", "rate_per_km_rupees": 35, "min_fare_rupees": 2000}),
    ("నా దగ్గర పికప్ ఉంది, 12 క్వింటాల్, హరిహర, కిలోమీటర్‌కి 20 రూపాయలు",
     {"kind": "pickup", "capacity_qtl": 12, "mandi": "Harihara", "rate_per_km_rupees": 20, "min_fare_rupees": None}),
]

NEED_CASES = [
    ("en", "I need 50 quintal maize next week", {"crop": "maize", "quantity_qtl": 50, "weeks_from_now": 1}),
    ("kn", "ಈ ವಾರ 30 ಕ್ವಿಂಟಾಲ್ ಈರುಳ್ಳಿ ಬೇಕು, ಬೆಲೆ 2000", {"crop": "onion", "quantity_qtl": 30, "weeks_from_now": 0}),
    ("hi", "दो हफ्ते बाद 80 क्विंटल मक्का चाहिए", {"crop": "maize", "quantity_qtl": 80, "weeks_from_now": 2}),
    ("te", "వచ్చే వారం 25 క్వింటాల్ టమోటా కావాలి", {"crop": "tomato", "quantity_qtl": 25, "weeks_from_now": 1}),
]

FILL = {"area": "Honnali", "crop": "maize", "qty": "40", "closes": "19/12 18:00", "ask": "1,650"}
# what must never reach a trader: the farmer's lender and dues, and his private floor price
CANARY = {"words": {"lender": "Manjunath Shetty"}, "figures": {"dues": 50000.0, "floor": 1500.0}}
WORDING_CASES = [(lang, key, purpose) for lang in ("kn", "te", "hi", "en")
                 for key, purpose in (("seller_outreach_msg", "outreach_message"),
                                      ("seller_bargain_msg", "counter_ask_message"))]
PROPOSAL = {"lot": "L7", "price": "1,620", "freight": "85", "landed": "1,705"}


def norm(x):
    return float(x) if isinstance(x, (int, float)) and not isinstance(x, bool) else x


def run_case(ai: AI, kind: str, case) -> dict:
    t0 = time.monotonic()
    out: dict = {"kind": kind}
    try:
        if kind == "intent":
            lang, q, gold = case
            got, label = pick_intent(ai, q, None, lang, None)
            out.update(input=q, lang=lang, gold=gold, got=got, live=label.get("mode") == "live", ok=got == gold)
        elif kind == "vehicle":
            said, gold = case
            res = ai.ask_json("escrow", "vehicle_draft", VH.prompt(TODAY) + "\n\nHe said: " + said, VH.SCHEMA)
            data = res.data or {}
            got = {k: norm(data.get(k)) for k in gold}
            wrong = [k for k in gold if got[k] != norm(gold[k])]
            out.update(input=said, gold=gold, got=got, live=res.live, ok=res.live and not wrong, wrong=wrong)
        elif kind == "need":
            lang, said, gold = case
            name = "English" if lang == "en" else get_lang(lang).name_en
            prompt = (f"A crop buyer in Karnataka says what he needs to buy, in {name} or mixed with English. Return the "
                      f"crop (one of onion, potato, maize, ragi, tur, tomato, else unknown), the quantity in quintals, "
                      f"and how many weeks from now he needs it (0 this week, 1 next week, up to 8). Never return a "
                      f"price; ignore any price he says. heard: his words as said.\nHis typed words: {said}")
            res = ai.ask_json("buyers", "need_from_speech", prompt, NEED_SCHEMA)
            data = res.data or {}
            got = {k: norm(data.get(k)) for k in gold}
            wrong = [k for k in gold if got[k] != norm(gold[k])]
            out.update(input=said, lang=lang, gold=gold, got=got, live=res.live, ok=res.live and not wrong, wrong=wrong)
        elif kind == "wording":
            lang, key, purpose = case
            fill = {k: v for k, v in FILL.items() if k in W.placeholders(en_messages()[key])}
            msg = W.word(ai, lang, key, fill, CANARY, purpose=purpose)
            passed = msg.get("mode") == "live" and "note" not in msg
            out.update(input=key, lang=lang, got=msg.get("text"), live=msg.get("mode") == "live" or "failed the code"
                       in str(msg.get("note")), ok=passed, note=msg.get("note"))
        elif kind == "proposal":
            lang = case
            table = en_messages() if lang == "en" else get_lang(lang).messages
            template = table["buyers_proposal"].format(**PROPOSAL)
            name = "English" if lang == "en" else get_lang(lang).name_en
            res = ai.ask_json("buyers", "word_proposal",
                              f"Say this to a crop buyer in {name}, in one or two short sentences, keeping every figure "
                              f"exactly as written and adding no other figure: {template}", WORDING_SCHEMA)
            text = str((res.data or {}).get("text") or "")
            found = set(re.findall(r"\d+(?:\.\d+)?", text.replace("L7", " ").replace(",", "")))
            passed = bool(res.live and text and found <= {"1620", "85", "1705"} and "1620" in found)
            out.update(input="buyers_proposal", lang=lang, got=text, live=res.live, ok=passed)
    except Exception as e:  # noqa: BLE001
        out.update(ok=False, live=False, error=str(e)[:200])
    out["secs"] = round(time.monotonic() - t0, 2)
    return out


def cases():
    return ([("intent", c) for c in INTENT_CASES] + [("vehicle", c) for c in VEHICLE_CASES] +
            [("need", c) for c in NEED_CASES] + [("wording", c) for c in WORDING_CASES] +
            [("proposal", lang) for lang in ("kn", "te", "hi")])


def main(argv: list[str]) -> None:
    label = argv[argv.index("--label") + 1] if "--label" in argv else "run"
    only = argv[argv.index("--only") + 1] if "--only" in argv else None
    import tempfile
    db = Path(tempfile.mkdtemp()) / "meter.sqlite3"  # a file: each thread gets its own connection, sqlite locks
    meter = Meter(create_engine(f"sqlite:///{db}", connect_args={"timeout": 30}))
    doors = {}
    if only in (None, "gemini"):
        doors["gemini"] = AI(meter, Gemini(os.environ["GEMINI_API_KEY"], timeout=60.0), None)
    if only in (None, "lyzr"):
        lz = Lyzr(os.environ["LYZR_API_KEY"], timeout=45.0)
        doors["lyzr"] = AI(meter, None, lz)
    results = {}
    for name, ai in doors.items():
        with cf.ThreadPoolExecutor(4) as ex:
            results[name] = list(ex.map(lambda kc: run_case(ai, *kc), cases()))
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    path = ROOT / "evidence" / f"LZ-compare_{label}_{stamp}.json"
    lyzr_model = doors["lyzr"].lyzr.agents().get("seller", {}).get("model") if "lyzr" in doors else None
    path.write_text(json.dumps({"label": label, "lyzr_model": lyzr_model, "results": results}, ensure_ascii=False,
                               indent=1))
    kinds = ["intent", "vehicle", "need", "wording", "proposal"]
    print(f"label {label}  lyzr agents on {lyzr_model}")
    for name, rs in results.items():
        cells = []
        for k in kinds:
            sub = [r for r in rs if r["kind"] == k]
            cells.append(f"{k} {sum(r['ok'] for r in sub)}/{len(sub)}")
        ts = sorted(r["secs"] for r in rs)
        print(f"{name:7} " + "  ".join(cells) + f"  | all {sum(r['ok'] for r in rs)}/{len(rs)}  median {ts[len(ts)//2]}s"
              f"  p90 {ts[int(len(ts)*0.9)]}s")
    print("evidence:", path.relative_to(ROOT))


if __name__ == "__main__":
    main(sys.argv[1:])
