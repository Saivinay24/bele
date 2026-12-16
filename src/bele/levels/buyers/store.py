"""The buyer level's tables, on the app's own database (same engine as the cases). Nothing here holds a raw phone,
bank account or licence number: only a salted hash and the last four characters.

  buyer_accounts     a self-registered buyer or transporter (F9): pending until the Cafe approves (demo: active at
                     once). The ordinary buyers / transporters record is made only when the account is active, so every
                     existing route refuses a pending key exactly as it refuses an unregistered one
  buyer_identity     one row per identity field of a buyer (phone, bank account, licence); a field's hash is unique
  identity_refusals  a registration refused because a field was already on another buyer (for the Cafe's review)
  need_drafts        a need heard from voice or text, read back and waiting for his yes; never a price
  agent_ceilings     his private max landed price per need; read by his own GET /api/buyer/agent and nothing else
  ring_flags         rows for the Cafe's human review; never read by any bid path
"""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any

from sqlalchemy import text

SCHEMA = [
    "CREATE TABLE IF NOT EXISTS buyer_accounts (account_id TEXT PRIMARY KEY, role TEXT NOT NULL, "
    "phone_hash TEXT NOT NULL, phone_last4 TEXT NOT NULL, name TEXT NOT NULL, mandi TEXT NOT NULL, kind TEXT, "
    "crops TEXT, vehicle TEXT, capacity_qtl REAL, status TEXT NOT NULL, created_at TEXT NOT NULL, decided_by TEXT, "
    "decided_at TEXT, UNIQUE(role, phone_hash))",
    "CREATE TABLE IF NOT EXISTS buyer_identity (buyer_id TEXT NOT NULL, field TEXT NOT NULL, hash TEXT NOT NULL, "
    "last4 TEXT NOT NULL, created_at TEXT NOT NULL, PRIMARY KEY (buyer_id, field), UNIQUE(field, hash))",
    "CREATE TABLE IF NOT EXISTS identity_refusals (id INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT NOT NULL, "
    "field TEXT NOT NULL, existing_buyer_id TEXT NOT NULL, attempt_phone_last4 TEXT NOT NULL)",
    "CREATE TABLE IF NOT EXISTS need_drafts (id INTEGER PRIMARY KEY AUTOINCREMENT, buyer_id TEXT NOT NULL, "
    "crop TEXT, quantity_qtl REAL, week TEXT, lang TEXT NOT NULL, mode TEXT NOT NULL, created_at TEXT NOT NULL, "
    "status TEXT NOT NULL, need_id INTEGER)",
    "CREATE TABLE IF NOT EXISTS agent_ceilings (buyer_id TEXT NOT NULL, need_id INTEGER NOT NULL, "
    "max_landed_paise INTEGER NOT NULL, set_at TEXT NOT NULL, PRIMARY KEY (buyer_id, need_id))",
    "CREATE TABLE IF NOT EXISTS ring_flags (id INTEGER PRIMARY KEY AUTOINCREMENT, flag_key TEXT NOT NULL UNIQUE, "
    "pattern TEXT NOT NULL, buyers TEXT NOT NULL, lots TEXT NOT NULL, evidence TEXT NOT NULL, rule TEXT NOT NULL, "
    "raised_at TEXT NOT NULL, status TEXT NOT NULL, outcome TEXT, note TEXT, reviewed_by TEXT, reviewed_at TEXT)",
]


