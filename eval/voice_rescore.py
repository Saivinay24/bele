"""Re-score saved model outputs from an E-voice file with the current scorer and checker, no API calls.
Same audio, same model answers; only scoring/checking code changes. Usage: uv run python eval/voice_rescore.py <file>"""
import json
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from voice_eval import CASES, score  # noqa: E402

from bele.voice.gemini import plausibility  # noqa: E402

src = Path(sys.argv[1])
d = json.loads(src.read_text())
rows = []
for r in d["rows"]:
    if "error" in r:
        rows.append(r)
        continue
    truth = CASES[r["i"]][1]
    unconfirmed = sorted(set(r["unconfirmed"]) | {f.name for f in plausibility(r["raw"])})
    rows.append({**r, "truth": truth, "unconfirmed": unconfirmed, **score(truth, r["raw"], unconfirmed)})
ok = [r for r in rows if "error" not in r]
per: dict[str, list[bool]] = {}
for r in ok:
    for k, v in r["fields"].items():
        per.setdefault(k, []).append(v)
res = {"rescored_from": src.name, "note": "scorer + plausibility check updated after reading this run; model outputs unchanged",
       "n": len(rows), "errors": len(rows) - len(ok), "completed": len(ok),
       "field_counts": {k: f"{sum(v)}/{len(v)}" for k, v in per.items()},
       "lots_fully_correct": f"{sum(1 for r in ok if not r['wrong'])}/{len(ok)}",
       "wrong_fields": sum(len(r["wrong"]) for r in ok),
       "wrong_fields_flagged_by_checker": sum(len(r["caught_by_checker"]) for r in ok),
       "misses": [{"i": r["i"], "wrong": r["wrong"], "caught": r["caught_by_checker"], "heard": r["raw"]["transcript"]} for r in ok if r["wrong"]],
       "rows": rows}
out = Path("evidence") / f"E-voice-rescore_{datetime.now():%Y%m%d-%H%M}.json"
out.write_text(json.dumps(res, indent=2, ensure_ascii=False))
print(json.dumps({k: v for k, v in res.items() if k != "rows"}, indent=2, ensure_ascii=False))
print("saved", out)
