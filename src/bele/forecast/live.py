"""Recent and live Agmarknet prices from data.gov.in, so the price screens and the forecast reach today.

Two government resources, both published by the Directorate of Marketing and Inspection under the Government Open
Data License India:

  HISTORY  35985678-0d79-46b4-9ed6-6f13308a1d24  "Variety-wise Daily Market Prices Data of Commodity". Has a date
           and a market filter. Used once (scripts/fetch_recent_prices.py) to bring the 18 yards from the end of the
           2008 to 2017 mirror up to the day of the fetch. The result is committed under data/recent/<crop>/.
  DAILY    9ef84268-d588-465a-a308-a864a43d0070  "Current Daily Price of Various Commodities from Various Markets
           (Mandi)". Today's rows only, no history. Asked at most once every REFRESH_HOURS while the app runs; every
           answer is appended to a disk cache (data/live/<crop>/daily.csv), so the days pile up from now on.

The key is read from DATA_GOV_IN_API_KEY (DATA_GOV_IN_KEY is accepted too). With no key in the environment the
sample key that data.gov.in itself publishes in its API documentation is used; it answers 10 rows a call, so the
calls are paged. A key never goes into a stored row, a log line or a response.

The order when something fails, and nothing ever raises out of here:
  1. the live answer of this hour
  2. the disk cache of earlier live answers (data/live)
  3. the committed recent history (data/recent)
  4. the pinned 2008 to 2017 mirror alone
Whatever was used, `status()` says which, and the screens print the real date of the newest price.

What the new data lacks: arrivals. The mirror carries tonnes per row, these resources do not, so varieties of a day
weigh the same (the rule forecast.data.market_series already applies to a missing arrival figure).
"""

from __future__ import annotations

import csv
import json
import logging
import os
import threading
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

log = logging.getLogger("bele.live")

HISTORY_RESOURCE = "35985678-0d79-46b4-9ed6-6f13308a1d24"
DAILY_RESOURCE = "9ef84268-d588-465a-a308-a864a43d0070"
API = "https://api.data.gov.in/resource/"
HISTORY_PAGE = "https://www.data.gov.in/resource/variety-wise-daily-market-prices-data-commodity"
DAILY_PAGE = "https://www.data.gov.in/resource/current-daily-price-various-commodities-various-markets-mandi"
LICENCE = "Government Open Data License India"
PUBLISHER = "Directorate of Marketing and Inspection, Ministry of Agriculture and Farmers Welfare"

SAMPLE_KEY = "579b464db66ec23bdd000001cdd3946e44ce4aad7209ff7b23ac571b"
"""The sample key data.gov.in prints in its own API documentation for every resource. Public, 10 rows a call."""

STATE = "Karnataka"
COMMODITY = {"maize": "Maize"}
REFRESH_HOURS = 6.0
"""[ours] The daily resource is updated once a day; asking every six hours catches the update without waste."""
TIMEOUT_S = 12.0
HEADERS = {"User-Agent": "mandi-price-reader/1.0", "Accept": "application/json"}
"""api.data.gov.in does not answer a request that carries a Python library's default User-Agent (python-httpx and
python-requests: read timeout every time; a named client: under a second. Measured 17 Dec 2026). So the client names
itself, generically: nothing of the project or its users is in the request."""
MAX_PAGES = 60

# The 18 yards under the names of the 2008 to 2017 Agmarknet files. During 2025 and 2026 Agmarknet renamed most yards
# to "<town> APMC" and some towns to their official spelling. Read from the two resources on 17 Dec 2026.
RENAMED = {
    "Bengaluru": "Bangalore", "Bangalore": "Bangalore",
    "Hubballi": "Hubli (Amaragol)",  # [assumed] the Hubballi APMC yard is the Amaragol yard
    "Ballari": "Bellary", "Bellary": "Bellary",
    "Mysuru": "Mysore (Bandipalya)",  # [assumed] the Mysuru APMC yard is the Bandipalya yard
}
YARDS = ("Davangere", "Harihara", "Honnali", "Shimoga", "Shikaripura", "H.B. Halli", "Harappana Halli", "Bangalore",
         "Hubli (Amaragol)", "Gadag", "Haveri", "Ranebennur", "Chitradurga", "Bellary", "Mysore (Bandipalya)",
         "Hanagal", "Hirekerur", "Kottur")
