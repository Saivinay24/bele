"""Load Agmarknet price history into one tidy frame: date, state, district, market, commodity, modal price.

Two input shapes are supported, both with the official Agmarknet columns:
1. The public mirror github.com/iancovert/Agmarknet (headerless yearly CSVs, 2008 to mid 2017).
2. A data.gov.in / Agmarknet export with headers (State, District, Market, Commodity, Variety,
   Arrival_Date, Min_x0020_Price, Max_x0020_Price, Modal_x0020_Price or the plain names).
Swapping data sources touches only this file.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd

MIRROR_COLS = ["state", "district", "market", "variety", "group", "arrivals_t", "min_price", "max_price",
               "modal_price", "date"]

HEADER_ALIASES = {
    "state": ["State", "State Name", "state_name"],
    "district": ["District", "District Name", "district_name"],
    "market": ["Market", "Market Name", "market_center"],
    "commodity": ["Commodity", "commodity"],
    "variety": ["Variety", "variety"],
    "arrivals_t": ["Arrivals (Tonnes)", "arrivals_tonnes"],
    "min_price": ["Min_x0020_Price", "Min Price", "Min Price (Rs./Quintal)", "min_price"],
    "max_price": ["Max_x0020_Price", "Max Price", "Max Price (Rs./Quintal)", "max_price"],
    "modal_price": ["Modal_x0020_Price", "Modal Price", "Modal Price (Rs./Quintal)", "modal_price"],
    "date": ["Arrival_Date", "Reported Date", "report_date"],
}


def _read_one(path: Path, commodity: str) -> pd.DataFrame:
    head = pd.read_csv(path, nrows=1, header=None)
    first = [str(x) for x in head.iloc[0].tolist()]
    if any(name in first for names in HEADER_ALIASES.values() for name in names):
        df = pd.read_csv(path)
        rename = {}
        for std, names in HEADER_ALIASES.items():
            for n in names:
                if n in df.columns:
                    rename[n] = std
                    break
        df = df.rename(columns=rename)
    else:
        df = pd.read_csv(path, header=None, names=MIRROR_COLS)
    if "commodity" not in df.columns:
        df["commodity"] = commodity
    df["date"] = pd.to_datetime(df["date"], dayfirst=True, errors="coerce", format="mixed")
    for c in ("min_price", "max_price", "modal_price", "arrivals_t"):
        if c in df.columns:
            df[c] = pd.to_numeric(df[c], errors="coerce")
    return df


def recent_frames(data_dir: Path, commodity: str) -> list[pd.DataFrame]:
    """The data.gov.in rows that carry the history on from the mirror's last day (bele.forecast.live): the committed
    recent file and the live cache, as one frame without repeats. Empty when live prices are off (BELE_LIVE_PRICES),
    so tests and eval scripts read the pinned 2008 to 2017 mirror alone. A file that cannot be read is skipped."""
    from bele.forecast import live

    frames = []
    for f in live.extra_files(Path(data_dir), commodity):
        try:
            frames.append(_read_one(f, commodity))
        except Exception:  # noqa: BLE001  a damaged cache file must not take the price screens down
            continue
    if not frames:
        return []
    df = pd.concat(frames, ignore_index=True).dropna(subset=["date", "modal_price"])
    keys = [c for c in ("date", "state", "market", "variety", "Grade") if c in df.columns]
    return [df.drop_duplicates(subset=keys, keep="last")]


def load(folder: str | Path, commodity: str) -> pd.DataFrame:
    """All CSVs in `folder`, cleaned: valid dates, positive modal prices, inside min..max when given."""
    files = sorted(Path(folder).glob("*.csv"))
    if not files:
        raise FileNotFoundError(f"no CSV files in {folder}")
    frames = [_read_one(f, commodity) for f in files]
    folder = Path(folder)
    if folder.parent.name == "raw":  # the app's own history folder: data/raw/<crop>
        frames += recent_frames(folder.parents[1], commodity)
    df = pd.concat(frames, ignore_index=True)
    df = df.dropna(subset=["date", "modal_price"])
    df = df[df["modal_price"] > 0]
    if {"min_price", "max_price"} <= set(df.columns):
        ok = df["min_price"].isna() | df["max_price"].isna() | (
            (df["modal_price"] >= df["min_price"] * 0.5) & (df["modal_price"] <= df["max_price"] * 2)
        )
        df = df[ok]
    df["commodity"] = commodity
    return df.reset_index(drop=True)


def market_series(df: pd.DataFrame, state: str, market: str, freq: str = "W") -> pd.Series:
    """One market's modal price, resampled (weekly by default; mandis do not trade every day).
    Varieties are averaged weighted by arrivals when available. Gaps up to 3 periods are filled forward;
    longer gaps stay missing and break the backtest window rather than being invented."""
    m = df[(df["state"] == state) & (df["market"] == market)].copy()
    if m.empty:
        raise KeyError(f"no rows for {market}, {state}")
    w = m["arrivals_t"].fillna(1.0).clip(lower=0.01) if "arrivals_t" in m.columns else 1.0
    m["w"] = w
    m["wp"] = m["modal_price"] * m["w"]
    daily = m.groupby("date")[["wp", "w"]].sum()
    daily = daily["wp"] / daily["w"]
    s = daily.resample(freq).mean()
    return s.ffill(limit=3)


def coverage_table(df: pd.DataFrame, state: str) -> pd.DataFrame:
    """Markets in a state with how many weeks of data each has, for choosing backtest markets."""
    k = df[df["state"] == state]
    g = k.groupby("market").agg(rows=("modal_price", "size"), first=("date", "min"), last=("date", "max"))
    g["weeks"] = k.groupby("market")["date"].apply(lambda d: d.dt.to_period("W").nunique())
    return g.sort_values("weeks", ascending=False)


def usual_arrivals(df: pd.DataFrame, state: str, market: str, iso_week: int) -> dict | None:
    """What this yard usually receives in this week of the year, from its own history: the middle year and the
    quarter marks across years, in tonnes. A range, not a point, and None when fewer than 3 years report."""
    m = df[(df.state == state) & (df.market == market) & df.arrivals_t.notna()]
    if m.empty:
        return None
    m = m.assign(week=m.date.dt.isocalendar().week.astype(int), year=m.date.dt.year)
    by_year = m[m.week == iso_week].groupby("year").arrivals_t.sum()
    if len(by_year) < 3:
        return None
    q = by_year.quantile([0.25, 0.5, 0.75])
    return {"low_t": round(float(q.loc[0.25])), "mid_t": round(float(q.loc[0.5])), "high_t": round(float(q.loc[0.75])),
            "years": int(len(by_year)), "first_year": int(by_year.index.min()), "last_year": int(by_year.index.max())}
