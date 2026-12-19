"""Daily rainfall (mm) at the centre of each yard district, 2005 to today, from NASA POWER (no key).

    PYTHONPATH=src .venv/bin/python scripts/fetch_rainfall.py

IMD's district daily rainfall has no working API on data.gov.in (resource pages say "API does not exist", checked 19
Dec 2026), so NASA POWER's daily corrected precipitation (PRECTOTCORR, satellite + reanalysis, ~0.5 degree) stands in.
It is a proxy for district rain, said so wherever it is used. Writes data/national/maize/rain_daily.csv.
"""

from __future__ import annotations

import json
from datetime import date, datetime, timezone
from pathlib import Path

import httpx
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "national" / "maize"
API = "https://power.larc.nasa.gov/api/temporal/daily/point"
# district headquarters (lat, lon); approximate centres of the maize belt in each district
POINTS = {"Davanagere": (14.46, 75.92), "Shimoga": (13.93, 75.57), "Haveri": (14.79, 75.40), "Chitradurga": (14.23, 76.40),
          "Bellary": (15.14, 76.92), "Gadag": (15.43, 75.63), "Dharwad": (15.46, 75.01)}


def main() -> None:
    rows = []
    end = date.today().strftime("%Y%m%d")
    for name, (lat, lon) in POINTS.items():
        r = httpx.get(API, params={"parameters": "PRECTOTCORR", "community": "AG", "latitude": lat, "longitude": lon,
                                   "start": "20050101", "end": end, "format": "JSON"}, timeout=120)
        r.raise_for_status()
        vals = r.json()["properties"]["parameter"]["PRECTOTCORR"]
        rows += [{"district": name, "date": pd.to_datetime(k), "rain_mm": v} for k, v in vals.items() if v is not None and v >= 0]
        print(f"{name}: {len(vals)} days", flush=True)
    df = pd.DataFrame(rows).sort_values(["district", "date"])
    df.to_csv(OUT / "rain_daily.csv", index=False)
    (OUT / "RAIN_SOURCE.json").write_text(json.dumps({
        "what": "daily precipitation (mm) at district centres, a proxy for district rainfall",
        "source": "NASA POWER daily API, parameter PRECTOTCORR, community AG", "api": API,
        "why_not_imd": "IMD district daily rainfall has no working API on data.gov.in (checked 19 Dec 2026)",
        "points": POINTS, "fetched_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "rows": int(len(df)), "first_day": str(df.date.min().date()), "last_day": str(df.date.max().date())}, indent=1))
    print("wrote", len(df))


if __name__ == "__main__":
    main()
