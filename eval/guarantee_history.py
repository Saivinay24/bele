"""R-guarantee: what the floor guarantee would have cost on the real Agmarknet maize history, normal years against bad.

Data: the daily Agmarknet maize history in data/raw/maize (public mirror, 2008 to 22 Jun 2017), read through the same
loader the retention level uses (`levels/retention/prices._daily_from_history`: arrivals-weighted modal per day).
Market: Davangere (all the prototype's evidence is Davangere maize), and the 7 cluster mandis for a wider look.

Two measurements, both pure arithmetic on real prices:
  A. dips: on how many market days the day's modal price was below 90% of the mean of the market days in the 30
     calendar days before it (at least 8 of them), and by how much on those days (rupees a quintal).
  B. the guarantee as the retention level states it (90% of the 30-day average, at most 50 quintals, carried out as a
     warehouse receipt plus a loan): a quote taken on each market day t; the gap paid is max(0, floor - price) on the
     first market day at least H days later (H = 56, the 8 week storage horizon of the engine's store rule).
     Reported per agricultural year (July to June) of the quote day: share of quotes with a gap, mean gap per covered
     quintal over all quotes, and the gap on a full 50 quintal cap.

Who pays the gap is not decided (docs/levels/RETENTION.md): this file prices it, it does not promise it.

Usage: PYTHONPATH=src python eval/guarantee_history.py
Writes evidence/R-guarantee_<stamp>.json.
"""
from __future__ import annotations

import json
import statistics
from datetime import date, datetime, timedelta
from pathlib import Path

from bele.geo import MANDIS
from bele.levels.retention import params as RP
from bele.levels.retention.prices import _daily_from_history

ROOT = Path(__file__).resolve().parent.parent
SHARE, WINDOW, MIN_DAYS, CAP, H = RP.GUARANTEE_FLOOR_SHARE, RP.GUARANTEE_WINDOW_DAYS, RP.GUARANTEE_MIN_DAYS_WITH_PRICE, \
    RP.GUARANTEE_CAP_QTL, 56


def agri_year(d: date) -> str:
    y = d.year if d.month >= 7 else d.year - 1
    return f"{y}-{str(y + 1)[2:]}"


def trailing_avg(days: list[date], prices: list[float], i: int) -> float | None:
    lo = days[i] - timedelta(days=WINDOW)
    inside = [prices[j] for j in range(i - 1, -1, -1) if days[j] >= lo] if i else []
    return sum(inside) / len(inside) if len(inside) >= MIN_DAYS else None


def market(name: str) -> dict:
    daily = _daily_from_history(ROOT / "data", "maize", name)
    if not daily:
        return {"market": name, "days": 0}
    days = [date.fromisoformat(d) for d, _ in daily]
    prices = [p for _, p in daily]
    dips, years = [], {}
    for i in range(len(days)):
        avg = trailing_avg(days, prices, i)
        if avg is None:
            continue
        y = years.setdefault(agri_year(days[i]), {"days": 0, "dips": 0, "dip_rupees": [], "quotes": 0, "gaps": [],
                                                  "gap_hits": 0})
        y["days"] += 1
        floor = SHARE * avg
        if prices[i] < floor:
            y["dips"] += 1
            y["dip_rupees"].append(floor - prices[i])
            dips.append(floor - prices[i])
        # B: the quote on day i, settled on the first market day at least H days later
        k = next((j for j in range(i + 1, len(days)) if days[j] >= days[i] + timedelta(days=H)), None)
        if k is None or (days[k] - days[i]).days > H + 14:
            continue
        gap = max(0.0, floor - prices[k])
        y["quotes"] += 1
        y["gaps"].append(gap)
        y["gap_hits"] += gap > 0
    rows = []
    for yr, y in sorted(years.items()):
        mean_gap = statistics.mean(y["gaps"]) if y["gaps"] else None
        rows.append({"agri_year": yr, "market_days": y["days"], "dip_days": y["dips"],
                     "dip_share": round(y["dips"] / y["days"], 3) if y["days"] else None,
                     "mean_dip_rupees_on_dip_days": round(statistics.mean(y["dip_rupees"]), 1) if y["dip_rupees"] else 0,
                     "quotes_settled": y["quotes"], "quotes_with_gap": y["gap_hits"],
                     "gap_share": round(y["gap_hits"] / y["quotes"], 3) if y["quotes"] else None,
                     "mean_gap_per_covered_qtl_all_quotes": round(mean_gap, 1) if mean_gap is not None else None,
                     "mean_gap_on_full_cap_rupees": round(mean_gap * CAP) if mean_gap is not None else None,
                     "max_gap_per_qtl": round(max(y["gaps"]), 1) if y["gaps"] else None})
    usable = [r for r in rows if r["quotes_settled"] >= 20]
    by_cost = sorted(usable, key=lambda r: r["mean_gap_per_covered_qtl_all_quotes"])
    return {"market": name, "first_day": days[0].isoformat(), "last_day": days[-1].isoformat(), "days": len(days),
            "dip_days_total": len(dips), "dip_share_total": round(len(dips) / sum(r["market_days"] for r in rows), 3),
            "mean_dip_rupees": round(statistics.mean(dips), 1) if dips else 0,
            "median_year_by_gap": by_cost[len(by_cost) // 2]["agri_year"] if by_cost else None,
            "worst_year_by_gap": by_cost[-1]["agri_year"] if by_cost else None,
            "years_with_20_settled_quotes": len(usable), "by_year": rows}


def main() -> None:
    out = {"protocol": __doc__.strip(), "at": datetime.now().isoformat(timespec="seconds"),
           "rule": {"floor_share": SHARE, "window_days": WINDOW, "min_days_with_price": MIN_DAYS, "cap_qtl": CAP,
                    "cap_assumed": True, "settle_after_days": H, "settle_after_days_source": "8 week storage horizon "
                    "of the engine's store rule; assumed for this calculation"},
           "markets": [market(m) for m in MANDIS]}
    d = next(m for m in out["markets"] if m["market"] == "Davangere")
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    path = ROOT / "evidence" / f"R-guarantee_{stamp}.json"
    path.write_text(json.dumps(out, indent=2))
    print(json.dumps({k: d[k] for k in d if k != "by_year"}, indent=1))
    for r in d["by_year"]:
        print(r)
    for m in out["markets"]:
        print(m["market"], m.get("days"), m.get("dip_share_total"), m.get("mean_dip_rupees"), m.get("worst_year_by_gap"))
    print("saved", path.relative_to(ROOT))


if __name__ == "__main__":
    main()
