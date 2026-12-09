"""t7: numbers on the 'measured' panel (/api/evidence, rendered by the UI) and in README match the evidence files,
and the words used for them match what the evidence actually measured."""
import glob
import re
from common import *

EV = APP_ROOT / "evidence"
api = c.get("/api/evidence").json()
readme = (APP_ROOT / "README.md").read_text()
fc = json.loads((EV / "R-forecast_maize_20261208-0951.json").read_text())
ww = json.loads((EV / "R-where-when_maize_20261208-0951.json").read_text())

# panel == file
check("panel forecast block == file", api["forecast"]["by_horizon_weeks"] == fc["by_horizon_weeks"])
for k in ("mean_gain_per_qtl", "median_gain_per_qtl", "mean_gain_per_lot", "share_weeks_better_elsewhere", "farmer_weeks"):
    check(f"panel where.{k} == file", api["where"][k] == ww["where"][k], f"{api['where'][k]} vs {ww['where'][k]}")

# README == file
cov = [round(fc["by_horizon_weeks"][h]["coverage_calibrated"] * 100, 1) for h in ("1", "2", "4", "8")]
raw = [round(fc["by_horizon_weeks"][h]["coverage_raw"] * 100, 1) for h in ("1", "2", "4", "8")]
check("README calibrated coverage == file", "84.7 / 82.0 / 81.1 / 82.9" in readme and cov == [84.7, 82.0, 81.1, 82.9], str(cov))
check("README raw coverage == file", "79.6 / 78.3 / 76.7 / 76.5" in readme and raw == [79.6, 78.3, 76.7, 76.5], str(raw))
m1 = fc["by_horizon_weeks"]["1"]
check("README 'Chronos-2 ties persistence up to 4 weeks' holds at 1 week",
      m1["mape_chronos"] <= m1["mape_persistence"] * 1.01,
      f"1wk MAPE chronos {m1['mape_chronos']} vs persistence {m1['mape_persistence']} (persistence better by {round((m1['mape_chronos']/m1['mape_persistence']-1)*100,1)}%); README cites only the 4-week pair")
check("README says 9 markets for the WHERE replay; where file covers how many homes",
      len(ww["where"]["by_home"]) == 9, f"where replay homes={len(ww['where']['by_home'])}: {list(ww['where']['by_home'])}; 9 is the forecast market count")

# harness aggregate
files = sorted(glob.glob(str(EV / "H-agent_seed*_20261208-1019*.json")))
recs = [json.loads(open(f).read()) for f in files]
main = [r for f, r in zip(files, recs) if r["failure_probability_each"] > 0 and not f.endswith("101921.json")]
att = sum(r["approval_attacks"] for r in main); ref = sum(r["approval_attacks_refused"] for r in main)
fails = sum(sum(r["failures_injected_and_recovered"].values()) for r in main)
check("README 445/445 == sum of 5 seeds", (att, ref) == (445, 445), f"{ref}/{att} over seeds {[r['seed'] for r in main]}")
check("README 94 failures recovered == sum", fails == 94, str(fails))
mix = {}
for r in main:
    for k, v in r["attack_mix"].items():
        mix[k] = mix.get(k, 0) + v
check("'replayed approvals refused' claim: replay attacks actually in the harness mix", mix.get("replay", 0) > 0 or mix.get("replayed", 0) > 0,
      f"attack_mix totals {mix}: no replay attacks were run, yet README + panel say 'forged, replayed'")
check("panel agent number == README agent number", api["agent"]["approval_attacks"] == att,
      f"panel shows {api['agent']['approval_refused'] if 'approval_refused' in api['agent'] else api['agent']['approval_attacks_refused']}/{api['agent']['approval_attacks']} (one seed), README 445/445")
check("harness attacks go through the HTTP API (where identity is checked)", False,
      "attack_mix = wrong_amount/other_case/expired/operator_only, all in-process; t2 shows any HTTP client can approve as the farmer, so 445/445 does not cover the real attack surface")

# where caveat
check("WHERE number is Bele's ranking on real bids (not modal-price oracle)", "stand in for bids" not in ww["where"].get("caveat", ""),
      "file caveat: modal mandi prices stand in for bids; it is the ex-post best of 3 to 7 modal prices net of transport, panel words it as 'by ranking take-home'")

# voice framing
v = api["voice"]
check("voice panel shows partial status", v["errors"] == 21 and v["lots_fully_correct"] == "7/9")

# tests count
t = (EV / "T-all_20261208-1024.txt").read_text()
check("README '46 passing' == test log", "46 passed" in t)

# latency
lat = json.loads((EV / "P-latency_20261208-102536.json").read_text())["ms"]
mx = max(v["p95"] for k, v in lat.items() if not k.startswith("chronos"))
check("README 'API steps p95 <= 35 ms' == file", mx <= 35, str(mx))

# live latency spot check against the running server
import time as _t
ts = []
for i in range(10):
    t0 = _t.perf_counter(); cid = new_case(f"t7-lat{i}").json()["case_id"]; ts.append((_t.perf_counter() - t0) * 1000)
ts.sort()
check("live create_lot p95 < 35 ms", ts[int(0.95 * len(ts)) - 1] < 35, f"{[round(x,1) for x in ts]}")

sys.exit(dump("t7_evidence"))
