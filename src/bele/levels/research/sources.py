"""Price sources for the research level. Each has `name`, `real`, `url`, `status()` and `fetch(crop, day)`.

`fetch` returns a Fetch: the day's observations, one per market (variety rows already folded into one daily figure by
`fold_day`, the same rule as forecast.data.market_series), plus what it cost (http calls, bytes over the network, bytes
read from disk). A source that cannot run says why in its status and returns nothing; it never makes a price up.

  agmarknet_mirror  the downloaded Agmarknet history under data/raw/<crop> (github.com/iancovert/Agmarknet), real.
                    This is the prototype's cached snapshot: the newest day in it is the research "today" (F10).
  data_gov_in       the data.gov.in daily Agmarknet resource. Runs only with DATA_GOV_IN_KEY in the environment;
                    otherwise its status is "not run: no key". The key goes only into the request, never into a
                    stored URL, a log or a response.

e-NAM and the Karnataka state site have no adapter: params.SOURCES_CHECKED says what was found and when.
"""

from __future__ import annotations

import math
import os
from dataclasses import dataclass, field
from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import Any

from bele.levels.research import params as P

STATE = "Karnataka"


@dataclass
class Fetch:
    rows: list[dict] = field(default_factory=list)  # market, district, modal, min, max, arrivals_t, source_url
    http_calls: int = 0
    bytes: int = 0
    disk_bytes: int = 0
    status: str = "ok"


def _num(x: Any) -> float | None:
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(v) else v


def keep_row(modal: float | None, lo: float | None, hi: float | None) -> bool:
    """forecast.data.load's row rule: a positive modal price, and inside min x 0.5 .. max x 2 when both are given."""
    if modal is None or modal <= 0:
        return False
    if lo is None or hi is None:
        return True
    return lo * 0.5 <= modal <= hi * 2


def fold_day(rows: list[dict]) -> dict[str, dict]:
    """Variety rows of one day -> one observation per market. Modal: weighted by arrivals (missing arrivals weigh 1,
    tiny ones 0.01), exactly forecast.data.market_series's daily step. Min: the lowest min; max: the highest max;
    arrivals: the sum of the reported ones (None when none was reported)."""
    out: dict[str, dict] = {}
    for r in rows:
        if not keep_row(r["modal"], r.get("min"), r.get("max")):
            continue
        a = r.get("arrivals_t")
        w = max(1.0 if a is None else a, 0.01)
        o = out.setdefault(r["market"], {"market": r["market"], "district": r.get("district"), "wp": 0.0, "w": 0.0,
                                         "min": None, "max": None, "arrivals_t": None, "varieties": 0,
                                         "source_url": r.get("source_url")})
        o["wp"] += r["modal"] * w
        o["w"] += w
        o["varieties"] += 1
        if r.get("min") is not None:
            o["min"] = r["min"] if o["min"] is None else min(o["min"], r["min"])
        if r.get("max") is not None:
            o["max"] = r["max"] if o["max"] is None else max(o["max"], r["max"])
        if a is not None:
            o["arrivals_t"] = a if o["arrivals_t"] is None else o["arrivals_t"] + a
    for o in out.values():
        o["modal"] = o.pop("wp") / o.pop("w")
    return out


FOLD_METHOD = "reported: the source's variety rows that day, modal weighted by arrivals"


# ---------------------------------------------------------------- the downloaded Agmarknet history

class AgmarknetMirror:
    name = "agmarknet_mirror"
    real = True
    url = P.MIRROR_URL

    def __init__(self, raw_dir: Path) -> None:
        self.raw_dir = Path(raw_dir)

    def _file(self, crop: str, year: int) -> Path:
        return self.raw_dir / crop / f"{year}.csv"

    def status(self, crop: str = "maize") -> str:
        folder = self.raw_dir / crop
        if not (folder.exists() and any(folder.glob("*.csv"))):
            return f"not run: no downloaded history under data/raw/{crop}"
        return "ok"

    def last_date(self, crop: str) -> date | None:
        folder = self.raw_dir / crop
        files = sorted(folder.glob("*.csv")) if folder.exists() else []
        if not files:
            return None
        return _frame(str(files[-1]), crop)["date"].max().date()

    def fetch(self, crop: str, day: date) -> Fetch:
        st = self.status(crop)
        if st != "ok":
            return Fetch(status=st)
        f = self._file(crop, day.year)
        if not f.is_file():
            return Fetch(status=f"no file for {day.year}")
        import pandas as pd

        df = _frame(str(f), crop)
        d = df[(df["state"] == STATE) & (df["date"] == pd.Timestamp(day))]
        src = f"{P.MIRROR_URL} ({crop}/{f.name})"
        rows = [{"market": r.market, "district": r.district, "modal": _num(r.modal_price), "min": _num(r.min_price),
                 "max": _num(r.max_price), "arrivals_t": _num(r.arrivals_t), "source_url": src}
                for r in d.itertuples(index=False)]
        return Fetch(rows=list(fold_day(rows).values()), disk_bytes=f.stat().st_size)


@lru_cache(maxsize=4)
def _frame(path: str, crop: str):
    """One yearly mirror file, read once per process (forecast.data._read_one: same columns, same date parsing)."""
    from bele.forecast.data import _read_one

    df = _read_one(Path(path), crop)
    return df.dropna(subset=["date", "modal_price"])


# ---------------------------------------------------------------- data.gov.in, the daily Agmarknet resource

