"""Maize prices for the big neighbour states after CEDA ends (2025-10-30), from data.gov.in, one date per call.

    set -a; . ./.env; set +a; PYTHONPATH=src .venv/bin/python scripts/fetch_state_prices_recent.py

Same resource as the app's Karnataka prices (bele.forecast.live.HISTORY_RESOURCE), filtered by commodity, state and
Arrival_Date (the resource returns rows in no date order, so asking per date is the only way to get just the recent
part). Starts 2025-08-01, Mondays and Thursdays only, so three months overlap CEDA for a level check. Raw answers cached under
data/national/state_price_pages (gitignored). Writes data/national/maize/state_prices_datagovin.csv:
state, date, markets, modal_median, modal_mean.
"""

from __future__ import annotations

import json
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from pathlib import Path

import pandas as pd

from bele.forecast import live as L

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / "data" / "national" / "state_price_pages"
OUT = ROOT / "data" / "national" / "maize" / "state_prices_datagovin.csv"
STATES = ("Maharashtra", "Madhya Pradesh", "Andhra Pradesh")
START = date(2025, 8, 1)
WEEKDAYS = (0, 3)  # Mondays and Thursdays: two market days a week is enough for a weekly price, and 3.5x fewer calls


def day(state: str, d: date, key: str) -> list[dict]:
    f = CACHE / f"{state.replace(' ', '_')}_{d.isoformat()}.json"
    if f.is_file() and d < date.today() - timedelta(days=7):
        return json.loads(f.read_text())
    recs: list[dict] = []
    for attempt in range(6):
        try:
            off = 0
            while True:
                r = L.get_page(L.HISTORY_RESOURCE, {"limit": "1000", "offset": str(off), "filters[Commodity]": "Maize",
                                                    "filters[State]": state, "filters[Arrival_Date]": d.strftime("%d/%m/%Y")}, key, 30.0)
                page = r.get("records") or []
                recs += page
                if len(page) < 1000:
                    break
                off += 1000
            f.write_text(json.dumps(recs))
            return recs
        except RuntimeError as e:
            recs = []
            print(f"  retry {attempt + 1} {state} {d}: {e}", flush=True)
            time.sleep(2 + 2 * attempt)
    raise SystemExit(f"gave up on {state} {d}; run again to resume")


def main() -> None:
    key, _ = L.api_key()
    if key == L.SAMPLE_KEY:
        raise SystemExit("needs a personal DATA_GOV_IN_API_KEY")
    CACHE.mkdir(parents=True, exist_ok=True)
    days = [START + timedelta(days=i) for i in range((date.today() - START).days + 1)]
    days = [d for d in days if d.weekday() in WEEKDAYS]
    jobs = [(s, d) for s in STATES for d in days]
    rows = []
    with ThreadPoolExecutor(max_workers=12) as pool:
        for i, recs in enumerate(pool.map(lambda j: day(j[0], j[1], key), jobs)):
            rows += recs
            if (i + 1) % 200 == 0:
                print(f"  {i + 1}/{len(jobs)}", flush=True)
    df = pd.DataFrame(rows)
    df["date"] = pd.to_datetime(df["Arrival_Date"], dayfirst=True)
    df["modal"] = pd.to_numeric(df["Modal_Price"], errors="coerce")
    df = df[(df.modal > 300) & (df.modal < 10000)].drop_duplicates(["date", "State", "Market", "Variety", "Grade", "modal"])
    out = df.groupby(["State", "date"]).agg(markets=("Market", "nunique"), modal_median=("modal", "median"),
                                             modal_mean=("modal", "mean")).reset_index().rename(columns={"State": "state"})
    out.to_csv(OUT, index=False, float_format="%.1f")
    print(f"wrote {len(out)} state-days from {len(df)} rows; last {out.date.max().date()}")


if __name__ == "__main__":
    main()