NAMES_AS_REPORTED = {
    "Bangalore": ("Bangalore", "Bangalore APMC", "Bengaluru APMC"),
    "Hubli (Amaragol)": ("Hubli (Amaragol)", "Hubli (Amaragol) APMC", "Hubballi APMC", "APMC Hubballi"),
    "Bellary": ("Bellary", "Bellary APMC", "Ballari APMC"),
    "Mysore (Bandipalya)": ("Mysore (Bandipalya)", "Mysore (Bandipalya) APMC", "Mysuru APMC"),
}

NOT_GRAIN_VARIETIES = ("popcorn", "sweet corn", "pro agro 4212")
"""Rows left out (a variety whose name starts with one of these): popcorn and sweet corn are a different product at two to three times the grain price (Bengaluru,
16 Dec 2026: popcorn 9,250 beside grain 3,500), and "Pro Agro 4212" is a seed hybrid's name reported at seed prices
(Bangalore, 27 May 2026: 5,000 beside 2,400). With no arrivals to weigh by, one such row would double a yard's day."""

CSV_COLS = ("State", "District", "Market", "Commodity", "Variety", "Grade", "Arrival_Date", "Min_x0020_Price",
            "Max_x0020_Price", "Modal_x0020_Price", "Market_As_Reported")


def canonical(market: str) -> str | None:
    """A reported market name -> the yard's name in the 2008 to 2017 files, or None when it is not one of the 18."""
    m = " ".join(str(market or "").split())
    if m.startswith("APMC "):
        m = m[5:]
    if m.endswith(" APMC"):
        m = m[:-5]
    m = RENAMED.get(m, m)
    return m if m in YARDS else None


def names_as_reported(yard: str) -> tuple[str, ...]:
    return NAMES_AS_REPORTED.get(yard, (yard, f"{yard} APMC"))


def api_key() -> tuple[str, str]:
    """(key, what it is). Never log the first element."""
    k = os.environ.get("DATA_GOV_IN_API_KEY") or os.environ.get("DATA_GOV_IN_KEY")
    return (k.strip(), "own key (DATA_GOV_IN_API_KEY)") if k and k.strip() else (SAMPLE_KEY, "data.gov.in public sample key")


def _f(x: Any) -> float | None:
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return v if v == v else None


def _day(s: Any) -> date | None:
    try:
        d, m, y = (int(x) for x in str(s).strip().split("/"))
        return date(y, m, d)
    except (ValueError, TypeError):
        return None


def clean(rec: dict, crop: str) -> dict | None:
    """One API record (either resource: lower-case or capitalised field names) -> a CSV row, or None when it is not
    grain of this crop at one of the 18 yards with a usable price and date."""
    g = lambda *ks: next((rec[k] for k in ks if k in rec and rec[k] not in (None, "")), None)  # noqa: E731
    if str(g("state", "State") or "").strip() != STATE or str(g("commodity", "Commodity") or "").strip() != COMMODITY[crop]:
        return None
    reported = " ".join(str(g("market", "Market") or "").split())
    yard = canonical(reported)
    d = _day(g("arrival_date", "Arrival_Date"))
    modal = _f(g("modal_price", "Modal_Price", "Modal_x0020_Price"))
    variety = str(g("variety", "Variety") or "").strip()
    if yard is None or d is None or modal is None or modal <= 0 or variety.lower().startswith(NOT_GRAIN_VARIETIES):
        return None
    if d > datetime.now(timezone.utc).date() + timedelta(days=1):
        return None  # a date in the future is a typing slip at the yard, not a price
    lo, hi = _f(g("min_price", "Min_Price", "Min_x0020_Price")), _f(g("max_price", "Max_Price", "Max_x0020_Price"))
    num = lambda v: "" if v is None else (str(int(v)) if v == int(v) else str(v))  # noqa: E731
    return {"State": STATE, "District": str(g("district", "District") or "").strip(), "Market": yard,
            "Commodity": COMMODITY[crop], "Variety": variety, "Grade": str(g("grade", "Grade") or "").strip(),
            "Arrival_Date": d.strftime("%d/%m/%Y"), "Min_x0020_Price": num(lo), "Max_x0020_Price": num(hi),
            "Modal_x0020_Price": num(modal), "Market_As_Reported": reported}


