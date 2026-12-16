"""The quality level's own tables on the app's database. Nothing here is written to the case file, so the case
state machine, the settlement slip and the harness never see this level.

  quality_inspections  one row per lot: the bags the server picked, the capture nonce, the meter readings (typed and
                       model-read), the moisture the inspection carries and where it came from, the grade suggestion,
                       the seal
  quality_photos       one row per stored photo: kind, SHA-256 of the stored bytes, size, location and server time
  quality_reviews      the Cafe's human review queue: kind, reason, the readings involved. Never a price or a debt
  quality_rescans      every rescan at pickup: who (role and id), the two readings, the result the band gave
"""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any

from sqlalchemy import text

SCHEMA = [
    ("CREATE TABLE IF NOT EXISTS quality_inspections (case_id TEXT PRIMARY KEY, public_lot_id TEXT NOT NULL, "
    "bags_total INTEGER NOT NULL, bags TEXT NOT NULL, nonce TEXT, nonce_expires TEXT, starts INTEGER NOT NULL, "
    "started_at TEXT NOT NULL, typed_pct REAL, ai_pct REAL, ai_mode TEXT, ai_model TEXT, moisture_pct REAL, "
    "moisture_source TEXT, meter_status TEXT, grade TEXT, grade_mode TEXT, assessed_at TEXT, sample_no TEXT, "
    "sealed_at TEXT, seal_sig TEXT, seal_payload TEXT)"),
    "CREATE INDEX IF NOT EXISTS quality_inspections_lot ON quality_inspections (public_lot_id)",
    ("CREATE TABLE IF NOT EXISTS quality_photos (id INTEGER PRIMARY KEY AUTOINCREMENT, case_id TEXT NOT NULL, "
    "kind TEXT NOT NULL, sha256 TEXT NOT NULL, path TEXT NOT NULL, bytes INTEGER NOT NULL, width INTEGER NOT NULL, "
    "height INTEGER NOT NULL, lat REAL NOT NULL, lon REAL NOT NULL, accuracy_m REAL NOT NULL, km_from_mandi REAL, "
    "at TEXT NOT NULL, replaced INTEGER NOT NULL DEFAULT 0)"),
    ("CREATE TABLE IF NOT EXISTS quality_reviews (id INTEGER PRIMARY KEY AUTOINCREMENT, case_id TEXT NOT NULL, "
    "public_lot_id TEXT NOT NULL, kind TEXT NOT NULL, reason TEXT NOT NULL, readings TEXT NOT NULL, "
    "status TEXT NOT NULL, opened_at TEXT NOT NULL, resolved_at TEXT, decision TEXT, note TEXT, operator_id TEXT)"),
    ("CREATE TABLE IF NOT EXISTS quality_rescans (id INTEGER PRIMARY KEY AUTOINCREMENT, case_id TEXT NOT NULL, "
    "by_role TEXT NOT NULL, by_id TEXT NOT NULL, sealed_pct REAL, rescan_pct REAL NOT NULL, result TEXT NOT NULL, "
    "difference_points REAL, sig_ok INTEGER NOT NULL, at TEXT NOT NULL)"),
]


