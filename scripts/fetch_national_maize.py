"""All-India maize prices from data.gov.in, for the forecast's outside-Karnataka inputs (docs/FORECAST_PLAN_2026-12-19.md).

    set -a; . ./.env; set +a; PYTHONPATH=src .venv/bin/python scripts/fetch_national_maize.py

Reads the resource "Variety-wise Daily Market Prices Data of Commodity" (bele.forecast.live.HISTORY_RESOURCE) with only
the commodity filter, 1,000 rows a call, pages in parallel. Needs a personal key (the sample key's 10 rows a call
would take 160,000 calls). Raw pages are cached under data/national/pages (gitignored) so a stopped run resumes.
Writes:
  data/national/maize/daily.csv.gz   every row: date, state, district, market, variety, modal/min/max (gitignored)
  data/national/maize/weekly_state.csv   weekly median modal price and reporting markets per state (committed)
  data/national/maize/SOURCE.json
"""

from __future__ import annotations

import gzip
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from bele.forecast import live as L

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "national" / "maize"
PAGES = ROOT / "data" / "national" / "pages"
LIMIT = 1000
WORKERS = 8


def page(offset: int, key: str) -> list[dict]:
    f = PAGES / f"p_{offset:08d}.json"
    if f.is_file():
        return json.loads(f.read_text())
    for attempt in range(8):
        try:
            d = L.get_page(L.HISTORY_RESOURCE, {"limit": str(LIMIT), "offset": str(offset),
                                                "filters[Commodity]": "Maize"}, key, 30.0)
            recs = d.get("records") or []
            f.write_text(json.dumps(recs))
            return recs
        except RuntimeError as e:
            print(f"  retry {attempt + 1} at {offset}: {e}", flush=True)
            time.sleep(2 + 2 * attempt)
    raise SystemExit(f"gave up at offset {offset}; run again to resume")


def main() -> None:
    key, kind = L.api_key()
    if key == L.SAMPLE_KEY:
        raise SystemExit("needs a personal DATA_GOV_IN_API_KEY")
    PAGES.mkdir(parents=True, exist_ok=True)
    OUT.mkdir(parents=True, exist_ok=True)
    total = int(L.get_page(L.HISTORY_RESOURCE, {"limit": "1", "filters[Commodity]": "Maize"}, key, 30.0).get("total") or 0)
    offsets = list(range(0, total, LIMIT))
    print(f"{total} rows, {len(offsets)} pages", flush=True)
    rows: list[dict] = []
    done = 0
    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        for recs in pool.map(lambda o: page(o, key), offsets):
            rows += recs
            done += 1
            if done % 100 == 0:
                print(f"  {done}/{len(offsets)} pages", flush=True)
    df = pd.DataFrame(rows)
    df = df.rename(columns={"Arrival_Date": "date", "State": "state", "District": "district", "Market": "market",
                            "Variety": "variety", "Modal_Price": "modal", "Min_Price": "min", "Max_Price": "max"})
    df["date"] = pd.to_datetime(df["date"], dayfirst=True, errors="coerce")
    for c in ("modal", "min", "max"):
        df[c] = pd.to_numeric(df[c], errors="coerce")
    df = df.dropna(subset=["date", "modal"]).drop_duplicates(["date", "state", "market", "variety", "Grade", "modal"])
    df = df[(df.modal > 300) & (df.modal < 10000)]  # Rs/qtl; outside this is a unit slip (per kg or per tonne)
    keep = ["date", "state", "district", "market", "variety", "modal", "min", "max"]
    with gzip.open(OUT / "daily.csv.gz", "wt") as fh:
        df[keep].sort_values(["date", "state", "market"]).to_csv(fh, index=False)
    w = df.assign(week=df.date.dt.to_period("W-SAT").dt.start_time).groupby(["week", "state"]).agg(
        modal_median=("modal", "median"), markets=("market", "nunique"), rows=("modal", "size")).reset_index()
    w.to_csv(OUT / "weekly_state.csv", index=False)
    (OUT / "SOURCE.json").write_text(json.dumps({
        "what": "Agmarknet maize prices, all India, every row data.gov.in serves for the commodity",
        "resource": L.HISTORY_RESOURCE, "resource_page": L.HISTORY_PAGE, "publisher": L.PUBLISHER, "licence": L.LICENCE,
        "fetched_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"), "key": kind,
        "rows_served": total, "rows_kept": int(len(df)), "first_day": str(df.date.min().date()), "last_day": str(df.date.max().date()),
        "states": int(df.state.nunique()), "dropped": "duplicates; modal outside Rs 300 to 10,000 a quintal"}, indent=1))
    print(f"kept {len(df)} rows, {df.state.nunique()} states, {df.date.min().date()} to {df.date.max().date()}", file=sys.stderr)


if __name__ == "__main__":
    main()
