"""R-where and R-when: replay Bele's two decisions on real Agmarknet weeks.

R-where (protocol fixed before the run): for each farmer home mandi in the Davangere cluster and every
week of 2015-01 to 2017-06 where at least 3 cluster mandis reported, the farmer has a 20 quintal maize lot.
Baseline = sell at the home mandi at its modal price. Bele = the best take-home across cluster mandis
(modal price as the bid, minus transport from the farm, weighment). Reported: mean and median gain in
Rs per quintal and per lot, share of weeks the best option is not the home mandi.
Caveat stated in the output: a modal price is a market average, not a firm bid; real sealed bids vary.

R-when: on the held-out forecast origins from forecast_backtest.py, the farmer can sell now at the
home-mandi price or follow Bele's recommendation (sell / store / split, decided on the calibrated range
at 4 and 8 weeks). Realised value uses the actual price at the chosen horizon, net of storage, shrink and
loan interest (same constants as the product). Reported: mean gain vs always-sell-now and vs
always-store-8-weeks, and how often a store decision lost money.
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

from bele import constants as C
from bele.domain.decision import Action, PriceRange, recommend, store_value
from bele.domain.ranking import Bid, take_home
from bele.forecast.data import load, market_series
from bele.geo import MANDIS, farm_to_mandi_km

LOT_QTL = 20.0
CROP = "maize"


def replay_where(df: pd.DataFrame) -> dict:
    weekly = pd.DataFrame({m: market_series(df, "Karnataka", m) for m in MANDIS})
    weekly = weekly.loc["2015-01-01":]
    rows = []
    for week, prices in weekly.iterrows():
        avail = prices.dropna()
        if len(avail) < 3:
            continue
        for home in MANDIS:
            if home not in avail:
                continue
            opts = []
            for m, p in avail.items():
                b = Bid(f"{m}", m, "mandi", float(p), LOT_QTL, farm_to_mandi_km(home, m), 0)
                opts.append((m, take_home(b, CROP, LOT_QTL).net_per_qtl))
            local = dict(opts)[home]
            best_m, best = max(opts, key=lambda x: x[1])
            rows.append({"week": str(week.date()), "home": home, "local": local, "best": best,
                         "best_mandi": best_m, "gain_qtl": best - local})
    t = pd.DataFrame(rows)
    return {
        "lot_qtl": LOT_QTL, "farmer_weeks": int(len(t)),
        "mean_gain_per_qtl": round(float(t.gain_qtl.mean()), 1),
        "median_gain_per_qtl": round(float(t.gain_qtl.median()), 1),
        "p90_gain_per_qtl": round(float(t.gain_qtl.quantile(0.9)), 1),
        "mean_gain_per_lot": round(float(t.gain_qtl.mean() * LOT_QTL), 0),
        "share_weeks_better_elsewhere": round(float((t.best_mandi != t.home).mean()), 3),
        "mean_local_take_home_per_qtl": round(float(t.local.mean()), 1),
        "by_home": json.loads(t.groupby("home").gain_qtl.mean().round(1).to_json()),
        "caveat": "Modal mandi prices stand in for bids. Real sealed bids differ; this measures the information "
                  "gain from seeing nearby prices net of transport, not a guaranteed sale price.",
    }


POLICIES = [(g, s) for g in (0.0, 50.0, 100.0, 150.0, 200.0) for s in (True, False)]


def simulate_when(f: pd.DataFrame, min_gain: float, allow_split: bool) -> pd.DataFrame:
    out = []
    for (market, origin), g in f.groupby(["market", "origin"]):
        g = g.set_index("h")
        if not {4, 8} <= set(g.index):
            continue
        now_price = float(g.loc[4, "now"])
        now_b = Bid("now", market, "mandi", now_price, LOT_QTL, farm_to_mandi_km(market, market), 0)
        best_now = take_home(now_b, CROP, LOT_QTL).net_per_qtl
        ranges = [PriceRange(h * 7, float(g.loc[h, "q10"]), float(g.loc[h, "q50"]), float(g.loc[h, "q90"]))
                  for h in (4, 8)]
        # like for like: the range is a market price, best_now is a take-home, so the same selling costs come
        # off the range before comparing (S35; before 2026-12-08 21:xx the range was compared gross)
        rec = recommend(CROP, best_now, ranges, min_gain=min_gain, allow_split=allow_split,
                        sale_cost_per_qtl=now_price - best_now)

        def realised(h_weeks: int) -> float:
            y = float(g.loc[h_weeks, "y"])
            b = Bid("later", market, "mandi", y, LOT_QTL, farm_to_mandi_km(market, market), 0)
            sold = take_home(b, CROP, LOT_QTL).net_per_qtl
            sv = store_value(CROP, PriceRange(h_weeks * 7, sold, sold, sold), best_now)
            return sv.mid

        store8 = realised(8)
        if rec.action is Action.SELL_NOW:
            val = best_now
        else:
            later = realised(rec.horizon_days // 7)
            val = rec.store_fraction * later + (1 - rec.store_fraction) * best_now
        out.append({"market": market, "origin": origin, "action": rec.action.value, "frac": rec.store_fraction,
                    "bele": val, "sell_now": best_now, "store8": store8})
    return pd.DataFrame(out)


def summarise(t: pd.DataFrame) -> dict:
    stored = t[t.action != "sell_now"]
    return {
        "decisions": int(len(t)),
        "action_mix": json.loads(t.action.value_counts().to_json()),
        "mean_gain_vs_sell_now_per_qtl": round(float((t.bele - t.sell_now).mean()), 1),
        "mean_gain_vs_always_store8_per_qtl": round(float((t.bele - t.store8).mean()), 1),
        "always_store8_vs_sell_now_per_qtl": round(float((t.store8 - t.sell_now).mean()), 1),
        "store_decisions": int(len(stored)),
        "store_decisions_that_lost_money": int(((stored.bele - stored.sell_now) < 0).sum()),
        "mean_gain_when_bele_said_wait_per_qtl": round(float((stored.bele - stored.sell_now).mean()), 1) if len(stored) else None,
        "worst_store_outcome_per_qtl": round(float((stored.bele - stored.sell_now).min()), 1) if len(stored) else None,
        "costs_used_": {"storage_rs_qtl_month": C.CROPS[CROP].storage_cost_per_qtl_month,
                       "shrink_per_month": C.CROPS[CROP].shrink_per_month_stored,
                       "loan_rate": C.WAREHOUSE_LOAN_RATE_PA, "ltv": C.WAREHOUSE_LOAN_TO_VALUE},
    }


def replay_when(forecasts_csv: Path) -> dict:
    """Pick the policy on the calibration split (max mean gain vs sell-now), then report it on test once."""
    f = pd.read_csv(forecasts_csv)
    f = f[f.market.isin(MANDIS)]
    cal, test = f[f.split == "cal"], f[f.split == "test"]
    sweep = []
    for g, s in POLICIES:
        t = simulate_when(cal, g, s)
        sweep.append({"min_gain": g, "allow_split": s,
                      "cal_mean_gain_vs_sell_now": round(float((t.bele - t.sell_now).mean()), 2)})
    best = max(sweep, key=lambda r: (r["cal_mean_gain_vs_sell_now"], -r["min_gain"]))
    chosen = simulate_when(test, best["min_gain"], best["allow_split"])
    return {"policy_sweep_on_calibration_2012_2014": sweep, "chosen_policy": best,
            "held_out_2015_2017": summarise(chosen)}


def main() -> None:
    df = load("data/raw/maize", CROP)
    res = {"source": "Agmarknet maize, Davangere cluster, via github.com/iancovert/Agmarknet",
           "protocol": __doc__.strip(), "where": replay_where(df),
           "when": replay_when(Path("evidence/forecasts_maize.csv"))}
    stamp = datetime.now().strftime("%Y%m%d-%H%M")
    out = Path("evidence") / f"R-where-when_maize_{stamp}.json"
    out.write_text(json.dumps(res, indent=2, default=float))
    print(json.dumps({k: v for k, v in res.items() if k != "protocol"}, indent=2))
    print("saved", out)


if __name__ == "__main__":
    np.seterr(all="ignore")
    main()
