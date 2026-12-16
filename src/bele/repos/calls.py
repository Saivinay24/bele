"""The call channel's records, next to the cases in the same database: one row per call (which question was asked,
how many times, whether it has ended) and one call PIN per farmer (a keyed hash, never the digits).

Call state lives here and not in process memory, so a server restart mid-call does not lose which question was
asked: the next key press or answer is checked against the row.
"""

from __future__ import annotations

import json
from datetime import datetime

from sqlalchemy import Boolean, Column, DateTime, Integer, MetaData, String, Table, Text, select
from sqlalchemy.engine import Engine

meta = MetaData()

calls = Table(
    "calls", meta,
    Column("call_id", String, primary_key=True),
    Column("from_id", String, nullable=False, index=True),  # keyed hash of the caller id; the number is not kept
    Column("farmer_id", String, nullable=True),  # set only once the PIN is right
    Column("case_id", String, nullable=True),
    Column("lang", String, nullable=False),
    Column("step", String, nullable=False),  # pin | listing | consent | tell_trader | choose | confirm | payout | end
    Column("asked", Text, nullable=True),  # json: the pending kind and amount the question was asked for
    Column("turn", Integer, nullable=False, default=0),  # moves on with every new prompt; an answer names its turn
    Column("tries", Integer, nullable=False, default=0),  # bad answers to the question now asked
    Column("listing_tries", Integer, nullable=False, default=0),
    Column("prompt", Text, nullable=False),  # json: what was said last (text, en, lang), expects, hold
    Column("ended", Boolean, nullable=False, default=False),
    Column("end_reason", String, nullable=True),
    Column("created_at", DateTime, nullable=False),
    Column("expires_at", DateTime, nullable=False),
)

call_pins = Table(
    "call_pins", meta,
    Column("farmer_id", String, primary_key=True),
    Column("pin_hash", String, nullable=False),
    Column("wrong", Integer, nullable=False, default=0),  # wrong tries in a row, across calls
    Column("locked", Boolean, nullable=False, default=False),
    Column("set_at", DateTime, nullable=False),
)

FIELDS = ("farmer_id", "case_id", "lang", "step", "asked", "turn", "tries", "listing_tries", "prompt", "ended",
          "end_reason")


class CallStore:
    def __init__(self, engine: Engine) -> None:
        self.engine = engine
        meta.create_all(engine)

    # ---- calls
    def create(self, call_id: str, from_id: str, lang: str, step: str, prompt: dict, at: datetime,
               expires_at: datetime) -> None:
        with self.engine.begin() as c:
            c.execute(calls.insert().values(call_id=call_id, from_id=from_id, lang=lang, step=step, turn=1, tries=0,
                                            listing_tries=0, prompt=json.dumps(prompt), ended=False, created_at=at,
                                            expires_at=expires_at))

    def get(self, call_id: str) -> dict | None:
        with self.engine.connect() as c:
            r = c.execute(select(calls).where(calls.c.call_id == call_id)).first()
        if r is None:
            return None
        d = dict(r._mapping)
        d["prompt"] = json.loads(d["prompt"])
        d["asked"] = json.loads(d["asked"]) if d["asked"] else None
        return d

    def update(self, call_id: str, **kw) -> None:
        bad = set(kw) - set(FIELDS)
        if bad:
            raise ValueError(f"not a call field: {bad}")
        for k in ("prompt", "asked"):
            if k in kw and kw[k] is not None:
                kw[k] = json.dumps(kw[k])
        with self.engine.begin() as c:
            c.execute(calls.update().where(calls.c.call_id == call_id).values(**kw))

    # ---- the call PIN
    def pin(self, farmer_id: str) -> dict | None:
        with self.engine.connect() as c:
            r = c.execute(select(call_pins).where(call_pins.c.farmer_id == farmer_id)).first()
        return dict(r._mapping) if r else None

    def set_pin(self, farmer_id: str, pin_hash: str, at: datetime) -> None:
        with self.engine.begin() as c:
            c.execute(call_pins.delete().where(call_pins.c.farmer_id == farmer_id))
            c.execute(call_pins.insert().values(farmer_id=farmer_id, pin_hash=pin_hash, wrong=0, locked=False, set_at=at))

    def try_pin(self, farmer_id: str, pin_hash: str, max_tries: int) -> str:
        """'ok', 'wrong', 'locked' (this try locked it, or it was locked already) or 'none' (no PIN set). Every
        wrong try counts, across calls; a right one clears the count."""
        with self.engine.begin() as c:
            r = c.execute(select(call_pins).where(call_pins.c.farmer_id == farmer_id)).first()
            if r is None:
                return "none"
            if r.locked:
                return "locked"
            if r.pin_hash != pin_hash:
                wrong = r.wrong + 1
                c.execute(call_pins.update().where(call_pins.c.farmer_id == farmer_id)
                          .values(wrong=wrong, locked=wrong >= max_tries))
                return "locked" if wrong >= max_tries else "wrong"
            c.execute(call_pins.update().where(call_pins.c.farmer_id == farmer_id).values(wrong=0))
            return "ok"
