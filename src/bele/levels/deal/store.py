"""The deal lock's own tables, on the app's engine (CREATE TABLE IF NOT EXISTS). Nothing here writes a case table: the
case file is still written only through the agent. Visits live on the case file as events; these tables hold what the
simulated bank records: deposit references (with the bid they carry into the round) and load payments."""

from __future__ import annotations

import json
from datetime import datetime

from sqlalchemy import text

DDL = [
    # one row per binding bid a registered buyer placed: the deposit he owes for it and, once paid, the bank reference
    "CREATE TABLE IF NOT EXISTS deal_deposits (ref TEXT PRIMARY KEY, case_id TEXT NOT NULL, buyer_id TEXT NOT NULL, "
    "bid_id TEXT NOT NULL, bid TEXT NOT NULL, deposit_paise INTEGER NOT NULL, due_paise INTEGER NOT NULL, "
    "state TEXT NOT NULL, created_at TEXT NOT NULL, paid_at TEXT, method TEXT, utr TEXT)",
    # one row per load paid in full; `after_seq` is the last case event when it landed (its place on the timeline)
    "CREATE TABLE IF NOT EXISTS deal_payments (ref TEXT PRIMARY KEY, case_id TEXT NOT NULL, buyer_id TEXT NOT NULL, "
    "fr_seq INTEGER NOT NULL, n INTEGER NOT NULL, amount_paise INTEGER NOT NULL CHECK (amount_paise > 0), "
    "method TEXT NOT NULL, utr TEXT NOT NULL, at TEXT NOT NULL, after_seq INTEGER NOT NULL)",
]


class DealStore:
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

    # ------------------------------------------------------------------ deposits
    def add_deposit(self, ref: str, case_id: str, buyer_id: str, bid: dict, deposit: int, due: int, state: str,
                    at: datetime) -> None:
        self._do("INSERT INTO deal_deposits VALUES (:r, :c, :b, :bid_id, :bid, :d, :due, :s, :at, NULL, NULL, NULL)",
                 r=ref, c=case_id, b=buyer_id, bid_id=bid["bid_id"], bid=json.dumps(bid), d=deposit, due=due, s=state,
                 at=at.isoformat())

    def deposits(self, case_id: str | None = None, buyer_id: str | None = None) -> list[dict]:
        sql, args = "SELECT * FROM deal_deposits WHERE 1=1", {}
        if case_id is not None:
            sql, args = sql + " AND case_id = :c", {**args, "c": case_id}
        if buyer_id is not None:
            sql, args = sql + " AND buyer_id = :b", {**args, "b": buyer_id}
        out = self._rows(sql + " ORDER BY rowid", **args)
        for r in out:
            r["bid"] = json.loads(r["bid"])
        return out

    def deposit(self, ref: str) -> dict | None:
        r = self._rows("SELECT * FROM deal_deposits WHERE ref = :r", r=ref)
        return {**r[0], "bid": json.loads(r[0]["bid"])} if r else None

    def set_deposit(self, ref: str, state: str, at: datetime | None = None, method: str | None = None,
                    utr: str | None = None) -> None:
        self._do("UPDATE deal_deposits SET state = :s, paid_at = COALESCE(:at, paid_at), method = COALESCE(:m, method), "
                 "utr = COALESCE(:u, utr) WHERE ref = :r", s=state, at=at.isoformat() if at else None, m=method, u=utr,
                 r=ref)

    def void_due(self, case_id: str, buyer_id: str) -> None:
        """A new bid before the deposit of the last one was paid: the unpaid one is dropped, nothing was held."""
        self._do("UPDATE deal_deposits SET state = 'void' WHERE case_id = :c AND buyer_id = :b AND state = 'due'",
                 c=case_id, b=buyer_id)

    # ------------------------------------------------------------------ load payments
    def add_payment(self, ref: str, case_id: str, buyer_id: str, fr_seq: int, n: int, amount: int, method: str,
                    utr: str, at: datetime, after_seq: int) -> None:
        self._do("INSERT INTO deal_payments VALUES (:r, :c, :b, :f, :n, :a, :m, :u, :at, :s)", r=ref, c=case_id,
                 b=buyer_id, f=fr_seq, n=n, a=amount, m=method, u=utr, at=at.isoformat(), s=after_seq)

    def payments(self, case_id: str) -> list[dict]:
        return self._rows("SELECT * FROM deal_payments WHERE case_id = :c ORDER BY rowid", c=case_id)

    def payment(self, ref: str) -> dict | None:
        r = self._rows("SELECT * FROM deal_payments WHERE ref = :r", r=ref)
        return r[0] if r else None
