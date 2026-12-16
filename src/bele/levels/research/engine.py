"""The daily research run: once per crop per mandi per day, every source asked, one row per market, gaps filled and
flagged. Rules only: no language model is called here (llm_tokens is 0 and is counted as 0).

Which markets: the 18 yards of the where-to-sell snapshot (the 7 cluster mandis in geo.MANDIS and the 11 yards in
market.YARD_COORDS). Their districts come from the bolbhav-data extract (data/research/bolbhav_karnataka.json, CC0).

Gap filling, in this order, each row labelled `estimate: true` with its method:
  own_last_real   the mandi's own last REAL price, if at most params.OWN_LAST_DAYS days before the day
  neighbours_idw  the same day's REAL prices of at least params.NEIGHBOUR_MIN other yards within
                  params.NEIGHBOUR_RADIUS_KM (great circle x ROAD_FACTOR), weighted 1/km
  otherwise       no row: the mandi is counted as missing, never given an invented price
An estimate is never built from another estimate.

The weekly figure a screen shows beside the daily row is the where-to-sell rule (forecast.data.market_series): the
mean of the yard's REAL daily figures in its latest Monday to Sunday week, labelled by that Sunday. For the snapshot
week it equals data/market_snapshot_<crop>.json (tests/test_research.py).
"""

from __future__ import annotations

import json
import time
from datetime import date, datetime, timedelta
from functools import lru_cache
from typing import Any

from bele import constants as C
from bele.geo import MANDIS, ROAD_FACTOR, haversine_km
from bele.levels.research import params as P
from bele.levels.research.sources import FOLD_METHOD
from bele.levels.research.store import ResearchStore
from bele.market import ROOT, YARD_COORDS, coords, load_snapshot

MARKETS: tuple[str, ...] = tuple(MANDIS) + tuple(m for m in YARD_COORDS if m not in MANDIS)
BOLBHAV_FILE = ROOT / "data" / "research" / "bolbhav_karnataka.json"


@lru_cache(maxsize=1)
def bolbhav() -> dict[str, Any]:
    return json.loads(BOLBHAV_FILE.read_text())


def district_of(market: str) -> str | None:
    m = bolbhav()["mandis"].get(market)
    return m["district"] if m else None


def road_km(a: str, b: str) -> float:
    """Estimated road distance between two research yards' town centres; 0 for the same yard."""
    return 0.0 if a == b else haversine_km(coords(a), coords(b)) * ROAD_FACTOR


def week_of(d: date) -> date:
    """The Sunday that ends d's Monday to Sunday week (pandas 'W', as the where-to-sell snapshot labels weeks)."""
    return d + timedelta(days=6 - d.weekday())


def snapshot_day(crop: str, sources: list) -> date | None:
    """The research "today" of the prototype (F10): the newest day of the cached real snapshot."""
    snap = load_snapshot(crop)
    if snap:
        return date.fromisoformat(snap["data_last_date"])
    for s in sources:
        if hasattr(s, "last_date"):
            d = s.last_date(crop)
            if d:
                return d
    return None


def estimate_for(store: ResearchStore, crop: str, market: str, day: date, real_today: dict[str, float]) -> dict | None:
    """The flagged estimate for a market with no report on `day`, or None when the rules allow none."""
    since = (day - timedelta(days=P.OWN_LAST_DAYS)).isoformat()
    until = (day - timedelta(days=1)).isoformat()
    own = store.rows(crop, market=market, since=since, until=until, real_only=True)
    base = {"crop": crop, "market": market, "district": district_of(market), "obs_date": day.isoformat(),
            "min": None, "max": None, "arrivals_t": None, "source": "bele estimate", "source_url": None,
            "estimate": True}
    if own:
        last = own[-1]
        n = (day - date.fromisoformat(last["obs_date"])).days
        return {**base, "modal": last["modal"],
                "method": f"own_last_real({last['obs_date']}, {n} day{'' if n == 1 else 's'} before)"}
    near = sorted((road_km(market, m), m, p) for m, p in real_today.items() if m != market)
    near = [(km, m, p) for km, m, p in near if km <= P.NEIGHBOUR_RADIUS_KM]
    if len(near) < P.NEIGHBOUR_MIN:
        return None
    w = [1.0 / max(km, 1.0) ** P.NEIGHBOUR_POWER for km, _m, _p in near]
    modal = sum(wi * p for wi, (_km, _m, p) in zip(w, near)) / sum(w)
    used = ", ".join(f"{m} {km:.1f} km" for km, m, _p in near)
    return {**base, "modal": modal, "method": f"neighbours_idw(1/km, same day: {used})"}


