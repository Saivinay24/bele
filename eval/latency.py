"""p50/p95 of the farmer-facing API on the real target (local server with Chronos-2 on Apple MPS).
Each run: create lot -> consent -> close bids (runs ranking + Chronos ranges + recommendation) -> choose -> payout.
Usage: uv run python eval/latency.py [base_url] [runs]"""
import json
import statistics
import sys
import time
from datetime import datetime
from pathlib import Path

import httpx

base = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000"
runs = int(sys.argv[2]) if len(sys.argv) > 2 else 20
c = httpx.Client(base_url=base, timeout=60)
t: dict[str, list[float]] = {}


def timed(name, fn):
    t0 = time.perf_counter()
    r = fn()
    t.setdefault(name, []).append((time.perf_counter() - t0) * 1000)
    r.raise_for_status()
    return r.json()


lot = {"farmer_id": "F-lat", "lot": {"crop": "maize", "quantity_qtl": 20, "home_mandi": "Davangere", "village_cluster": "X"},
       "dues": {"trader_id": "T01", "trader_name": "Manjunath", "principal_rupees": 15000, "rate_pa": 0.24, "days_outstanding": 120}}
for _ in range(runs):
    v = timed("create_lot", lambda: c.post("/api/cases", json=lot))
    cid = v["case_id"]
    timed("consent_yes", lambda: c.post(f"/api/cases/{cid}/reply", json={"intent": "yes"}))
    # the step that ranks bids, runs the trader's last look and reads ranges executes inside this call
    # (it advances every open lot); ranges are cached per (crop, mandi), see chronos_cold below for inference
    timed("close_bids_and_rank (all open lots)", lambda: c.post("/api/demo/advance", json={"minutes": 250}))
    v = c.get(f"/api/cases/{cid}").json()
    if v["state"] == "match_window":
        c.post("/api/demo/advance", json={"minutes": 130}).raise_for_status()
    timed("choose_option", lambda: c.post(f"/api/cases/{cid}/reply", json={"intent": "choose_option", "option": 1}))
    timed("read_case (2 s poll)", lambda: c.get(f"/api/cases/{cid}"))


def q(xs, p):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(round(p * (len(xs) - 1))))]


# Chronos-2 inference on this machine, in process: model load, then one uncached call per mandi
from bele.forecast.data import load  # noqa: E402
from bele.forecast.service import ChronosRanges  # noqa: E402
from bele.geo import MANDIS  # noqa: E402

t0 = time.perf_counter()
cr = ChronosRanges({"maize": load(Path("data/raw/maize"), "maize")}, Path("evidence"))
cr.ranges("maize", "Davangere")
t["chronos_load_plus_first_call"] = [(time.perf_counter() - t0) * 1000]
for m in [m for m in MANDIS if m != "Davangere"]:
    t0 = time.perf_counter()
    cr.ranges("maize", m)
    t.setdefault("chronos_cold_call_per_mandi", []).append((time.perf_counter() - t0) * 1000)

res = {"protocol": __doc__.strip(), "base": base, "runs": runs, "machine": "MacBook Air M4 16GB, torch MPS",
       "ms": {k: {"p50": round(statistics.median(v), 1), "p95": round(q(v, 0.95), 1), "n": len(v)} for k, v in t.items()}}
out = Path("evidence") / f"P-latency_{datetime.now():%Y%m%d-%H%M%S}.json"
out.write_text(json.dumps(res, indent=2))
print(json.dumps(res["ms"], indent=2)); print("saved", out)