def _key(r: dict) -> tuple:
    d = _day(r["Arrival_Date"])
    return (d, r["Market"], r["Variety"], r["Grade"], r["Market_As_Reported"])


def read_csv(path: Path) -> list[dict]:
    if not path.is_file():
        return []
    with path.open(newline="", encoding="utf-8") as f:
        return [r for r in csv.DictReader(f) if _day(r.get("Arrival_Date")) is not None]


def write_csv(path: Path, rows: list[dict]) -> int:
    """Rows de-duplicated on (day, yard, variety, grade, reported name), sorted, written through a temp file so a
    reader never sees half a file. Returns how many rows the file holds."""
    uniq = {_key(r): r for r in rows}
    out = [uniq[k] for k in sorted(uniq)]
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with tmp.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=CSV_COLS, extrasaction="ignore", lineterminator="\n")
        w.writeheader()
        w.writerows(out)
    os.replace(tmp, path)
    return len(out)


def get_page(resource: str, params: dict[str, str], key: str, timeout: float = TIMEOUT_S) -> dict:
    """One call. The key goes only into the request; an error message has it blanked."""
    import httpx

    try:
        r = httpx.get(API + resource, params={"api-key": key, "format": "json", **params}, timeout=timeout,
                      headers=HEADERS)
        r.raise_for_status()
        return r.json()
    except Exception as e:  # noqa: BLE001
        raise RuntimeError(f"{type(e).__name__}: {str(e).replace(key, '<key>')[:160]}") from None


def fetch_daily(crop: str = "maize", key: str | None = None, timeout: float = TIMEOUT_S) -> dict[str, Any]:
    """Today's rows of the daily resource for the state and crop, paged (the sample key answers 10 a call).
    Returns {"rows": cleaned rows of the 18 yards, "reported": rows the resource holds, "calls": n, "updated": str}."""
    key = key or api_key()[0]
    rows, calls, total, updated, offset = [], 0, None, None, 0
    while calls < MAX_PAGES:
        d = get_page(DAILY_RESOURCE, {"limit": "1000", "offset": str(offset), "filters[state.keyword]": STATE,
                                      "filters[commodity]": COMMODITY[crop]}, key, timeout)
        calls += 1
        recs = d.get("records") or []
        total = int(d.get("total") or 0)
        updated = d.get("updated_date") or updated
        rows += [c for c in (clean(r, crop) for r in recs) if c]
        offset += len(recs)
        if not recs or offset >= total:
            break
    return {"rows": rows, "reported": total or 0, "calls": calls, "updated": updated}


# ---------------------------------------------------------------- the files on disk

def recent_dir(data_dir: Path, crop: str) -> Path:
    return Path(data_dir) / "recent" / crop


def live_dir(data_dir: Path, crop: str) -> Path:
    return Path(data_dir) / "live" / crop


def enabled() -> bool:
    """Live prices are on only when asked for (BELE_LIVE_PRICES=1; bele.seed.create_seeded_app, the prototype's entry
    point, asks by default). Tests and the eval scripts build the app without it and keep their pinned 2017 figures."""
    return os.environ.get("BELE_LIVE_PRICES") == "1"


