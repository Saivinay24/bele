"""Tables of the retention level, on the app's own engine. Nothing here touches a case file: standing crops, the alerts
written on clock ticks, the last tick per item, and a count-only log of the advisor (no question text is kept)."""

from __future__ import annotations

import json
from typing import Any

from sqlalchemy import text

DDL = (
    "CREATE TABLE IF NOT EXISTS retention_crops (id INTEGER PRIMARY KEY AUTOINCREMENT, farmer_id TEXT NOT NULL, "
    "crop TEXT NOT NULL, acres REAL NOT NULL, harvest_date TEXT NOT NULL, home_mandi TEXT NOT NULL, "
    "village_cluster TEXT, created_at TEXT NOT NULL)",
    "CREATE TABLE IF NOT EXISTS retention_alerts (id INTEGER PRIMARY KEY AUTOINCREMENT, item TEXT NOT NULL, "
    "farmer_id TEXT NOT NULL, day TEXT NOT NULL, phase TEXT NOT NULL, data TEXT NOT NULL, made_at TEXT NOT NULL, "
    "UNIQUE (item, day))",
    "CREATE TABLE IF NOT EXISTS retention_ticks (item TEXT PRIMARY KEY, farmer_id TEXT NOT NULL, last_day TEXT NOT NULL, "
    "skipped INTEGER NOT NULL DEFAULT 0)",
    "CREATE TABLE IF NOT EXISTS retention_advisor_log (id INTEGER PRIMARY KEY AUTOINCREMENT, farmer_id TEXT NOT NULL, "
    "at TEXT NOT NULL, mode TEXT NOT NULL, outcome TEXT NOT NULL, score REAL NOT NULL, passages TEXT NOT NULL)",
)


class RetentionStore:
    def __init__(self, engine) -> None:
        self.engine = engine
        with engine.begin() as c:
            for ddl in DDL:
                c.execute(text(ddl))

    # ------------------------------------------------------------ standing crops
    def add_crop(self, farmer_id: str, crop: str, acres: float, harvest_date: str, home_mandi: str,
                 village_cluster: str | None, at: str) -> int:
        with self.engine.begin() as c:
            r = c.execute(text(
                "INSERT INTO retention_crops (farmer_id, crop, acres, harvest_date, home_mandi, village_cluster, "
                "created_at) VALUES (:f, :c, :a, :h, :m, :v, :at)"),
                {"f": farmer_id, "c": crop, "a": acres, "h": harvest_date, "m": home_mandi, "v": village_cluster,
                 "at": at})
            return int(r.lastrowid)

    def crops_of(self, farmer_id: str) -> list[dict[str, Any]]:
        with self.engine.begin() as c:
            rows = c.execute(text("SELECT id, farmer_id, crop, acres, harvest_date, home_mandi, village_cluster, "
                                  "created_at FROM retention_crops WHERE farmer_id = :f ORDER BY id"),
                             {"f": farmer_id}).mappings().all()
        return [dict(r) for r in rows]

    def farmers(self) -> list[str]:
        with self.engine.begin() as c:
            return [r[0] for r in c.execute(text("SELECT DISTINCT farmer_id FROM retention_crops ORDER BY farmer_id"))]

    # ------------------------------------------------------------ ticks and alerts
    def last_tick(self, item: str) -> tuple[str | None, int]:
        with self.engine.begin() as c:
            r = c.execute(text("SELECT last_day, skipped FROM retention_ticks WHERE item = :i"), {"i": item}).first()
        return (r[0], int(r[1])) if r else (None, 0)

    def set_tick(self, item: str, farmer_id: str, last_day: str, skipped: int) -> None:
        with self.engine.begin() as c:
            c.execute(text("INSERT INTO retention_ticks (item, farmer_id, last_day, skipped) VALUES (:i, :f, :d, :s) "
                           "ON CONFLICT(item) DO UPDATE SET last_day = :d, skipped = :s"),
                      {"i": item, "f": farmer_id, "d": last_day, "s": skipped})

    def add_alert(self, item: str, farmer_id: str, day: str, phase: str, data: dict, made_at: str) -> bool:
        with self.engine.begin() as c:
            r = c.execute(text("INSERT OR IGNORE INTO retention_alerts (item, farmer_id, day, phase, data, made_at) "
                               "VALUES (:i, :f, :d, :p, :j, :at)"),
                          {"i": item, "f": farmer_id, "d": day, "p": phase, "j": json.dumps(data, sort_keys=True),
                           "at": made_at})
            return r.rowcount == 1

    def alerts(self, item: str, limit: int) -> list[dict[str, Any]]:
        with self.engine.begin() as c:
            rows = c.execute(text("SELECT day, phase, data, made_at FROM retention_alerts WHERE item = :i "
                                  "ORDER BY day DESC LIMIT :n"), {"i": item, "n": limit}).all()
        return [{"day": r[0], "phase": r[1], "data": json.loads(r[2]), "made_at": r[3]} for r in rows]

    def alert_count(self, item: str | None = None) -> int:
        with self.engine.begin() as c:
            if item is None:
                return int(c.execute(text("SELECT COUNT(*) FROM retention_alerts")).scalar())
            return int(c.execute(text("SELECT COUNT(*) FROM retention_alerts WHERE item = :i"), {"i": item}).scalar())

    # ------------------------------------------------------------ advisor (counts only)
    def log_advice(self, farmer_id: str, at: str, mode: str, outcome: str, score: float, passages: list[str]) -> None:
        with self.engine.begin() as c:
            c.execute(text("INSERT INTO retention_advisor_log (farmer_id, at, mode, outcome, score, passages) "
                           "VALUES (:f, :at, :m, :o, :s, :p)"),
                      {"f": farmer_id, "at": at, "m": mode, "o": outcome, "s": round(score, 4),
                       "p": json.dumps(passages)})