class QualityStore:
    def __init__(self, engine) -> None:
        self.engine = engine
        with engine.begin() as c:
            for s in SCHEMA:
                c.execute(text(s))

    def _rows(self, sql: str, **args) -> list[dict[str, Any]]:
        with self.engine.begin() as c:
            return [dict(r._mapping) for r in c.execute(text(sql), args)]

    def _exec(self, sql: str, **args) -> int | None:
        with self.engine.begin() as c:
            return c.execute(text(sql), args).lastrowid

    # ------------------------------------------------------------------ inspections

    def inspection(self, case_id: str) -> dict | None:
        r = self._rows("SELECT * FROM quality_inspections WHERE case_id = :c", c=case_id)
        if not r:
            return None
        d = r[0]
        d["bags"] = json.loads(d["bags"])
        d["grade"] = json.loads(d["grade"]) if d["grade"] else None
        return d

    def by_lot(self, public_lot_id: str) -> dict | None:
        r = self._rows("SELECT case_id FROM quality_inspections WHERE public_lot_id = :p", p=public_lot_id)
        return self.inspection(r[0]["case_id"]) if r else None

    def start(self, case_id: str, public_lot_id: str, bags_total: int, bags: list[int], nonce: str,
              expires: datetime, now: datetime) -> None:
        self._exec("INSERT INTO quality_inspections (case_id, public_lot_id, bags_total, bags, nonce, nonce_expires, "
                   "starts, started_at) VALUES (:c, :p, :n, :b, :x, :e, 1, :t)", c=case_id, p=public_lot_id,
                   n=bags_total, b=json.dumps(bags), x=nonce, e=expires.isoformat(), t=now.isoformat())

    def renew_nonce(self, case_id: str, nonce: str, expires: datetime) -> None:
        self._exec("UPDATE quality_inspections SET nonce = :x, nonce_expires = :e, starts = starts + 1 "
                   "WHERE case_id = :c", c=case_id, x=nonce, e=expires.isoformat())

    def set_assessment(self, case_id: str, **f: Any) -> None:
        if "grade" in f:
            f["grade"] = json.dumps(f["grade"]) if f["grade"] is not None else None
        cols = ", ".join(f"{k} = :{k}" for k in f)
        self._exec(f"UPDATE quality_inspections SET {cols} WHERE case_id = :case_id", case_id=case_id, **f)

    # ------------------------------------------------------------------ photos

    def add_photo(self, case_id: str, kind: str, sha: str, path: str, size: int, w: int, h: int, lat: float,
                  lon: float, acc: float, km: float | None, now: datetime) -> int:
        self._exec("UPDATE quality_photos SET replaced = 1 WHERE case_id = :c AND kind = :k", c=case_id, k=kind)
        return int(self._exec(
            "INSERT INTO quality_photos (case_id, kind, sha256, path, bytes, width, height, lat, lon, accuracy_m, "
            "km_from_mandi, at) VALUES (:c, :k, :s, :p, :b, :w, :h, :la, :lo, :a, :km, :t)", c=case_id, k=kind,
            s=sha, p=path, b=size, w=w, h=h, la=lat, lo=lon, a=acc, km=km, t=now.isoformat()))

    def photos(self, case_id: str, current_only: bool = True) -> list[dict]:
        where = " AND replaced = 0" if current_only else ""
        return self._rows(f"SELECT * FROM quality_photos WHERE case_id = :c{where} ORDER BY id", c=case_id)

    def photo_count(self, case_id: str) -> int:
        return int(self._rows("SELECT COUNT(*) AS n FROM quality_photos WHERE case_id = :c", c=case_id)[0]["n"])

    # ------------------------------------------------------------------ the Cafe's review queue

    def open_review(self, case_id: str, public_lot_id: str, kind: str, reason: str, readings: dict,
                    now: datetime) -> int:
        return int(self._exec(
            "INSERT INTO quality_reviews (case_id, public_lot_id, kind, reason, readings, status, opened_at) "
            "VALUES (:c, :p, :k, :r, :x, 'open', :t)", c=case_id, p=public_lot_id, k=kind, r=reason,
            x=json.dumps(readings), t=now.isoformat()))

    def reviews(self, status: str | None = None, case_id: str | None = None) -> list[dict]:
        cond, args = [], {}
        if status:
            cond.append("status = :s")
            args["s"] = status
        if case_id:
            cond.append("case_id = :c")
            args["c"] = case_id
        where = ("WHERE " + " AND ".join(cond)) if cond else ""
        out = self._rows(f"SELECT * FROM quality_reviews {where} ORDER BY id", **args)
        for r in out:
            r["readings"] = json.loads(r["readings"])
        return out

    def review(self, rid: int) -> dict | None:
        r = [x for x in self.reviews() if x["id"] == rid]
        return r[0] if r else None

    def resolve(self, rid: int, decision: str, note: str | None, operator_id: str, now: datetime) -> None:
        self._exec("UPDATE quality_reviews SET status = 'resolved', decision = :d, note = :n, operator_id = :o, "
                   "resolved_at = :t WHERE id = :i", d=decision, n=note, o=operator_id, t=now.isoformat(), i=rid)

    # ------------------------------------------------------------------ rescans

    def add_rescan(self, case_id: str, role: str, who: str, sealed: float | None, rescan: float, result: str,
                   diff: float | None, sig_ok: bool, now: datetime) -> int:
        return int(self._exec(
            "INSERT INTO quality_rescans (case_id, by_role, by_id, sealed_pct, rescan_pct, result, difference_points, "
            "sig_ok, at) VALUES (:c, :r, :w, :s, :x, :res, :d, :ok, :t)", c=case_id, r=role, w=who, s=sealed,
            x=rescan, res=result, d=diff, ok=int(sig_ok), t=now.isoformat()))

    def rescans(self, case_id: str) -> list[dict]:
        return self._rows("SELECT * FROM quality_rescans WHERE case_id = :c ORDER BY id", c=case_id)
