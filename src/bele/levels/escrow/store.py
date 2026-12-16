"""The held-payments level's own tables, on the app's engine (CREATE TABLE IF NOT EXISTS, so an old database gains
them at startup). Nothing here touches a case table: the case file is still written only by the agent."""

from __future__ import annotations

import json
from datetime import date, datetime

from sqlalchemy import text

from bele.levels.escrow.ledger import Drop, Entry, Job

DDL = [
    "CREATE TABLE IF NOT EXISTS escrow_vehicles (vehicle_id TEXT PRIMARY KEY, transporter_id TEXT NOT NULL, "
    "kind TEXT NOT NULL, capacity_qtl REAL NOT NULL, mandi TEXT NOT NULL, rate_per_km_paise INTEGER NOT NULL, "
    "min_fare_paise INTEGER NOT NULL, free_from TEXT NOT NULL, free_to TEXT NOT NULL, source TEXT NOT NULL, "
    "created_at TEXT NOT NULL)",
    "CREATE TABLE IF NOT EXISTS escrow_drafts (draft_id TEXT PRIMARY KEY, transporter_id TEXT NOT NULL, "
    "data TEXT NOT NULL, mode TEXT NOT NULL, created_at TEXT NOT NULL, vehicle_id TEXT)",
    "CREATE TABLE IF NOT EXISTS escrow_jobs (booking_id TEXT PRIMARY KEY, transporter_id TEXT NOT NULL, "
    "vehicle_id TEXT NOT NULL, deposit_paise INTEGER NOT NULL, accepted_at TEXT NOT NULL, pickup_at TEXT NOT NULL, "
    "no_show_flag INTEGER NOT NULL DEFAULT 0)",
    "CREATE TABLE IF NOT EXISTS escrow_proofs (proof_id TEXT PRIMARY KEY, booking_id TEXT NOT NULL, "
    "kind TEXT NOT NULL, at TEXT NOT NULL, lat REAL NOT NULL, lon REAL NOT NULL, accuracy_m REAL, "
    "photo_path TEXT NOT NULL, photo_sha256 TEXT NOT NULL, photo_bytes INTEGER NOT NULL, weighbridge_slip TEXT, "
    "seal TEXT, seal_verified TEXT)",
    "CREATE TABLE IF NOT EXISTS escrow_drop_confirms (booking_id TEXT NOT NULL, case_id TEXT NOT NULL, "
    "buyer_id TEXT NOT NULL, at TEXT NOT NULL, PRIMARY KEY (booking_id, case_id))",
    "CREATE TABLE IF NOT EXISTS escrow_ledger (entry_id TEXT PRIMARY KEY, at TEXT NOT NULL, src TEXT NOT NULL, "
    "dst TEXT NOT NULL, amount_paise INTEGER NOT NULL CHECK (amount_paise > 0), kind TEXT NOT NULL, booking_id TEXT, "
    "case_id TEXT, release_of TEXT, grp TEXT, posted_at TEXT NOT NULL)",
    # one release per hold, enforced by the database too: a second, different release of the same hold cannot land
    "CREATE TABLE IF NOT EXISTS escrow_releases (hold TEXT PRIMARY KEY, grp TEXT NOT NULL)",
]


