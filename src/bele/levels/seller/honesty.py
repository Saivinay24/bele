"""The agent honesty score (GET /api/honesty): only figures that exist, each with its n and its source. No blend.

Two questions, each answered from every source that has data, side by side:

1. How often did the forecast range hold?
   - the evidence file of record (held-out backtest, 2015 to 2017, 549 forecasts per horizon): calibrated coverage;
   - this database: every range Bele read to a farmer is counted; a range "passed" once its horizon is over, and it
     can only be scored against a market price observed after it. The prototype's prices end where the data ends
     (the forecast's own as_of), so no range here has an observed outcome yet: held is null and n is 0, said so.
2. How often was the recommendation beaten?
   - this database's closed sales (paid): on how many did the farmer's own trader's quote leave him more than the
     offer Bele put first (both as take-home at his home mandi, the quote_gap_logged event)? n = paid lots where he
     said a quote;
   - the where-and-when replay of record: how often selling at home beat the market Bele pointed to, and what
     storing 8 weeks would have done against its sell-now calls;
   - the agent harness of record: its lots carry no trader quote, so there is nothing to beat the offer with: n = 0.
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any

from bele.agent.case import State
from bele.levels.seller import params as P


def _load(folder: Path, name: str) -> dict | None:
    p = folder / name
    return json.loads(p.read_text()) if p.is_file() else None


def harness_of_record(folder: Path) -> tuple[list[str], list[dict]]:
    """The newest failure-injected run of each seed (a control run, failure probability 0, is not of record)."""
    per_seed: dict[str, list[Path]] = {}
    for p in sorted(folder.glob("H-agent_seed*_*.json")):
        per_seed.setdefault(p.name.split("_")[1], []).append(p)
    names, runs = [], []
    for _seed, paths in sorted(per_seed.items()):
        for p in reversed(paths):  # newest first
            d = json.loads(p.read_text())
            if d.get("failure_probability_each"):
                names.append(p.name)
                runs.append(d)
                break
    return names, runs


def forecast_of_record(folder: Path) -> dict[str, Any]:
    f = _load(folder, P.FORECAST_FILE_OF_RECORD)
    if f is None:
        return {"file": f"evidence/{P.FORECAST_FILE_OF_RECORD}", "found": False, "n": 0}
    rows = [{"horizon_weeks": int(h), "held": x["coverage_calibrated"], "n": x["n"],
             "raw_model_held": x["coverage_raw"]} for h, x in sorted(f["by_horizon_weeks"].items(), key=lambda kv: int(kv[0]))]
    return {"file": f"evidence/{P.FORECAST_FILE_OF_RECORD}", "found": True, "target": P.FORECAST_TARGET,
            "test_period": "held-out origins 2015 to 2017 (never used to set anything)",
            "markets": f["data"]["markets"], "by_horizon": rows}


def build(agent: Any, folder: Path, now: datetime) -> dict[str, Any]:
    views = agent.all_views()
    made, passed = 0, 0
    for v in views:
        for e in v.events:
            if e.type != "options_presented":
                continue
            rec = e.data.get("recommendation") or {}
            for r in rec.get("ranges") or []:
                made += 1
                if (now - e.at).days >= r["horizon_days"]:
                    passed += 1
    paid = [v for v in views if v.state is State.PAID]
    gaps = []
    for v in paid:
        g = next((e.data for e in reversed(v.events) if e.type == "quote_gap_logged"), None)
        if g is not None:
            gaps.append(g)
    beaten = sum(1 for g in gaps if g["gap_per_qtl"] < 0)
    ww = _load(folder, P.WHERE_WHEN_FILE_OF_RECORD)
    h_files, runs = harness_of_record(folder)
    where = None
    if ww:
        w60, held = ww["where_variants"]["within_60km"], ww["when"]["held_out_2015_2017"]
        where = {"file": f"evidence/{P.WHERE_WHEN_FILE_OF_RECORD}",
                 "where": {"n": w60["farmer_weeks"], "share_weeks_home_beat_the_recommended_market":
                           w60["share_weeks_worse_than_home"],
                           "what": "replay with yard prices standing in for bids, 60 km invite radius"},
                 "when": {"n": held["decisions"], "sell_now_calls": held["action_mix"].get("sell_now", 0),
                          "storing_8_weeks_vs_sell_now_per_qtl": held["always_store8_vs_sell_now_per_qtl"],
                          "what": ("mean rupees a quintal that storing 8 weeks would have made against each sell-now "
                                   "call, after rent, weight loss and interest; negative means selling now was right "
                                   "on average. A count of how many single calls storing beat is not in the file")}}
    return {
        "forecast_range_held": {
            "evidence_of_record": forecast_of_record(folder),
            "this_database": {"ranges_read_to_farmers": made, "ranges_past_their_horizon": passed,
                              "scored": 0, "held": None, "n": 0,
                              "why": ("a range is scored against a market price observed after it; the prototype's "
                                      "prices end at the forecast's own as_of date, so no range here has an outcome yet"),
                              "source": "this database's case files (options_presented)"},
        },
        "recommendation_beaten": {
            "this_database": {"closed_sales": len(paid), "n": len(gaps), "beaten_by_own_trader_quote": beaten,
                              "share": round(beaten / len(gaps), 3) if gaps else None,
                              "what": ("paid lots where the farmer said his own trader's quote; beaten when that quote "
                                       "left him more than the offer Bele put first, both as take-home at his home "
                                       "mandi. Bids in this prototype are simulated"),
                              "source": "this database's case files (quote_gap_logged on paid lots)"},
            "replay_of_record": where,
            "harness_of_record": {"files": [f"evidence/{n}" for n in h_files],
                                  "paid": sum(r.get("outcomes", {}).get("paid", 0) for r in runs),
                                  "n": 0, "beaten": None,
                                  "why": "the harness lots carry no trader quote, so no offer can be beaten by one"},
        },
        "note": "Every figure carries its n and its source. Nothing is blended into one score.",
    }
