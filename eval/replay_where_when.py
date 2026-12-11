"""R-where and R-when: replay Bele's two decisions on real Agmarknet weeks.

R-where (protocol fixed before the run): for each farmer home mandi in the Davangere cluster and every
week of 2015-01 to 2017-06 where at least 3 cluster mandis reported, the farmer has a 20 quintal maize lot.
Baseline = sell at the home mandi at its modal price. Bele = the best take-home across cluster mandis
(modal price as the bid, minus transport from the farm, weighment). Reported: mean and median gain in
Rs per quintal and per lot, share of weeks the best option is not the home mandi.
Caveat stated in the output: a modal price is a market average, not a firm bid; real sealed bids vary.

R-where, realistic variants (added 9 Dec 2026 after a blind jury review; definitions taken from the review,
section 4.1, and fixed before our own run). The published figure is a hindsight upper bound: it picks the best
mandi with that same week's realised prices, lets the farmer go to any of the 7 mandis, and charges the Rs 1,500
minimum truck fare even for the home mandi. Each variant removes one of those, and "all three" removes them
together:
  within_60km   only mandis within INVITE_RADIUS_KM road km of the home mandi (the product's own invite radius)
  lagged        choose the mandi on LAST week's prices, realise THIS week's price there (if that mandi reports no
                price this week, he sells at home). This one can lose money, and the share that does is reported
  tractor_home  the home mandi is a tractor trip at HOME_TRACTOR_RS_PER_QTL, not a hired truck
  within_60km_and_tractor_home   the two cost-and-reach corrections, still choosing on the same week's price.
                This is the case a firm bid is meant to create: the farmer knows today's price at each buyer
                before the crop moves. It still treats a modal price as if it were a firm bid
  all_three     the three together: what he would get from price information alone, a week old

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
HOME_TRACTOR_RS_PER_QTL = 25.0
"""[assumed] Cost of taking 20 quintal to the home mandi by tractor. The reviewer's figure; not sourced. The
published replay charges the Rs 1,500 minimum truck fare here (Rs 75 a quintal), which makes moving look free."""


def _net(home: str, m: str, price: float, tractor_home: bool) -> float:
    """Take-home per quintal for a farmer near `home` selling at mandi `m` at `price`."""
    th = take_home(Bid(m, m, "mandi", float(price), LOT_QTL, farm_to_mandi_km(home, m), 0), CROP, LOT_QTL)
    if tractor_home and m == home:
        return th.net_per_qtl + th.transport_per_qtl - HOME_TRACTOR_RS_PER_QTL
    return th.net_per_qtl


def replay_where(df: pd.DataFrame, within_km: float | None = None, lagged: bool = False,
                 tractor_home: bool = False) -> dict:
    """The same farmer-weeks for every variant: a week counts when at least 3 cluster mandis report and the home
    mandi is one of them. Only the choice set, the information used to choose, and the home transport change."""
    from bele.geo import road_km

    weekly = pd.DataFrame({m: market_series(df, "Karnataka", m) for m in MANDIS})
    weekly = weekly.loc["2015-01-01":]
    rows = []
    prev = None  # last week's prices, for the lagged variant
    for week, prices in weekly.iterrows():
        avail = prices.dropna()
        if len(avail) < 3:
            prev = avail if len(avail) else prev
            continue
        for home in MANDIS:
            if home not in avail:
                continue
            reach = [m for m in avail.index if within_km is None or m == home or road_km(home, m) <= within_km]
            local = _net(home, home, avail[home], tractor_home)
            if lagged:
                # he only knows last week's prices; he goes where they were best and gets today's price there
                known = prev if prev is not None else avail
                cands = [(m, _net(home, m, known[m], tractor_home)) for m in reach if m in known.index]
                pick = max(cands, key=lambda x: x[1])[0] if cands else home
                if pick not in avail.index:
                    pick = home
                best_m, best = pick, _net(home, pick, avail[pick], tractor_home)
            else:
                best_m, best = max(((m, _net(home, m, avail[m], tractor_home)) for m in reach), key=lambda x: x[1])
            rows.append({"week": str(week.date()), "home": home, "local": local, "best": best,
                         "best_mandi": best_m, "gain_qtl": best - local})
        prev = avail
    t = pd.DataFrame(rows)
    return {
        "lot_qtl": LOT_QTL, "farmer_weeks": int(len(t)),
        "mean_gain_per_qtl": round(float(t.gain_qtl.mean()), 1),
        "median_gain_per_qtl": round(float(t.gain_qtl.median()), 1),
        "p90_gain_per_qtl": round(float(t.gain_qtl.quantile(0.9)), 1),
        "mean_gain_per_lot": round(float(t.gain_qtl.mean() * LOT_QTL), 0),
        "median_gain_per_lot": round(float(t.gain_qtl.median() * LOT_QTL), 0),
        "share_weeks_better_elsewhere": round(float((t.best_mandi != t.home).mean()), 3),
        "share_weeks_worse_than_home": round(float((t.gain_qtl < -1e-9).mean()), 3),
        # the weeks Bele changes the sale: a better buyer than home existed. What it was worth then
        "mean_gain_when_better_per_qtl": round(float(t.gain_qtl[t.best_mandi != t.home].mean()), 1),
        "mean_gain_when_better_per_lot": round(float(t.gain_qtl[t.best_mandi != t.home].mean() * LOT_QTL), 0),
        "best_decile_gain_per_lot": round(float(t.gain_qtl.quantile(0.9) * LOT_QTL), 0),
        "mean_local_take_home_per_qtl": round(float(t.local.mean()), 1),
        "by_home": json.loads(t.groupby("home").gain_qtl.mean().round(1).to_json()),
        "caveat": "Modal mandi prices stand in for bids. Real sealed bids differ; this measures the information "
                  "gain from seeing nearby prices net of transport, not a guaranteed sale price.",
    }


def where_variants(df: pd.DataFrame) -> dict:
    r = C.INVITE_RADIUS_KM
    keep = ("farmer_weeks", "mean_gain_per_qtl", "median_gain_per_qtl", "mean_gain_per_lot", "median_gain_per_lot",
            "share_weeks_better_elsewhere", "share_weeks_worse_than_home", "mean_gain_when_better_per_qtl",
            "mean_gain_when_better_per_lot", "p90_gain_per_qtl", "best_decile_gain_per_lot")
    out = {
        "as_published_hindsight_upper_bound": replay_where(df),
        "within_60km": replay_where(df, within_km=r),
        "lagged_one_week": replay_where(df, lagged=True),
        "tractor_home": replay_where(df, tractor_home=True),
        "within_60km_and_tractor_home": replay_where(df, within_km=r, tractor_home=True),
        "all_three": replay_where(df, within_km=r, lagged=True, tractor_home=True),
    }
    return {"assumptions": {"radius_km": r, "home_tractor_rs_per_qtl": HOME_TRACTOR_RS_PER_QTL,
                            "home_tractor_cost_is": "assumed (the reviewer's figure), not sourced"},
            **{k: {x: v[x] for x in keep} for k, v in out.items()}}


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
           "protocol": __doc__.strip(), "where": replay_where(df), "where_variants": where_variants(df),
           "when": replay_when(Path("evidence/forecasts_maize.csv"))}
    stamp = datetime.now().strftime("%Y%m%d-%H%M")
    out = Path("evidence") / f"R-where-when_maize_{stamp}.json"
    out.write_text(json.dumps(res, indent=2, default=float))
    print(json.dumps({k: v for k, v in res.items() if k != "protocol"}, indent=2))
    print("saved", out)


if __name__ == "__main__":
    np.seterr(all="ignore")
    main()
