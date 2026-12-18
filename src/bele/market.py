"""Where a buyer can sell: a snapshot of real Agmarknet maize modal prices, and the freight to each yard.

The snapshot is built only from the price files already on disk (data/raw/maize, the public mirror of Agmarknet) by
`scripts/build_market_snapshot.py`, and committed as `data/market_snapshot_maize.json` so a fresh clone without the
download step has the same prices. The app always reads the committed file; a test rebuilds it from data/raw when the
files are there and checks it byte for byte. Nothing here fetches anything, and no price is ever made up: a crop with no
snapshot has no markets.

Which yards are in it:
  cluster  the seven yards of the Davangere cluster (geo.MANDIS)
  named    the district and city maize yards a trader from the cluster may take a lot to (NAMED_YARDS)
  top      the MARKET_BIG_YARDS_TOP Karnataka yards outside the cluster with the most maize arrivals in the last
           52 weeks of the data (computed from the data)
and of those, only the ones with a price in the last MARKET_WINDOW_DAYS of the data. A yard's price is the same
weekly figure the simulated buyers anchor on (forecast.data.market_series: arrivals-weighted modal price, weekly, the
week labelled by its Sunday), its last week. "big" = at least MARKET_BIG_MIN_ARRIVALS_T tonnes of maize arrivals in the
last 52 weeks of the data.

Distance from a lot to a yard is the one Bele already uses for a bid (geo.farm_to_mandi_km): the flat farm leg plus the
great-circle distance between town centres x ROAD_FACTOR. Freight is the ranking's truck cost model
(domain.ranking.transport_per_qtl) for that distance and the lot's quantity. Both are estimates.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from bele import constants as C
from bele.geo import FARM_TO_LOCAL_MANDI_KM, MANDIS, ROAD_FACTOR, haversine_km

ROOT = Path(__file__).resolve().parents[2]
SNAPSHOT_DIR = ROOT / "data"
SOURCE = "Agmarknet modal price, public mirror"
STATE = "Karnataka"

NAMED_YARDS = ("Bangalore", "Hubli (Amaragol)", "Gadag", "Haveri", "Ranebennur", "Chitradurga", "Bellary",
               "Mysore (Bandipalya)")
"""District and city maize yards looked for in the data (the Agmarknet market names)."""

# Town centres of yards outside the cluster: the page-top coordinates of each town's English Wikipedia article
# (read 16 Dec 2026), rounded to 3 decimals. Town centres only, never a yard's address. The cluster yards use geo.MANDIS.
YARD_COORDS: dict[str, tuple[float, float]] = {
    "Bangalore": (12.979, 77.592),
    "Hubli (Amaragol)": (15.350, 75.138),  # Hubli town centre, not the Amargol yard itself
    "Gadag": (15.417, 75.617),
    "Haveri": (14.794, 75.404),
    "Ranebennur": (14.617, 75.617),
    "Chitradurga": (14.230, 76.400),
    "Bellary": (15.140, 76.919),
    "Mysore (Bandipalya)": (12.309, 76.653),  # Mysore town centre, not the Bandipalya yard itself
    "Hanagal": (14.767, 75.126),  # Hangal
    "Hirekerur": (14.470, 75.380),
    "Kottur": (14.817, 76.217),  # Kotturu, Vijayanagara (Bellary district in the data)
}
COORDS_SOURCE = ("town centres: English Wikipedia page-top coordinates (read 16 Dec 2026) and geo.MANDIS, rounded to "
                 "3 decimals; never a yard's address")

FREIGHT_NOTE = "truck hire only; tolls and loading not included; an estimate from Bele's truck cost model"


def coords(market: str) -> tuple[float, float] | None:
    return MANDIS.get(market) or YARD_COORDS.get(market)


def farm_to_market_km(home_mandi: str, market: str) -> float:
    """A lot near `home_mandi` hauled to `market`: equal to geo.farm_to_mandi_km for the cluster yards."""
    return FARM_TO_LOCAL_MANDI_KM + haversine_km(MANDIS[home_mandi], coords(market)) * ROAD_FACTOR


def mandi_to_market_km(mandi: str, market: str) -> float:
    """A lot already delivered at the cluster `mandi` taken on to `market`: no farm leg, 0 at the mandi itself."""
    return 0.0 if market == mandi else haversine_km(MANDIS[mandi], coords(market)) * ROAD_FACTOR


# ---------------------------------------------------------------- building the snapshot (scripts/, tests)

def build_snapshot(df, crop: str = "maize") -> dict[str, Any]:
    """The snapshot dict from an Agmarknet frame (forecast.data.load). Deterministic: same data, same bytes."""
    import pandas as pd

    from bele.forecast.data import market_series

    k = df[df["state"] == STATE]
    last_date = k["date"].max()
    recent = k[k["date"] > last_date - pd.Timedelta(days=C.MARKET_ARRIVALS_DAYS)]
    arrivals = recent.groupby("market")["arrivals_t"].sum()
    top = [m for m in arrivals.sort_values(ascending=False, kind="mergesort").index if m not in MANDIS]
    top = top[:C.MARKET_BIG_YARDS_TOP]
    wanted = list(MANDIS) + [m for m in NAMED_YARDS if m not in MANDIS] + [m for m in top if m not in NAMED_YARDS]
    cutoff = last_date - pd.Timedelta(days=C.MARKET_WINDOW_DAYS)
    rows, absent = [], []
    for m in wanted:
        mk = k[k["market"] == m]
        if mk.empty or mk["date"].max() < cutoff:
            absent.append({"market": m, "last_report_date": mk["date"].max().date().isoformat() if not mk.empty else None})
            continue
        if coords(m) is None:
            raise KeyError(f"no town-centre coordinates for {m}: add them to market.YARD_COORDS with their source")
        s = market_series(df, STATE, m).dropna()
        lat, lon = coords(m)
        arr = float(arrivals.get(m, 0.0))
        rows.append({"market": m, "district": str(mk["district"].iloc[-1]),
                     "group": "cluster" if m in MANDIS else ("named" if m in NAMED_YARDS else "top_arrivals"),
                     "modal_price_per_qtl": round(float(s.iloc[-1]), 2), "price_week_of": s.index[-1].date().isoformat(),
                     "last_report_date": mk["date"].max().date().isoformat(),
                     "arrivals_52w_t": round(arr, 1), "big": arr >= C.MARKET_BIG_MIN_ARRIVALS_T,
                     "lat": lat, "lon": lon})
    return {"crop": crop, "state": STATE, "source": SOURCE, "real": True,
            "week_of": max(r["price_week_of"] for r in rows), "data_last_date": last_date.date().isoformat(),
            "window_days": C.MARKET_WINDOW_DAYS,
            "price_rule": "arrivals-weighted modal price of the yard's last week in the data, week labelled by its Sunday",
            "big_rule": f"at least {C.MARKET_BIG_MIN_ARRIVALS_T:,.0f} t of {crop} arrivals in the last 52 weeks of the data",
            "coordinates_source": COORDS_SOURCE, "markets": rows, "looked_for_but_absent": absent}


def dumps(snap: dict[str, Any]) -> str:
    return json.dumps(snap, indent=1, ensure_ascii=False) + "\n"


def snapshot_path(crop: str) -> Path:
    return SNAPSHOT_DIR / f"market_snapshot_{crop}.json"


def load_snapshot(crop: str) -> dict[str, Any] | None:
    """The snapshot for a crop, or None when there is none (no market data for that crop): the committed 2017 one,
    or with live prices on (BELE_LIVE_PRICES=1) the one bele.forecast.live built from data.gov.in over the same
    yards. If that file is missing or unreadable the committed one is returned."""
    p = snapshot_path(crop)
    if crop not in C.CROPS or not p.is_file():
        return None
    from bele.forecast import live

    if live.enabled():  # the same yards on this week's prices, when the live layer has built it (never raises)
        snap = live.read_snapshot(SNAPSHOT_DIR, crop)
        if snap:
            return snap
    return json.loads(p.read_text())