def extra_files(data_dir: Path, crop: str) -> list[Path]:
    """The CSV files that extend the mirror: the committed recent history, then the live cache. Empty when off."""
    if not enabled() or crop not in COMMODITY:
        return []
    out = sorted(recent_dir(data_dir, crop).glob("*.csv")) if recent_dir(data_dir, crop).is_dir() else []
    live = live_dir(data_dir, crop) / "daily.csv"
    return out + ([live] if live.is_file() else [])


_lock = threading.Lock()
_state: dict[str, dict[str, Any]] = {}


def refresh(data_dir: Path, crop: str = "maize", force: bool = False) -> dict[str, Any]:
    """Ask the daily resource (at most once every REFRESH_HOURS unless forced), append the answer to the live cache.
    Never raises: a failure is written into the returned state and the cache on disk stays as it was."""
    if crop not in COMMODITY:
        return {"ok": False, "error": f"no Agmarknet commodity name verified for {crop}"}
    with _lock:
        st = _state.setdefault(crop, {})
        now = time.time()
        if not force and st.get("asked_at") and now - st["asked_at"] < REFRESH_HOURS * 3600:
            return st
        st["asked_at"] = now
        st["asked_at_utc"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
        st["key"] = api_key()[1]
        path = live_dir(data_dir, crop) / "daily.csv"
        try:
            got = fetch_daily(crop)
            old = read_csv(path)
            n = write_csv(path, old + got["rows"]) if (got["rows"] or old) else 0
            days = sorted({_day(r["Arrival_Date"]) for r in got["rows"]})
            st.update(ok=True, error=None, calls=got["calls"], rows_reported=got["reported"],
                      rows_kept=len(got["rows"]), cache_rows=n, resource_updated=got["updated"],
                      newest_day=days[-1].isoformat() if days else None)
        except Exception as e:  # noqa: BLE001  the cache and the committed history still stand
            st.update(ok=False, error=str(e)[:200])
            log.warning("live prices: daily resource not read (%s); using what is on disk", st["error"])
        return st


def status(data_dir: Path, crop: str = "maize") -> dict[str, Any]:
    """What the price screens are standing on, for /api/meta and the research status: no key in it."""
    rec = [r for p in (sorted(recent_dir(data_dir, crop).glob("*.csv")) if recent_dir(data_dir, crop).is_dir() else [])
           for r in read_csv(p)]
    live = read_csv(live_dir(data_dir, crop) / "daily.csv")
    last = lambda rows: max((_day(r["Arrival_Date"]) for r in rows), default=None)  # noqa: E731
    lr, ll = last(rec), last(live)
    newest = max((d for d in (lr, ll) if d), default=None)
    st = dict(_state.get(crop) or {})
    st.pop("asked_at", None)
    if not enabled():
        using = "pinned 2008 to 2017 mirror only (live prices are off)"
    elif ll and (lr is None or ll >= lr):
        using = "live answer of the daily resource" if st.get("ok") else "disk cache of earlier live answers"
    elif lr:
        using = "committed recent history (the daily resource added nothing newer)"
    else:
        using = "pinned 2008 to 2017 mirror only"
    return {"enabled": enabled(), "using": using, "newest_price_day": newest.isoformat() if newest else None,
            "recent_history": {"rows": len(rec), "last_day": lr.isoformat() if lr else None,
                               "resource": HISTORY_RESOURCE, "page": HISTORY_PAGE},
            "live_cache": {"rows": len(live), "last_day": ll.isoformat() if ll else None,
                           "resource": DAILY_RESOURCE, "page": DAILY_PAGE},
            "last_refresh": st or None, "key": api_key()[1], "refresh_hours": REFRESH_HOURS,
            "publisher": PUBLISHER, "licence": LICENCE,
            "left_out": f"varieties that are not grain: {', '.join(NOT_GRAIN_VARIETIES)}",
            "no_arrivals": "these resources carry no arrivals: varieties of a day weigh the same"}


def provenance_json(rows: list[dict], fetched_at: str, key_kind: str, per_yard: dict[str, Any]) -> str:
    days = sorted(_day(r["Arrival_Date"]) for r in rows)
    return json.dumps({
        "what": "Agmarknet maize modal prices, Karnataka, the 18 yards of Bele's market snapshot",
        "resource": HISTORY_RESOURCE, "resource_page": HISTORY_PAGE, "api": API + HISTORY_RESOURCE,
        "publisher": PUBLISHER, "licence": LICENCE, "fetched_at_utc": fetched_at, "key": key_kind,
        "rows": len(rows), "first_day": days[0].isoformat() if days else None,
        "last_day": days[-1].isoformat() if days else None,
        "market_names": "Market is the yard's name in the 2008 to 2017 files; Market_As_Reported is what the API said",
        "left_out": list(NOT_GRAIN_VARIETIES), "per_yard": per_yard}, indent=1) + "\n"


# ---------------------------------------------------------------- this week's where-to-sell snapshot

MIRROR_LAST_DAY = date(2017, 6, 22)
"""The last Karnataka maize day of the 2008 to 2017 mirror (data_last_date of the committed snapshot)."""
WINDOW_DAYS = 28
"""constants.MARKET_WINDOW_DAYS: a yard with no price in the last 28 days of the data is left out, not carried."""


def all_rows(data_dir: Path, crop: str) -> list[dict]:
    rows: dict[tuple, dict] = {}
    for p in extra_files(Path(data_dir), crop):
        try:
            for r in read_csv(p):
                rows[_key(r)] = r
        except Exception:  # noqa: BLE001  a damaged file is skipped: the other one still stands
            continue
    return list(rows.values())


def daily_by_yard(rows: list[dict]) -> dict[str, dict[date, float]]:
    """One figure per yard and day: the mean of that day's variety rows (no arrivals to weigh by), after the loader's
    row rule (a positive modal price inside min x 0.5 .. max x 2 when both are given)."""
    acc: dict[str, dict[date, list[float]]] = {}
    for r in rows:
        d, modal = _day(r["Arrival_Date"]), _f(r["Modal_x0020_Price"])
        lo, hi = _f(r.get("Min_x0020_Price")), _f(r.get("Max_x0020_Price"))
        if d is None or modal is None or modal <= 0:
            continue
        if lo is not None and hi is not None and not (lo * 0.5 <= modal <= hi * 2):
            continue
        acc.setdefault(r["Market"], {}).setdefault(d, []).append(modal)
    return {m: {d: sum(v) / len(v) for d, v in days.items()} for m, days in acc.items()}


def build_snapshot(data_dir: Path, crop: str = "maize") -> dict[str, Any] | None:
    """The committed snapshot's yards on the newest prices in the recent and live files. Same price rule (the mean of
    the yard's daily figures in the Monday to Sunday week of its last report), but a week is labelled by its last day
    WITH a price, never by a Sunday that has not come yet. Group, coordinates and the 52 week arrivals stay those of
    the committed snapshot (the new resources carry no arrivals), and are labelled so. None when there is nothing
    newer than the mirror."""
    data_dir = Path(data_dir)
    base = json.loads((data_dir / f"market_snapshot_{crop}.json").read_text())
    by = daily_by_yard(all_rows(data_dir, crop))
    last = max((d for days in by.values() for d in days), default=None)
    if last is None or last <= MIRROR_LAST_DAY:
        return None
    cutoff = last - timedelta(days=WINDOW_DAYS)
    rows, absent = [], list(base.get("looked_for_but_absent", []))
    for m in base["markets"]:
        days = by.get(m["market"], {})
        mine = max(days, default=None)
        if mine is None or mine < cutoff:
            absent.append({"market": m["market"], "last_report_date": mine.isoformat() if mine else m["last_report_date"]})
            continue
        monday = mine - timedelta(days=mine.weekday())
        week = [p for d, p in days.items() if monday <= d <= mine]
        rows.append({**m, "modal_price_per_qtl": round(sum(week) / len(week), 2), "price_week_of": mine.isoformat(),
                     "last_report_date": mine.isoformat(), "days_in_week": len(week)})
    if not rows:
        return None
    return {**{k: base[k] for k in ("crop", "state", "real", "window_days", "coordinates_source")},
            "source": "Agmarknet modal price, data.gov.in", "live": True,
            "week_of": max(r["price_week_of"] for r in rows), "data_last_date": last.isoformat(),
            "price_rule": ("mean of the yard's daily modal prices in the week of its last report; the date on a row is "
                           "that last report day"),
            "big_rule": base["big_rule"] + f" (arrivals as of {base['data_last_date']}: the daily feed carries none)",
            "resources": {"history": HISTORY_PAGE, "daily": DAILY_PAGE}, "publisher": PUBLISHER, "licence": LICENCE,
            "markets": rows, "looked_for_but_absent": absent}


def snapshot_file(data_dir: Path, crop: str) -> Path:
    return live_dir(data_dir, crop) / "market_snapshot.json"


_snap_cache: dict[str, tuple[float, dict]] = {}


def read_snapshot(data_dir: Path, crop: str) -> dict[str, Any] | None:
    """The live snapshot from disk (re-read only when the file changes), or None. Never raises."""
    p = snapshot_file(Path(data_dir), crop)
    try:
        mt = p.stat().st_mtime
        hit = _snap_cache.get(str(p))
        if hit and hit[0] == mt:
            return hit[1]
        snap = json.loads(p.read_text())
        if not (snap.get("markets") and snap.get("week_of") and snap.get("data_last_date")):
            return None
        _snap_cache[str(p)] = (mt, snap)
        return snap
    except Exception:  # noqa: BLE001  no file, half a file, bad JSON: the committed snapshot is used
        return None


def bring_up(data_dir: Path, crop: str = "maize", force: bool = False) -> dict[str, Any]:
    """Ask the daily resource, then rebuild this week's snapshot from whatever is on disk. Never raises: with the
    network down the snapshot is built from the cache and the committed recent history; with those gone too no live
    snapshot is written and every reader falls back to the committed 2017 one."""
    if not enabled():
        return {"enabled": False}
    st = refresh(Path(data_dir), crop, force=force)
    try:
        snap = build_snapshot(Path(data_dir), crop)
        if snap:
            p = snapshot_file(Path(data_dir), crop)
            p.parent.mkdir(parents=True, exist_ok=True)
            tmp = p.with_suffix(".json.tmp")
            tmp.write_text(json.dumps(snap, indent=1, ensure_ascii=False) + "\n")
            os.replace(tmp, p)
    except Exception as e:  # noqa: BLE001
        log.warning("live prices: snapshot not rebuilt (%s)", str(e)[:160])
    return st


listeners: list = []
"""Called (no arguments) after each background refresh, so a running app can take the new prices into its price book
and its forecast without a restart (api/app.py registers one). A listener that fails is logged and skipped."""
_started = False


def start_background(data_dir: Path, crop: str = "maize") -> None:
    """One daemon thread per process: every REFRESH_HOURS ask again and rebuild the snapshot."""
    global _started
    if _started or not enabled():
        return
    _started = True

    def loop() -> None:
        while True:
            time.sleep(REFRESH_HOURS * 3600)
            bring_up(data_dir, crop, force=True)
            for fn in list(listeners):
                try:
                    fn()
                except Exception as e:  # noqa: BLE001  prices on screen stay as they were
                    log.warning("live prices: a listener failed (%s)", str(e)[:160])

    threading.Thread(target=loop, daemon=True, name="bele-live-prices").start()
