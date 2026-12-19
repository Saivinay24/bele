"""Bring the 18 yards from the end of the 2008 to 2017 mirror up to today, from data.gov.in.

    PYTHONPATH=src uv run python scripts/fetch_recent_prices.py            (resumes; safe to run again)
    DATA_GOV_IN_API_KEY=... PYTHONPATH=src uv run python scripts/fetch_recent_prices.py

Reads the resource "Variety-wise Daily Market Prices Data of Commodity" (bele.forecast.live.HISTORY_RESOURCE), one
yard and one reported name at a time, newest first, and stops at the mirror's last day. Writes
data/recent/maize/datagovin_recent.csv and SOURCE.json. Raw pages are kept under data/live/pages so a run that stops
picks up where it was. With no key in the environment the public sample key is used (10 rows a call, slow).
"""

from __future__ import annotations

import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from bele.forecast import live as L

ROOT = Path(__file__).resolve().parents[1]
CROP = "maize"
SINCE = date(2017, 6, 22)  # data_last_date of the committed snapshot: the mirror's last Karnataka day


from bele.geo import MANDIS  # noqa: E402

RECENT_ONLY_DAYS = 120
"""The seven cluster mandis (the ones a farmer lists at and the forecast runs for) are read back to the mirror's last
day. The eleven other yards are only on the where-to-sell screens, which need their latest week, so they are read
back RECENT_ONLY_DAYS days: with the sample key's 10 rows a call the full history of all 18 is some 2,500 calls."""


FULL = False  # set in main(): with a personal key (1,000 rows a call) every yard is read back to SINCE


def since_for(yard: str) -> date:
    return SINCE if FULL or yard in MANDIS else date.today() - timedelta(days=RECENT_ONLY_DAYS)


def pages(yard: str, name: str, key: str, cache: Path) -> tuple[list[dict], int]:
    safe = "".join(c if c.isalnum() else "_" for c in name)
    out, offset, calls = [], 0, 0
    while True:
        f = cache / f"{safe}_{offset:06d}.json"
        if f.is_file():
            d = json.loads(f.read_text())
        else:
            for attempt in range(6):
                try:
                    d = L.get_page(L.HISTORY_RESOURCE, {"limit": "1000", "offset": str(offset),
                                                        "filters[State]": L.STATE, "filters[Commodity]": L.COMMODITY[CROP],
                                                        "filters[Market]": name, "sort[Arrival_Date]": "desc"}, key, 12.0)
                    break
                except RuntimeError as e:
                    print(f"  retry {attempt + 1} for {name} at {offset}: {e}", flush=True)
                    time.sleep(1 + attempt)
            else:
                raise SystemExit(f"gave up on {name} at offset {offset}; run again to resume")
            calls += 1
            time.sleep(0.15)
            recs = d.get("records") or []
            oldest = min((x for x in (L._day(r.get("Arrival_Date")) for r in recs) if x), default=None)
            total = int(d.get("total") or 0)
            # only a page that can never change is cached: a full page wholly older than the newest one
            if recs and offset > 0:
                f.write_text(json.dumps({"total": total, "records": recs}))
        recs = d.get("records") or []
        total = int(d.get("total") or 0)
        out += recs
        offset += len(recs)
        oldest = min((x for x in (L._day(r.get("Arrival_Date")) for r in recs) if x), default=None)
        if not recs or offset >= total or (oldest is not None and oldest <= since_for(yard)):
            return out, calls


def main() -> None:
    global FULL
    key, kind = L.api_key()
    FULL = key != L.SAMPLE_KEY
    # pages read with the sample key are not mixed with a full read: a personal key gets its own page cache
    cache = ROOT / "data" / "live" / ("pages_full" if FULL else "pages")
    cache.mkdir(parents=True, exist_ok=True)
    rows, per_yard, calls = [], {}, 0
    def one(yard: str) -> tuple[str, list[dict], int]:
        got, n_calls = [], 0
        for name in L.names_as_reported(yard):
            recs, n = pages(yard, name, key, cache)
            n_calls += n
            got += [c for c in (L.clean(r, CROP) for r in recs) if c and L._day(c["Arrival_Date"]) > since_for(yard)]
        return yard, got, n_calls

    with ThreadPoolExecutor(max_workers=6) as pool:
        results = {y: (g, n) for y, g, n in pool.map(one, L.YARDS)}
    for yard in L.YARDS:
        got, n = results[yard]
        calls += n
        days = sorted({L._day(r["Arrival_Date"]) for r in got})
        per_yard[yard] = {"read_back_to": since_for(yard).isoformat(), "rows": len(got), "days": len(days), "first_day": days[0].isoformat() if days else None,
                          "last_day": days[-1].isoformat() if days else None,
                          "names_as_reported": sorted({r["Market_As_Reported"] for r in got})}
        print(f"{yard}: {len(got)} rows, {len(days)} days, to {per_yard[yard]['last_day']} ({calls} calls so far)", flush=True)
        rows += got
    out = L.recent_dir(ROOT / "data", CROP)
    n = L.write_csv(out / "datagovin_recent.csv", rows)
    (out / "SOURCE.json").write_text(L.provenance_json(L.read_csv(out / "datagovin_recent.csv"),
                                                       datetime.now(timezone.utc).isoformat(timespec="seconds"), kind, per_yard))
    print(f"wrote {n} rows to {out / 'datagovin_recent.csv'} with {calls} calls", file=sys.stderr)


if __name__ == "__main__":
    main()