def run_daily(store: ResearchStore, sources: list, day: date, crops: list[str], now: datetime) -> list[dict]:
    """One research run per crop for `day`. Idempotent: a crop already run for that day is not fetched again; its
    logged run comes back with `already_run: true`."""
    out = []
    for crop in crops:
        done = store.runs(crop, day.isoformat())
        if done:
            out.append({**done[-1], "already_run": True})
            continue
        t0 = time.perf_counter()
        fetched_at = now.isoformat(timespec="seconds")
        status, http_calls, nbytes, disk = {}, 0, 0, 0
        real: dict[str, dict] = {}
        for s in sources:
            f = s.fetch(crop, day)
            status[s.name] = {"status": f.status, "real": s.real, "rows": len(f.rows), "http_calls": f.http_calls,
                              "bytes": f.bytes, "disk_bytes": f.disk_bytes}
            http_calls, nbytes, disk = http_calls + f.http_calls, nbytes + f.bytes, disk + f.disk_bytes
            for r in f.rows:
                if r["market"] in MARKETS and r["market"] not in real:  # the first source listed wins a market
                    real[r["market"]] = {**r, "source": s.name}
        for m, r in real.items():
            store.put({"crop": crop, "market": m, "district": district_of(m) or r.get("district"),
                       "obs_date": day.isoformat(), "modal": r["modal"], "min": r["min"], "max": r["max"],
                       "arrivals_t": r["arrivals_t"], "source": r["source"], "source_url": r["source_url"],
                       "fetched_at": fetched_at, "estimate": False, "method": FOLD_METHOD})
        real_today = {r["market"]: r["modal"] for r in store.rows(crop, since=day.isoformat(), until=day.isoformat(),
                                                                  real_only=True)}
        for m in MARKETS:
            if m in real_today or store.get(crop, m, day.isoformat()) is not None:
                continue
            est = estimate_for(store, crop, m, day, real_today)
            if est:
                store.put({**est, "fetched_at": fetched_at})
        today_rows = store.rows(crop, since=day.isoformat(), until=day.isoformat())
        n_real = sum(not r["estimate"] for r in today_rows)
        n_est = sum(r["estimate"] for r in today_rows)
        run = {"day": day.isoformat(), "crop": crop, "started_at": fetched_at,
               "seconds": round(time.perf_counter() - t0, 4), "http_calls": http_calls, "bytes": nbytes,
               "disk_bytes": disk, "rows_real": n_real, "rows_estimated": n_est,
               "rows_missing": len(MARKETS) - n_real - n_est, "llm_tokens": 0, "sources": status}
        store.log_run(run)
        out.append({**run, "already_run": False})
    return out


def seed_snapshot(store: ResearchStore, sources: list, crop: str, now: datetime) -> list[dict]:
    """Fill the store from the cached snapshot: every day of the snapshot window, oldest first, so the own-last-price
    rule can look back. Idempotent like run_daily."""
    end = snapshot_day(crop, sources)
    if end is None:
        return []
    start = end - timedelta(days=C.MARKET_WINDOW_DAYS + P.SEED_EXTRA_DAYS)
    runs = []
    d = start
    while d <= end:
        runs += run_daily(store, sources, d, [crop], now)
        d += timedelta(days=1)
    return runs


def latest_week(real_rows: list[dict]) -> dict | None:
    """The where-to-sell weekly figure from a yard's REAL daily rows: its latest week, mean of that week's days."""
    if not real_rows:
        return None
    by: dict[date, list[float]] = {}
    for r in real_rows:
        by.setdefault(week_of(date.fromisoformat(r["obs_date"])), []).append(r["modal"])
    wk = max(by)
    vals = by[wk]
    return {"week_of": wk.isoformat(), "modal_price_per_qtl": round(sum(vals) / len(vals), 2),
            "days_reported": len(vals), "estimate": False,
            "rule": "mean of the yard's real daily figures in its latest Monday to Sunday week (where-to-sell rule)"}
