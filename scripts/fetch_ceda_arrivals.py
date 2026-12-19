"""Maize arrivals (tonnes) and prices after 2017, from CEDA Ashoka's open Agmarknet mirror (agmarknet.ceda.ashoka.edu.in).

    PYTHONPATH=src .venv/bin/python scripts/fetch_ceda_arrivals.py

data.gov.in carries no arrival tonnes, and arrivals are the best short-term supply signal
(docs/FORECAST_PLAN_2026-12-19.md). CEDA serves Agmarknet aggregated per Census 2011 district and per state, daily:
POST /api/quantities and /api/prices with {state_id, commodity_id, district_id, calculation_type: "d", start, end}.
This is the same JSON the site's own charts read; no key. Asked one year at a time, a short pause between calls.
Raw answers are cached under data/national/ceda_pages (gitignored). Writes data/national/maize/ceda_daily.csv:
level (district|state), state, district, date, arrivals_t, modal, min, max.
"""

from __future__ import annotations

import json
import time
from datetime import date, datetime, timezone
from pathlib import Path

import httpx
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
BASE = "https://agmarknet.ceda.ashoka.edu.in/api/"
CACHE = ROOT / "data" / "national" / "ceda_pages"
OUT = ROOT / "data" / "national" / "maize"
MAIZE = 4
KARNATAKA = 29
# the districts of the 18 yards (bele.forecast.live.YARDS), Census 2011 ids as CEDA lists them
DISTRICTS = {567: "Davanagere", 568: "Shimoga", 564: "Haveri", 566: "Chitradurga", 565: "Bellary", 561: "Gadag",
             562: "Dharwad", 572: "Bangalore", 577: "Mysore"}
# the big maize states, for state totals (Census 2011 state ids)
STATES = {29: "Karnataka", 36: "Telangana", 28: "Andhra Pradesh", 27: "Maharashtra", 23: "Madhya Pradesh",
          10: "Bihar", 8: "Rajasthan", 33: "Tamil Nadu", 24: "Gujarat", 9: "Uttar Pradesh"}
FIRST_YEAR = 2008
HEADERS = {"User-Agent": "mandi-price-reader/1.0", "Content-Type": "application/json"}


def ask(kind: str, state: int, district: int | None, year: int) -> list[dict]:
    f = CACHE / f"{kind}_{state}_{district or 0}_{year}.json"
    this_year = year == date.today().year
    if f.is_file() and not this_year:
        return json.loads(f.read_text())
    body = {"state_id": state, "commodity_id": MAIZE, "district_id": district, "calculation_type": "d",
            "start_date": f"{year}-01-01", "end_date": min(date(year, 12, 31), date.today()).isoformat()}
    for attempt in range(6):
        try:
            r = httpx.post(BASE + kind, json=body, headers=HEADERS, timeout=60)
            r.raise_for_status()
            data = r.json().get("data") or []
            f.write_text(json.dumps(data))
            time.sleep(0.4)
            return data
        except (httpx.HTTPError, ValueError) as e:
            print(f"  retry {attempt + 1} {kind} {state}/{district} {year}: {type(e).__name__}", flush=True)
            time.sleep(2 + 3 * attempt)
    raise SystemExit(f"gave up on {kind} {state}/{district} {year}; run again to resume")


def frame(level: str, state: int, district: int | None) -> pd.DataFrame:
    q, p = [], []
    for y in range(FIRST_YEAR, date.today().year + 1):
        q += ask("quantities", state, district, y)
        p += ask("prices", state, district, y)
    qd = pd.DataFrame(q)[["t", "qty"]] if q else pd.DataFrame(columns=["t", "qty"])
    pd_ = pd.DataFrame(p)[["t", "p_modal", "p_min", "p_max"]] if p else pd.DataFrame(columns=["t", "p_modal", "p_min", "p_max"])
    m = qd.merge(pd_, on="t", how="outer").rename(columns={"t": "date", "qty": "arrivals_t", "p_modal": "modal", "p_min": "min", "p_max": "max"})
    m.insert(0, "district", DISTRICTS.get(district, "") if district else "")
    m.insert(0, "state", STATES.get(state, str(state)))
    m.insert(0, "level", level)
    return m


def main() -> None:
    CACHE.mkdir(parents=True, exist_ok=True)
    OUT.mkdir(parents=True, exist_ok=True)
    parts = []
    for d, name in DISTRICTS.items():
        parts.append(frame("district", KARNATAKA, d))
        print(f"{name}: {len(parts[-1])} days", flush=True)
    for s, name in STATES.items():
        parts.append(frame("state", s, None))
        print(f"{name} (state): {len(parts[-1])} days", flush=True)
    df = pd.concat(parts, ignore_index=True)
    df["date"] = pd.to_datetime(df["date"])
    df = df.sort_values(["level", "state", "district", "date"])
    df.to_csv(OUT / "ceda_daily.csv", index=False, float_format="%.1f")
    (OUT / "CEDA_SOURCE.json").write_text(json.dumps({
        "what": "Agmarknet maize arrivals (tonnes) and prices, daily, per Census 2011 district (Karnataka yards' districts) and per state",
        "source": "CEDA, Ashoka University: agmarknet.ceda.ashoka.edu.in (the JSON its own charts read)",
        "underlying": "Agmarknet, Directorate of Marketing and Inspection", "fetched_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "rows": int(len(df)), "first_day": str(df.date.min().date()), "last_day": str(df.date.max().date()),
        "districts": list(DISTRICTS.values()), "states": list(STATES.values())}, indent=1))
    print(f"wrote {len(df)} rows")


if __name__ == "__main__":
    main()
