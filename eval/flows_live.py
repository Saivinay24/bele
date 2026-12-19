"""The four Cafe flows end to end on the real app with live models: Lyzr agents (BELE_LYZR=1) or Gemini only.

    PYTHONPATH=src:tests .venv/bin/python eval/flows_live.py --label lyzr     # Lyzr agents for every flow step
    PYTHONPATH=src:tests .venv/bin/python eval/flows_live.py --label gemini   # the same, Gemini only

Seeds lots in different states on a fresh temp database (one waiting on the farmer for 10 hours, one handed back to
the Cafe by a no, one stored with a loan, one fresh), runs a ring scan, then morning-run, sell-or-hold, recovery and
ring-note. Writes evidence/FLOWS_<label>_<time>.json with every step's model, seconds and refusals. Keys from .env.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for line in (ROOT / ".env").read_text().splitlines():
    if "=" in line and not line.startswith("#"):
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip().strip("'\""))
label = sys.argv[sys.argv.index("--label") + 1] if "--label" in sys.argv else "lyzr"
os.environ["BELE_LYZR"] = "1" if label == "lyzr" else "0"

from fastapi.testclient import TestClient  # noqa: E402

from bele.adapters.simulated import PriceBook  # noqa: E402
from bele.api.app import create_app  # noqa: E402
from bele.wiring import DEMO_PRICES  # noqa: E402
from test_api import FLAT, Bele, consent, listing, to_options  # noqa: E402


def main() -> None:
    db = Path(tempfile.mkdtemp()) / "flows.db"
    app = create_app(f"sqlite:///{db}", price_book=PriceBook(DEMO_PRICES, {"maize": "test"}), ranges=FLAT,
                     voice_enabled=True, demo=True)
    out: dict = {"label": label, "runs": {}}
    with TestClient(app) as c:
        b = Bele(c)
        waiting = b.create(listing(quantity_qtl=20), phone="9811100001")
        to_options(b, waiting["case_id"])
        stored = b.create(listing(quantity_qtl=35, home_mandi="Davangere"), phone="9811100002")
        to_options(b, stored["case_id"])
        b.reply(stored["case_id"], {"intent": "store"})
        b.reply(stored["case_id"], {"intent": "yes"})
        c.post(f"/api/cases/{stored['case_id']}/operator/cosign", headers=b.op)
        b.reply(stored["case_id"], {"intent": "yes"})
        fresh = b.create(listing(quantity_qtl=12), phone="9811100003")
        consent(b, fresh["case_id"])
        b.advance(60 * 10)
        c.post("/api/operator/ring-flags/scan", headers=b.op)
        if not c.get("/api/operator/ring-flags", headers=b.op).json()["flags"]:
            # a few lots cannot make a ring pattern, so one flag is written here, labelled as seeded for this check
            from sqlalchemy import text
            with app.state.agent.store.engine.begin() as cx:
                cx.execute(text("INSERT INTO ring_flags (flag_key, pattern, buyers, lots, evidence, rule, raised_at, "
                                "status) VALUES ('seeded-live-check', 'fixed_step_winner', :b, :l, :e, :r, :t, 'open')"),
                           {"b": json.dumps([{"buyer_id": "BSEED1", "name": "Sri Lakshmi Traders"}]),
                            "l": json.dumps(["P-101", "P-102", "P-103"]),
                            "e": json.dumps({"wins": 3, "step_rupees": 5, "seeded_for_live_check": True}),
                            "r": "seeded", "t": datetime.now().isoformat()})
        states = {k: b.get(v["case_id"]).json()["state"] for k, v in
                  (("waiting", waiting), ("stored", stored), ("fresh", fresh))}
        out["seeded"] = states
        print("seeded:", states, " ai:", c.get("/api/ai/status").json().get("lyzr", "gemini only"))
        calls = [("morning_run", "/api/flows/morning-run"), ("sell_or_hold", "/api/flows/sell-or-hold"),
                 ("recovery", f"/api/flows/recovery/{waiting['case_id']}")]
        flags = c.get("/api/operator/ring-flags", headers=b.op).json()["flags"]
        if flags:
            calls.append(("ring_note", f"/api/flows/ring-note/{flags[0]['id']}"))
        for name, path in calls:
            t0 = time.monotonic()
            r = c.post(path, headers=b.op)
            body = r.json()
            body["wall_seconds"] = round(time.monotonic() - t0, 2)
            out["runs"][name] = body
            print(f"\n== {name}  HTTP {r.status_code}  {body['wall_seconds']}s")
            for s in body.get("steps", []):
                print(f"  {s['by']:24} {s['seconds']:5}s  {s['step']}" + (f"\n      refused: {s['refused']}" if s["refused"] else "")
                      + (f"\n      fell back: {s['fell_back']}" if s["fell_back"] else ""))
            for p in body.get("proposals", []):
                print("   ->", json.dumps({k: v for k, v in p.items() if k != "case_id"}, ensure_ascii=False)[:400])
            if body.get("headline"):
                print("   headline:", body["headline"])
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    path = ROOT / "evidence" / f"FLOWS_{label}_{stamp}.json"
    path.write_text(json.dumps(out, ensure_ascii=False, indent=1))
    print("\nevidence:", path.relative_to(ROOT))


if __name__ == "__main__":
    main()