class BuyersStore:
    def __init__(self, engine) -> None:
        self.engine = engine
        with engine.begin() as c:
            for s in SCHEMA:
                c.execute(text(s))

    def _all(self, sql: str, **args) -> list[dict]:
        with self.engine.connect() as c:
            return [dict(r._mapping) for r in c.execute(text(sql), args)]

    def _one(self, sql: str, **args) -> dict | None:
        rows = self._all(sql, **args)
        return rows[0] if rows else None

    def _run(self, sql: str, **args) -> Any:
        with self.engine.begin() as c:
            return c.execute(text(sql), args)

    # ---- accounts
    def account(self, account_id: str) -> dict | None:
        a = self._one("SELECT * FROM buyer_accounts WHERE account_id = :a", a=account_id)
        if a and a.get("crops"):
            a["crops"] = json.loads(a["crops"])
        return a

    def account_by_phone(self, role: str, phone_hash: str) -> dict | None:
        a = self._one("SELECT account_id FROM buyer_accounts WHERE role = :r AND phone_hash = :h", r=role, h=phone_hash)
        return self.account(a["account_id"]) if a else None

    def account_by_name(self, role: str, name: str) -> dict | None:
        return self._one("SELECT account_id FROM buyer_accounts WHERE role = :r AND name = :n AND status != 'rejected'",
                         r=role, n=name)

    def add_account(self, row: dict) -> None:
        row = {**row, "crops": json.dumps(row["crops"]) if row.get("crops") is not None else None}
        self._run("INSERT INTO buyer_accounts (account_id, role, phone_hash, phone_last4, name, mandi, kind, crops, "
                  "vehicle, capacity_qtl, status, created_at, decided_by, decided_at) VALUES (:account_id, :role, "
                  ":phone_hash, :phone_last4, :name, :mandi, :kind, :crops, :vehicle, :capacity_qtl, :status, "
                  ":created_at, :decided_by, :decided_at)", **row)

    def decide(self, account_id: str, status: str, by: str, at: datetime) -> bool:
        """pending -> active | rejected, once. False if the account is not pending."""
        return self._run("UPDATE buyer_accounts SET status = :s, decided_by = :b, decided_at = :t "
                         "WHERE account_id = :a AND status = 'pending'", s=status, b=by, t=at.isoformat(),
                         a=account_id).rowcount == 1

    def accounts(self, status: str | None = None) -> list[dict]:
        where, args = ("WHERE status = :s", {"s": status}) if status else ("", {})
        rows = self._all(f"SELECT account_id FROM buyer_accounts {where} ORDER BY created_at, account_id", **args)
        return [self.account(r["account_id"]) for r in rows]

    # ---- identity
    def identity_of(self, buyer_id: str) -> dict[str, str]:
        return {r["field"]: r["last4"] for r in self._all("SELECT field, last4 FROM buyer_identity WHERE buyer_id = :b",
                                                         b=buyer_id)}

    def owner_of(self, field: str, h: str) -> str | None:
        r = self._one("SELECT buyer_id FROM buyer_identity WHERE field = :f AND hash = :h", f=field, h=h)
        return r["buyer_id"] if r else None

    def add_identity(self, buyer_id: str, rows: dict[str, tuple[str, str]], at: datetime) -> None:
        with self.engine.begin() as c:
            for field, (h, last4) in rows.items():
                c.execute(text("INSERT INTO buyer_identity (buyer_id, field, hash, last4, created_at) VALUES "
                               "(:b, :f, :h, :l, :t)"), {"b": buyer_id, "f": field, "h": h, "l": last4,
                                                          "t": at.isoformat()})

    def remove_identity(self, buyer_id: str) -> None:
        self._run("DELETE FROM buyer_identity WHERE buyer_id = :b", b=buyer_id)

    def identities(self) -> list[dict]:
        return self._all("SELECT buyer_id, field, hash, last4 FROM buyer_identity ORDER BY buyer_id, field")

    def refuse(self, field: str, existing: str, phone_last4: str, at: datetime) -> None:
        self._run("INSERT INTO identity_refusals (at, field, existing_buyer_id, attempt_phone_last4) VALUES "
                  "(:t, :f, :e, :p)", t=at.isoformat(), f=field, e=existing, p=phone_last4)

    def refusals(self) -> list[dict]:
        return self._all("SELECT * FROM identity_refusals ORDER BY id")

    # ---- need drafts
    def add_draft(self, buyer_id: str, crop: str | None, qty: float | None, week: str | None, lang: str, mode: str,
                  at: datetime) -> int:
        return int(self._run("INSERT INTO need_drafts (buyer_id, crop, quantity_qtl, week, lang, mode, created_at, "
                             "status) VALUES (:b, :c, :q, :w, :l, :m, :t, 'draft')", b=buyer_id, c=crop, q=qty, w=week,
                             l=lang, m=mode, t=at.isoformat()).lastrowid)

    def draft(self, buyer_id: str, draft_id: int) -> dict | None:
        return self._one("SELECT * FROM need_drafts WHERE id = :d AND buyer_id = :b", d=draft_id, b=buyer_id)

    def close_draft(self, draft_id: int, status: str, need_id: int | None = None) -> bool:
        return self._run("UPDATE need_drafts SET status = :s, need_id = :n WHERE id = :d AND status = 'draft'",
                         s=status, n=need_id, d=draft_id).rowcount == 1

    # ---- his private ceiling
    def set_ceiling(self, buyer_id: str, need_id: int, paise: int | None, at: datetime) -> None:
        with self.engine.begin() as c:
            c.execute(text("DELETE FROM agent_ceilings WHERE buyer_id = :b AND need_id = :n"), {"b": buyer_id,
                                                                                               "n": need_id})
            if paise is not None:
                c.execute(text("INSERT INTO agent_ceilings (buyer_id, need_id, max_landed_paise, set_at) VALUES "
                               "(:b, :n, :p, :t)"), {"b": buyer_id, "n": need_id, "p": paise, "t": at.isoformat()})

    def ceilings(self, buyer_id: str) -> dict[int, int]:
        return {r["need_id"]: r["max_landed_paise"] for r in
                self._all("SELECT need_id, max_landed_paise FROM agent_ceilings WHERE buyer_id = :b", b=buyer_id)}

    # ---- ring flags
    def upsert_flag(self, f: dict, at: datetime) -> bool:
        """True when this flag is new. A flag already raised (same pattern, buyers and lots) is left as it is, so a
        rescan never reopens one the Cafe has reviewed."""
        if self._one("SELECT id FROM ring_flags WHERE flag_key = :k", k=f["flag_key"]):
            return False
        self._run("INSERT INTO ring_flags (flag_key, pattern, buyers, lots, evidence, rule, raised_at, status) VALUES "
                  "(:k, :p, :b, :l, :e, :r, :t, 'open')", k=f["flag_key"], p=f["pattern"], b=json.dumps(f["buyers"]),
                  l=json.dumps(f["lots"]), e=json.dumps(f["evidence"]), r=f["rule"], t=at.isoformat())
        return True

    def flags(self, status: str | None = None) -> list[dict]:
        where, args = ("WHERE status = :s", {"s": status}) if status else ("", {})
        out = []
        for r in self._all(f"SELECT * FROM ring_flags {where} ORDER BY id", **args):
            r.pop("flag_key")
            for k in ("buyers", "lots", "evidence"):
                r[k] = json.loads(r[k])
            out.append(r)
        return out

    def review_flag(self, flag_id: int, outcome: str, note: str | None, by: str, at: datetime) -> bool:
        return self._run("UPDATE ring_flags SET status = 'reviewed', outcome = :o, note = :n, reviewed_by = :b, "
                         "reviewed_at = :t WHERE id = :i", o=outcome, n=note, b=by, t=at.isoformat(),
                         i=flag_id).rowcount == 1