class EscrowStore:
    def __init__(self, engine) -> None:
        self.engine = engine
        with engine.begin() as c:
            for ddl in DDL:
                c.execute(text(ddl))

    def _rows(self, sql: str, **args) -> list[dict]:
        with self.engine.connect() as c:
            return [dict(r._mapping) for r in c.execute(text(sql), args)]

    def _do(self, sql: str, **args) -> None:
        with self.engine.begin() as c:
            c.execute(text(sql), args)

    # ------------------------------------------------------------------ vehicles and drafts

    def add_vehicle(self, vid: str, tid: str, v: dict, source: str, at: datetime) -> None:
        self._do("INSERT INTO escrow_vehicles VALUES (:vid, :tid, :kind, :cap, :mandi, :rate, :fare, :ff, :ft, :src, :at)",
                 vid=vid, tid=tid, kind=v["kind"], cap=v["capacity_qtl"], mandi=v["mandi"],
                 rate=v["rate_per_km_paise"], fare=v["min_fare_paise"], ff=str(v["free_from"]), ft=str(v["free_to"]),
                 src=source, at=at.isoformat())

    def vehicles(self, tid: str) -> list[dict]:
        out = self._rows("SELECT * FROM escrow_vehicles WHERE transporter_id = :tid ORDER BY vehicle_id", tid=tid)
        for v in out:
            v["free_from"], v["free_to"] = date.fromisoformat(v["free_from"]), date.fromisoformat(v["free_to"])
        return out

    def add_draft(self, did: str, tid: str, data: dict, mode: str, at: datetime) -> None:
        self._do("INSERT INTO escrow_drafts VALUES (:d, :t, :data, :m, :at, NULL)", d=did, t=tid,
                 data=json.dumps(data, default=str), m=mode, at=at.isoformat())

    def draft(self, did: str, tid: str) -> dict | None:
        r = self._rows("SELECT * FROM escrow_drafts WHERE draft_id = :d AND transporter_id = :t", d=did, t=tid)
        return {**r[0], "data": json.loads(r[0]["data"])} if r else None

    def use_draft(self, did: str, vid: str) -> None:
        self._do("UPDATE escrow_drafts SET vehicle_id = :v WHERE draft_id = :d", v=vid, d=did)

    # ------------------------------------------------------------------ jobs, proof, confirms

    def add_job(self, job: Job) -> None:
        self._do("INSERT OR IGNORE INTO escrow_jobs VALUES (:b, :t, :v, :d, :a, :p, 0)", b=job.booking_id,
                 t=job.transporter_id, v=job.vehicle_id, d=job.deposit_paise, a=job.accepted_at.isoformat(),
                 p=job.pickup_at.isoformat())

    def jobs(self) -> dict[str, Job]:
        return {r["booking_id"]: Job(r["booking_id"], r["transporter_id"], r["vehicle_id"], r["deposit_paise"],
                                     datetime.fromisoformat(r["accepted_at"]), datetime.fromisoformat(r["pickup_at"]))
                for r in self._rows("SELECT * FROM escrow_jobs")}

    def job_row(self, booking_id: str) -> dict | None:
        r = self._rows("SELECT * FROM escrow_jobs WHERE booking_id = :b", b=booking_id)
        return r[0] if r else None

    def flag_no_show(self, booking_id: str) -> None:
        self._do("UPDATE escrow_jobs SET no_show_flag = 1 WHERE booking_id = :b", b=booking_id)

    def add_proof(self, row: dict) -> None:
        self._do("INSERT INTO escrow_proofs VALUES (:proof_id, :booking_id, :kind, :at, :lat, :lon, :accuracy_m, "
                 ":photo_path, :photo_sha256, :photo_bytes, :weighbridge_slip, :seal, :seal_verified)", **row)

    def proofs(self, booking_id: str, kind: str | None = None) -> list[dict]:
        if kind:
            return self._rows("SELECT * FROM escrow_proofs WHERE booking_id = :b AND kind = :k ORDER BY at, proof_id",
                              b=booking_id, k=kind)
        return self._rows("SELECT * FROM escrow_proofs WHERE booking_id = :b ORDER BY at, proof_id", b=booking_id)

    def confirm_drop(self, booking_id: str, case_id: str, buyer_id: str, at: datetime) -> None:
        self._do("INSERT OR IGNORE INTO escrow_drop_confirms VALUES (:b, :c, :u, :at)", b=booking_id, c=case_id,
                 u=buyer_id, at=at.isoformat())

    def drops(self) -> dict[str, Drop]:
        out: dict[str, Drop] = {}
        for r in self._rows("SELECT booking_id, MIN(at) AS at FROM escrow_proofs WHERE kind = 'drop' GROUP BY booking_id"):
            out[r["booking_id"]] = Drop(datetime.fromisoformat(r["at"]))
        for r in self._rows("SELECT * FROM escrow_drop_confirms"):
            out.setdefault(r["booking_id"], Drop()).confirmed[r["case_id"]] = datetime.fromisoformat(r["at"])
        return out

    # ------------------------------------------------------------------ the ledger

    def post(self, entries: list[Entry], now: datetime) -> dict:
        """Write every entry not written yet. A release of a hold that already has a different release is refused
        (counted in `conflicts`, never written): the database keeps one release per hold."""
        posted = conflicts = 0
        with self.engine.begin() as c:
            have = {r[0] for r in c.execute(text("SELECT entry_id FROM escrow_ledger"))}
            rel = {r[0]: r[1] for r in c.execute(text("SELECT hold, grp FROM escrow_releases"))}
            for e in entries:
                if e.entry_id in have:
                    continue
                if e.release_of:
                    g = rel.get(e.release_of)
                    if g is None:
                        c.execute(text("INSERT INTO escrow_releases VALUES (:h, :g)"), {"h": e.release_of, "g": e.group})
                        rel[e.release_of] = e.group
                    elif g != e.group:
                        conflicts += 1
                        continue
                c.execute(text("INSERT INTO escrow_ledger VALUES (:id, :at, :src, :dst, :amt, :kind, :b, :c, :rel, "
                               ":grp, :posted)"),
                          {"id": e.entry_id, "at": e.at.isoformat(), "src": e.src, "dst": e.dst, "amt": e.amount,
                           "kind": e.kind, "b": e.booking_id, "c": e.case_id, "rel": e.release_of, "grp": e.group,
                           "posted": now.isoformat()})
                posted += 1
        return {"posted": posted, "conflicts": conflicts}

    def entries(self) -> list[Entry]:
        return [Entry(r["entry_id"], datetime.fromisoformat(r["at"]), r["src"], r["dst"], r["amount_paise"], r["kind"],
                      r["booking_id"], r["case_id"], r["release_of"], r["grp"])
                for r in self._rows("SELECT * FROM escrow_ledger ORDER BY rowid")]
