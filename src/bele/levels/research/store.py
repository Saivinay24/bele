"""The research store: one row per crop, market and day (`price_obs`) and one row per daily run (`research_runs`), on
the app's own database. Shared by every user: a farmer, a buyer and the Cafe read the same rows.

An estimate can never be stored unlabelled: the table itself refuses a row with estimate = 1 and no method (CHECK),
and a real row also carries its method (how the source's variety rows became one daily figure).
"""

from __future__ import annotations

import json
from typing import Any

from sqlalchemy import text

PRICE_COLS = ("crop", "market", "district", "obs_date", "modal", "min", "max", "arrivals_t", "source", "source_url",
              "fetched_at", "estimate", "method")


class ResearchStore:
    def __init__(self, engine) -> None:
        self.engine = engine
        with engine.begin() as c:
            c.execute(text(
                "CREATE TABLE IF NOT EXISTS price_obs (id INTEGER PRIMARY KEY AUTOINCREMENT, crop TEXT NOT NULL, "
                "market TEXT NOT NULL, district TEXT, obs_date TEXT NOT NULL, modal REAL NOT NULL CHECK (modal > 0), "
                "min REAL, max REAL, arrivals_t REAL, source TEXT NOT NULL, source_url TEXT, fetched_at TEXT NOT NULL, "
                "estimate INTEGER NOT NULL CHECK (estimate IN (0, 1)), method TEXT NOT NULL CHECK (length(method) > 0), "
                "UNIQUE (crop, market, obs_date))"))
            c.execute(text(
                "CREATE TABLE IF NOT EXISTS research_runs (id INTEGER PRIMARY KEY AUTOINCREMENT, day TEXT NOT NULL, "
                "crop TEXT NOT NULL, started_at TEXT NOT NULL, seconds REAL NOT NULL, http_calls INTEGER NOT NULL, "
                "bytes INTEGER NOT NULL, disk_bytes INTEGER NOT NULL DEFAULT 0, rows_real INTEGER NOT NULL, "
                "rows_estimated INTEGER NOT NULL, rows_missing INTEGER NOT NULL, llm_tokens INTEGER NOT NULL, "
                "sources TEXT NOT NULL)"))

    # ------------------------------------------------------------ price_obs

    def get(self, crop: str, market: str, day: str) -> dict | None:
        with self.engine.begin() as c:
            r = c.execute(text(f"SELECT {', '.join(PRICE_COLS)} FROM price_obs WHERE crop = :c AND market = :m "
                               "AND obs_date = :d"), {"c": crop, "m": market, "d": day}).first()
        return self._row(r) if r else None

    def put(self, row: dict) -> str:
        """Insert one observation. Idempotent: an existing real row is never replaced; an existing estimate is
        replaced only by a real row (the report came in later). Returns "inserted", "upgraded" or "kept"."""
        if row["estimate"] and not row.get("method"):
            raise ValueError("an estimate is never stored without its method")
        old = self.get(row["crop"], row["market"], row["obs_date"])
        if old is not None and (not old["estimate"] or row["estimate"]):
            return "kept"
        args = {k: row.get(k) for k in PRICE_COLS}
        args["estimate"] = 1 if row["estimate"] else 0
        with self.engine.begin() as c:
            if old is not None:
                c.execute(text("DELETE FROM price_obs WHERE crop = :crop AND market = :market AND obs_date = :obs_date"),
                          args)
            c.execute(text(f"INSERT INTO price_obs ({', '.join(PRICE_COLS)}) VALUES "
                           f"({', '.join(':' + k for k in PRICE_COLS)})"), args)
        return "upgraded" if old is not None else "inserted"

    def rows(self, crop: str, *, market: str | None = None, since: str | None = None, until: str | None = None,
             real_only: bool = False) -> list[dict]:
        q, a = ["crop = :c"], {"c": crop}
        if market:
            q.append("market = :m"), a.update(m=market)
        if since:
            q.append("obs_date >= :s"), a.update(s=since)
        if until:
            q.append("obs_date <= :u"), a.update(u=until)
        if real_only:
            q.append("estimate = 0")
        with self.engine.begin() as c:
            rs = c.execute(text(f"SELECT {', '.join(PRICE_COLS)} FROM price_obs WHERE {' AND '.join(q)} "
                                "ORDER BY obs_date, market"), a).all()
        return [self._row(r) for r in rs]

    def counts(self, crop: str | None = None) -> dict[str, int]:
        w, a = ("WHERE crop = :c", {"c": crop}) if crop else ("", {})
        with self.engine.begin() as c:
            r = c.execute(text(f"SELECT SUM(estimate = 0), SUM(estimate = 1) FROM price_obs {w}"), a).first()
        return {"rows_real": int(r[0] or 0), "rows_estimated": int(r[1] or 0)}

    @staticmethod
    def _row(r) -> dict:
        d = dict(zip(PRICE_COLS, r))
        d["estimate"] = bool(d["estimate"])
        return d

    # ------------------------------------------------------------ research_runs

    def log_run(self, run: dict) -> None:
        with self.engine.begin() as c:
            c.execute(text(
                "INSERT INTO research_runs (day, crop, started_at, seconds, http_calls, bytes, disk_bytes, rows_real, "
                "rows_estimated, rows_missing, llm_tokens, sources) VALUES (:day, :crop, :started_at, :seconds, "
                ":http_calls, :bytes, :disk_bytes, :rows_real, :rows_estimated, :rows_missing, :llm_tokens, :sources)"),
                {**run, "sources": json.dumps(run["sources"], sort_keys=True)})

    def runs(self, crop: str | None = None, day: str | None = None) -> list[dict]:
        q, a = [], {}
        if crop:
            q.append("crop = :c"), a.update(c=crop)
        if day:
            q.append("day = :d"), a.update(d=day)
        where = f"WHERE {' AND '.join(q)}" if q else ""
        with self.engine.begin() as c:
            rs = c.execute(text(
                "SELECT day, crop, started_at, seconds, http_calls, bytes, disk_bytes, rows_real, rows_estimated, "
                f"rows_missing, llm_tokens, sources FROM research_runs {where} ORDER BY id"), a).all()
        keys = ("day", "crop", "started_at", "seconds", "http_calls", "bytes", "disk_bytes", "rows_real",
                "rows_estimated", "rows_missing", "llm_tokens", "sources")
        return [{**dict(zip(keys, r)), "sources": json.loads(r[-1])} for r in rs]

    def last_day(self, crop: str | None = None) -> str | None:
        w, a = ("WHERE crop = :c", {"c": crop}) if crop else ("", {})
        with self.engine.begin() as c:
            return c.execute(text(f"SELECT MAX(day) FROM research_runs {w}"), a).scalar()


def as_api(row: dict[str, Any]) -> dict[str, Any]:
    """One observation as the API returns it: money in rupees per quintal (the name says so), the labels kept."""
    out = {"obs_date": row["obs_date"], "modal_price_per_qtl": round(row["modal"], 2),
           "min_price_per_qtl": None if row["min"] is None else round(row["min"], 2),
           "max_price_per_qtl": None if row["max"] is None else round(row["max"], 2),
           "arrivals_t": None if row["arrivals_t"] is None else round(row["arrivals_t"], 2),
           "source": row["source"], "source_url": row["source_url"], "fetched_at": row["fetched_at"],
           "estimate": row["estimate"], "method": row["method"]}
    return out
