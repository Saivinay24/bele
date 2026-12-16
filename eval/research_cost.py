"""R-research-cost: what one daily research run costs, measured on this machine.

One daily run = the snapshot day (the newest day of the cached Agmarknet snapshot) for maize over the 18 research
yards, after the six weeks before it are already in the store (so the own-last-price rule has history, as on any
ordinary day). The mirror file's in-process cache is cleared before each measured run, so the file read is counted,
as a once-a-day job would pay it. Repeated REPS times, each on a fresh in-memory store; the median is reported.

Measured: seconds (wall clock), http calls and network bytes (the data.gov.in source runs only with DATA_GOV_IN_KEY;
on this machine it has no key, so it is "not run" and its calls are 0, said in the file), disk bytes read, rows real,
estimated and missing, and language model tokens (the engine has no model call, so 0).

Cost per day: the run's seconds of one hour of the reference server (params.SERVER_PRICE_SOURCE, with its URL and
date). The reference size is assumed. No figure in this file is invented: every number is read from the run.

    uv run python eval/research_cost.py
"""

from __future__ import annotations

import json
import os
import platform
import statistics
import time
from datetime import datetime, timedelta
from pathlib import Path

from sqlalchemy import create_engine

from bele import constants as C
from bele.levels.research import build_sources
from bele.levels.research import params as P
from bele.levels.research.engine import MARKETS, run_daily, snapshot_day
from bele.levels.research.sources import _frame
from bele.levels.research.store import ResearchStore
from bele.market import ROOT

REPS = 5
NOW = datetime(2026, 12, 16, 9, 0)


def one(sources: list, day) -> dict:
    store = ResearchStore(create_engine("sqlite://"))
    d = day - timedelta(days=C.MARKET_WINDOW_DAYS + P.SEED_EXTRA_DAYS)
    t_seed = time.perf_counter()
    while d < day:  # warm-up history, not measured as the daily run
        run_daily(store, sources, d, ["maize"], NOW)
        d += timedelta(days=1)
    seed_s = time.perf_counter() - t_seed
    _frame.cache_clear()
    t0 = time.perf_counter()
    run = run_daily(store, sources, day, ["maize"], NOW)[0]
    wall = time.perf_counter() - t0
    return {"wall_seconds": round(wall, 4), "history_fill_seconds_not_counted": round(seed_s, 3), "run": run}


def main() -> None:
    sources = build_sources(ROOT)
    day = snapshot_day("maize", sources)
    if day is None or sources[0].status("maize") != "ok":
        raise SystemExit("not run: data/raw/maize is not there, so there is no snapshot to research")
    reps = [one(sources, day) for _ in range(REPS)]
    secs = [r["wall_seconds"] for r in reps]
    med = statistics.median(secs)
    run = reps[0]["run"]
    per_day_inr = med / 3600 * P.SERVER_PRICE_INR_PER_HOUR
    res = {
        "what": __doc__.strip(),
        "measured_at": datetime.now().isoformat(timespec="seconds"),
        "machine": {"platform": platform.platform(), "python": platform.python_version(),
                    "note": "a laptop, not the server: the server's own seconds were not measured"},
        "day": day.isoformat(), "crop": "maize", "yards": len(MARKETS), "reps": REPS,
        "seconds": {"median": med, "max": max(secs), "all": secs},
        "http_calls": run["http_calls"], "network_bytes": run["bytes"], "disk_bytes": run["disk_bytes"],
        "rows_real": run["rows_real"], "rows_estimated": run["rows_estimated"], "rows_missing": run["rows_missing"],
        "llm_tokens": run["llm_tokens"],
        "sources": run["sources"],
        "data_gov_in_key_present": bool(os.environ.get("DATA_GOV_IN_KEY")),
        "not_measured": ["a live data.gov.in fetch (no key on this machine): its calls and bytes are 0 here because it "
                         "did not run, not because it is free"],
        "server_price": {"inr_per_hour": P.SERVER_PRICE_INR_PER_HOUR, **P.SERVER_PRICE_SOURCE},
        "cost_per_day_inr": {"one_crop": round(per_day_inr, 6),
                             "all_crops_if_same_cost": round(per_day_inr * len(C.CROPS), 6),
                             "rule": "median seconds / 3600 x server INR per hour; per crop; shared by every user"},
        "detail": reps,
    }
    out = ROOT / "evidence" / f"R-research-cost_{datetime.now().strftime('%Y%m%d-%H%M%S')}.json"
    out.write_text(json.dumps(res, indent=1, default=str) + "\n")
    print(json.dumps({k: res[k] for k in ("day", "seconds", "http_calls", "network_bytes", "disk_bytes", "rows_real",
                                          "rows_estimated", "rows_missing", "llm_tokens", "cost_per_day_inr")},
                     indent=1))
    print("wrote", Path(out).relative_to(ROOT))


if __name__ == "__main__":
    main()
