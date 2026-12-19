"""Weekly maize arrivals 2008 to today: CEDA up to 2020, Agmarknet 2.0 (hand-downloaded) from 2021.

    PYTHONPATH=src .venv/bin/python scripts/build_arrivals.py

Rules: docs/FORECAST_PLAN_2026-12-19.md, "Phase 2c rules" 1 to 3. Inputs:
  data/national/agmarknet_manual/*.csv   Agmarknet 2.0 "Daily Arrival Report", 5 states, every market, 2021 on
  data/national/ceda_pages/              CEDA cache (scripts/fetch_ceda_arrivals.py)
Writes data/national/maize/arrivals_weekly.csv (series, week, tonnes) and ARRIVALS_SOURCE.json.
Series: district_567 (Davanagere), district_568 (Shimoga), district_565 (Bellary incl. Vijayanagara), state_29/27/23/28/33,
national5 (sum of those five states).
"""

from __future__ import annotations

import glob
import json
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
MANUAL = ROOT / "data" / "national" / "agmarknet_manual"
CEDA = ROOT / "data" / "national" / "ceda_pages"
OUT = ROOT / "data" / "national" / "maize"
JOIN = pd.Timestamp("2021-01-01")
STATE_ID = {"Karnataka": 29, "Maharashtra": 27, "Madhya Pradesh": 23, "Andhra Pradesh": 28, "Tamil Nadu": 33}
DISTRICTS = {567: ("Davangere",), 568: ("Shivamogga",), 565: ("Bellary", "Vijayanagara")}
CAP_X, CAP_MIN_T, CAP_MIN_DAYS = 15.0, 500.0, 60


def manual() -> tuple[pd.DataFrame, dict]:
    files = sorted(glob.glob(str(MANUAL / "*.csv")))
    d = pd.concat([pd.read_csv(f, skiprows=1, dtype=str) for f in files], ignore_index=True)
    d = d[d["Commodity"].eq("Maize") & d["Arrival Unit"].eq("Metric Tonnes")]
    d = d.assign(date=pd.to_datetime(d["Arrival Date"], dayfirst=True),
                 t=pd.to_numeric(d["Arrival Quantity"].str.replace(",", ""), errors="coerce")).dropna(subset=["t"])
    d = d.drop_duplicates(["State/UT", "District", "Market", "date"]).sort_values(["Market", "date"])
    capped, capped_t = 0, 0.0
    parts = []
    for _, g in d.groupby(["State/UT", "Market"], sort=False):
        g = g.set_index("date").sort_index()
        # 95th percentile of the market's own previous 365 days (closed="left": today excluded), only with >= 60 days
        p95 = g.t.rolling("365D", closed="left").quantile(0.95)
        n = g.t.rolling("365D", closed="left").count()
        cap = (p95 * CAP_X).where(n >= CAP_MIN_DAYS)
        slip = (g.t > cap) & (g.t > CAP_MIN_T)
        capped += int(slip.sum())
        capped_t += float((g.t - cap)[slip].sum())
        g.loc[slip, "t"] = cap[slip]
        parts.append(g.reset_index())
    d = pd.concat(parts, ignore_index=True)
    info = {"files": [Path(f).name for f in files], "rows": int(len(d)), "first_day": str(d.date.min().date()),
            "last_day": str(d.date.max().date()), "slip_days_capped": capped, "slip_tonnes_removed": round(capped_t),
            "tonnes_after_cap": round(float(d.t.sum()))}
    return d, info


def ceda(state: int, district: int | None) -> pd.Series:
    rows = []
    for f in sorted(glob.glob(str(CEDA / f"quantities_{state}_{district or 0}_*.json"))):
        rows += json.loads(Path(f).read_text())
    x = pd.DataFrame(rows)
    s = pd.Series(pd.to_numeric(x.qty, errors="coerce").to_numpy(), index=pd.to_datetime(x.t)).sort_index()
    return s[~s.index.duplicated()].dropna()


def weekly(s: pd.Series) -> pd.Series:
    return s.resample("W").sum(min_count=1)


def main() -> None:
    d, info = manual()
    series = {}
    for sid, names in DISTRICTS.items():
        agm = d[d["State/UT"].eq("Karnataka") & d.District.isin(names)].groupby("date").t.sum()
        series[f"district_{sid}"] = (ceda(29, sid), agm)
    for name, sid in STATE_ID.items():
        series[f"state_{sid}"] = (ceda(sid, None), d[d["State/UT"].eq(name)].groupby("date").t.sum())
    rows = []
    joined = {}
    for k, (c, a) in series.items():
        s = pd.concat([c[c.index < JOIN], a[a.index >= JOIN]]).sort_index()
        joined[k] = weekly(s)
    joined["national5"] = pd.concat([joined[f"state_{i}"] for i in STATE_ID.values()], axis=1, sort=True).sum(axis=1, min_count=1)
    for k, s in joined.items():
        rows.append(pd.DataFrame({"series": k, "week": s.index, "tonnes": s.to_numpy()}))
    out = pd.concat(rows, ignore_index=True).dropna()
    out.to_csv(OUT / "arrivals_weekly.csv", index=False, float_format="%.1f")
    (OUT / "ARRIVALS_SOURCE.json").write_text(json.dumps({
        "what": "weekly maize arrivals (tonnes), 3 cluster districts, 5 states, and their sum",
        "up_to_2020": "CEDA, Ashoka University (agmarknet.ceda.ashoka.edu.in), scripts/fetch_ceda_arrivals.py",
        "from_2021": "Agmarknet 2.0 Daily Arrival Report (agmarknet.gov.in), downloaded by hand behind its CAPTCHA",
        "rules": "docs/FORECAST_PLAN_2026-12-19.md, Phase 2c rules 1 to 3", "agmarknet": info,
        "built_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "last_week": str(out.week.max().date())}, indent=1))
    print(json.dumps(info, indent=1))
    print(out.groupby("series").week.agg(["min", "max", "count"]))


if __name__ == "__main__":
    main()