_ALIASES = {
    "state": ("State", "state"), "district": ("District", "district"), "market": ("Market", "market"),
    "commodity": ("Commodity", "commodity"), "variety": ("Variety", "variety"),
    "arrival_date": ("Arrival_Date", "arrival_date"),
    "min": ("Min_x0020_Price", "min_price", "Min Price"), "max": ("Max_x0020_Price", "max_price", "Max Price"),
    "modal": ("Modal_x0020_Price", "modal_price", "Modal Price"),
}


def _pick(rec: dict, name: str) -> Any:
    for k in _ALIASES[name]:
        if k in rec:
            return rec[k]
    return None


def parse_data_gov_in(records: list[dict], crop: str, day: date, markets: set[str]) -> list[dict]:
    """The resource's records for one day -> folded observations for our markets. Accepts the documented field names
    (params.DATA_GOV_IN_FIELDS) and the lower-case JSON spelling. The resource has no arrivals field, so every variety
    weighs 1. Rows of another state, commodity, date or market are dropped."""
    want = P.COMMODITY_NAME.get(crop)
    rows = []
    for rec in records:
        if str(_pick(rec, "state") or "").strip() != STATE or str(_pick(rec, "commodity") or "").strip() != want:
            continue
        try:
            d, m, y = (int(x) for x in str(_pick(rec, "arrival_date") or "").strip().split("/"))
            if date(y, m, d) != day:
                continue
        except ValueError:
            continue
        market = str(_pick(rec, "market") or "").strip()
        if market not in markets:
            continue
        rows.append({"market": market, "district": str(_pick(rec, "district") or "").strip() or None,
                     "modal": _num(_pick(rec, "modal")), "min": _num(_pick(rec, "min")), "max": _num(_pick(rec, "max")),
                     "arrivals_t": None, "source_url": P.DATA_GOV_IN_API})
    return list(fold_day(rows).values())


class DataGovIn:
    name = "data_gov_in"
    real = True
    url = P.DATA_GOV_IN_PAGE

    def __init__(self, markets: set[str], key: str | None = None, timeout: float = 20.0) -> None:
        self.markets, self._key, self.timeout = markets, key, timeout

    def _api_key(self) -> str | None:
        return self._key or os.environ.get("DATA_GOV_IN_KEY") or None

    def status(self, crop: str = "maize") -> str:
        if not self._api_key():
            return "not run: no key"
        if crop not in P.COMMODITY_NAME:
            return f"not run: Agmarknet commodity name for {crop} not verified"
        return "ok"

    def fetch(self, crop: str, day: date) -> Fetch:
        st = self.status(crop)
        if st != "ok":
            return Fetch(status=st)
        import httpx

        params = {"api-key": self._api_key(), "format": "json", "limit": "1000", "offset": "0",
                  "filters[state]": STATE, "filters[commodity]": P.COMMODITY_NAME[crop],
                  "filters[arrival_date]": day.strftime("%d/%m/%Y")}
        out = Fetch()
        try:
            r = httpx.get(P.DATA_GOV_IN_API, params=params, timeout=self.timeout)
            out.http_calls, out.bytes = 1, len(r.content)
            if r.status_code != 200:
                out.status = f"error: HTTP {r.status_code}"
                return out
            out.rows = parse_data_gov_in(r.json().get("records") or [], crop, day, self.markets)
        except Exception as e:  # noqa: BLE001  a failing source is a status, never a crash and never a guess
            msg = str(e).replace(self._api_key() or "\0", "<key>")
            out.status = f"error: {type(e).__name__}: {msg[:120]}"
        return out


# ---------------------------------------------------------------- data.gov.in rows already on disk (live prices)

class DataGovInFiles:
    """The data.gov.in rows bele.forecast.live keeps on disk: the committed recent history (data/recent/<crop>) and
    the cache of the daily resource (data/live/<crop>/daily.csv). Used in place of DataGovIn when live prices are on
    (BELE_LIVE_PRICES=1): the network is asked by the live layer a few times a day, never by a research run, so a run
    cannot hang or fail on it. No arrivals in these rows: varieties of a day weigh the same."""

    name = "data_gov_in"
    real = True

    def __init__(self, data_dir: Path) -> None:
        from bele.forecast import live

        self.data_dir, self.live, self.url = Path(data_dir), live, live.DAILY_PAGE
        self._at: tuple | None = None
        self._by_day: dict[date, list[dict]] = {}

    def _load(self, crop: str) -> dict[date, list[dict]]:
        files = self.live.extra_files(self.data_dir, crop)
        stamp = (crop, tuple((str(f), f.stat().st_mtime) for f in files if f.is_file()))
        if stamp != self._at:
            by: dict[date, list[dict]] = {}
            for r in self.live.all_rows(self.data_dir, crop):
                d = self.live._day(r["Arrival_Date"])
                src = self.live.DAILY_PAGE if d and d >= date.today() - self.live.timedelta(days=2) else self.live.HISTORY_PAGE
                by.setdefault(d, []).append({"market": r["Market"], "district": r.get("District") or None,
                                             "modal": _num(r["Modal_x0020_Price"]), "min": _num(r.get("Min_x0020_Price") or None),
                                             "max": _num(r.get("Max_x0020_Price") or None), "arrivals_t": None,
                                             "source_url": src})
            self._at, self._by_day = stamp, by
        return self._by_day

    def status(self, crop: str = "maize") -> str:
        return "ok" if self._load(crop) else "not run: no data.gov.in rows on disk for this crop"

    def last_date(self, crop: str) -> date | None:
        return max(self._load(crop), default=None)

    def fetch(self, crop: str, day: date) -> Fetch:
        rows = self._load(crop).get(day, [])
        return Fetch(rows=list(fold_day(rows).values()), status="ok" if self._load(crop) else self.status(crop))
