"""Where the retention level reads a price from, and it always says which one it used and the date of the data.

In order:
  1. research   the shared research store of level L1 (`bele.levels.research`, table `price_obs`), when that package
                is importable AND the table holds rows for the crop and mandi. L1 is built in parallel: this level does
                not import any of its code, it reads the table the contract (section 5, L1) names. An estimated row
                (`estimate` = 1) is counted and said.
  2. agmarknet  the Agmarknet history already in Bele: for a price today, the committed where-to-sell snapshot
                (bele/market.py, the yard's last week in the data); for the 30-day average, the daily rows of the
                downloaded mirror (data/raw/<crop>, read by bele/forecast/data.py). The snapshot is real data from
                June 2017, not today's price (final spec F10: labelled with its date).
  3. price_book the engine's reference price (ctx.price_book), labelled with the book's own source line. Only for a
                price today, never for the guarantee's average.
Nothing here makes up a price: no source, no number.
"""

from __future__ import annotations

import importlib.util
from datetime import date, timedelta
from functools import lru_cache
from pathlib import Path
from typing import Any

from sqlalchemy import text

from bele.market import load_snapshot

AGMARKNET = "Agmarknet modal price, public mirror"


def research_mounted() -> bool:
    try:
        return importlib.util.find_spec("bele.levels.research") is not None
    except (ImportError, ValueError):
        return False


def _research_rows(engine, crop: str, mandi: str) -> list[dict[str, Any]]:
    if not research_mounted():
        return []
    try:
        with engine.begin() as c:
            rows = c.execute(text("SELECT obs_date, modal, source, estimate FROM price_obs WHERE crop = :c AND "
                                  "market = :m AND modal IS NOT NULL ORDER BY obs_date"),
                             {"c": crop, "m": mandi}).all()
    except Exception:  # noqa: BLE001  table absent or shaped differently: not a source, say so by falling through
        return []
    return [{"day": str(r[0])[:10], "modal": float(r[1]), "source": r[2], "estimate": bool(r[3])} for r in rows]


def price_today(engine, price_book, crop: str, mandi: str) -> dict[str, Any] | None:
    """The latest price near him: research store, else the snapshot, else the reference book. Always with its date."""
    rows = _research_rows(engine, crop, mandi)
    if rows:
        r = rows[-1]
        return {"per_qtl": round(r["modal"], 2), "as_of": r["day"], "market": mandi, "used": "research",
                "source": f"research store ({r['source']})", "estimate": r["estimate"]}
    snap = load_snapshot(crop)
    m = next((x for x in (snap or {}).get("markets", []) if x["market"] == mandi), None)
    if m:
        return {"per_qtl": m["modal_price_per_qtl"], "as_of": m["price_week_of"], "market": mandi,
                "used": "agmarknet_snapshot", "source": f"{snap['source']}, week of {m['price_week_of']} (not today's price)",
                "estimate": False}
    ref = price_book.reference(crop, mandi) if price_book is not None else None
    if ref:
        return {"per_qtl": round(float(ref), 2), "as_of": None, "market": mandi, "used": "price_book",
                "source": price_book.source(crop), "estimate": False}
    return None


@lru_cache(maxsize=4)
def _history(folder: str, crop: str):
    from bele.forecast.data import load

    return load(folder, crop)


def _daily_from_history(data_dir: Path, crop: str, mandi: str, state: str = "Karnataka") -> list[tuple[str, float]]:
    folder = Path(data_dir) / "raw" / crop
    if not (folder.exists() and any(folder.glob("*.csv"))):
        return []
    df = _history(str(folder), crop)
    m = df[(df["state"] == state) & (df["market"] == mandi)]
    if m.empty:
        return []
    w = m["arrivals_t"].fillna(1.0).clip(lower=0.01)
    m = m.assign(w=w, wp=m["modal_price"] * w)
    g = m.groupby("date")[["wp", "w"]].sum()
    s = (g["wp"] / g["w"]).sort_index()  # arrivals-weighted modal per day, as forecast.data.market_series does
    return [(d.date().isoformat(), float(v)) for d, v in s.items()]


def thirty_day_average(engine, data_dir: Path, crop: str, mandi: str, window_days: int,
                       min_days: int) -> dict[str, Any] | None:
    """Mean of the daily modal price over the last `window_days` calendar days of the data for this mandi (the window
    ends on the mandi's last day with a price). Research store first, else the Agmarknet history. None when fewer
    than `min_days` days carry a price, or there is no data at all."""
    rows = _research_rows(engine, crop, mandi)
    if rows:
        daily = [(r["day"], r["modal"]) for r in rows]
        used, source = "research", "research store (price_obs)"
        estimated = {r["day"] for r in rows if r["estimate"]}
    else:
        daily = _daily_from_history(data_dir, crop, mandi)
        used, source, estimated = "agmarknet_history", f"{AGMARKNET}, daily rows", set()
    if not daily:
        return None
    end = date.fromisoformat(daily[-1][0])
    start = end - timedelta(days=window_days - 1)
    inside = [(d, p) for d, p in daily if start <= date.fromisoformat(d) <= end]
    if len(inside) < min_days:
        return None
    avg = sum(p for _, p in inside) / len(inside)
    return {"average_per_qtl": round(avg, 2), "from": start.isoformat(), "to": end.isoformat(),
            "days_with_price": len(inside), "days_estimated": sum(1 for d, _ in inside if d in estimated),
            "market": mandi, "used": used, "source": source,
            "note": (f"mean of the daily modal price on the {len(inside)} market days with a price between "
                     f"{start.isoformat()} and {end.isoformat()}, the last 30 days of the data for {mandi}"
                     + ("; real data, not today's price" if used == "agmarknet_history" else ""))}
