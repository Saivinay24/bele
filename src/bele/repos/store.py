"""Case store: append-only events in SQLite (any SQLAlchemy URL works, Postgres included).

Appends are transactional and sequence-checked, so two writers cannot interleave a case's history.
"""

from __future__ import annotations

import json
from datetime import datetime

from sqlalchemy import (Boolean, Column, DateTime, Integer, MetaData, String, Table, Text, UniqueConstraint,
                        create_engine, select)
from sqlalchemy.engine import Engine

from bele.agent.case import Event

meta = MetaData()

cases = Table(
    "cases", meta,
    Column("case_id", String, primary_key=True),
    Column("farmer_id", String, nullable=False),
    Column("created_at", DateTime, nullable=False),
)

events = Table(
    "events", meta,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("case_id", String, nullable=False, index=True),
    Column("seq", Integer, nullable=False),
    Column("type", String, nullable=False),
    Column("at", DateTime, nullable=False),
    Column("actor", String, nullable=False),
    Column("data", Text, nullable=False),
    Column("simulated", Boolean, nullable=False, default=False),
    UniqueConstraint("case_id", "seq", name="uq_case_seq"),
)


class ConcurrencyError(Exception):
    pass


class CaseStore:
    def __init__(self, url: str) -> None:
        self.engine: Engine = create_engine(url, future=True)
        meta.create_all(self.engine)

    def create(self, case_id: str, farmer_id: str, at: datetime) -> None:
        with self.engine.begin() as c:
            c.execute(cases.insert().values(case_id=case_id, farmer_id=farmer_id, created_at=at))

    def farmer_of(self, case_id: str) -> str:
        with self.engine.connect() as c:
            row = c.execute(select(cases.c.farmer_id).where(cases.c.case_id == case_id)).first()
        if row is None:
            raise KeyError(case_id)
        return row[0]

    def list_cases(self) -> list[tuple[str, str, datetime]]:
        with self.engine.connect() as c:
            return [tuple(r) for r in c.execute(select(cases).order_by(cases.c.created_at.desc()))]

    def load(self, case_id: str) -> list[Event]:
        with self.engine.connect() as c:
            rows = c.execute(select(events).where(events.c.case_id == case_id).order_by(events.c.seq)).all()
        return [Event(seq=r.seq, case_id=r.case_id, type=r.type, at=r.at, actor=r.actor,
                      data=json.loads(r.data), simulated=r.simulated) for r in rows]

    def append(self, case_id: str, expected_seq: int, new: list[Event]) -> None:
        """Append events if nobody else wrote since `expected_seq` (optimistic concurrency)."""
        if not new:
            return
        with self.engine.begin() as c:
            cur = c.execute(select(events.c.seq).where(events.c.case_id == case_id)
                            .order_by(events.c.seq.desc()).limit(1)).scalar()
            cur = -1 if cur is None else cur
            if cur != expected_seq:
                raise ConcurrencyError(f"case {case_id}: expected seq {expected_seq}, found {cur}")
            for e in new:
                c.execute(events.insert().values(case_id=case_id, seq=e.seq, type=e.type, at=e.at, actor=e.actor,
                                                 data=json.dumps(e.data, default=str), simulated=e.simulated))


settings = Table(
    "settings", meta,
    Column("key", String, primary_key=True),
    Column("value", Text, nullable=False),
)

buyers = Table(
    "buyers", meta,
    Column("buyer_id", String, primary_key=True),
    Column("name", String, nullable=False),
    Column("kind", String, nullable=False),
    Column("mandi", String, nullable=False),
    Column("registered_by", String, nullable=False),
    Column("created_at", DateTime, nullable=False),
)


class ServerStore:
    """Small server-side records next to the case events: settings (the signing secret, the demo clock offset)
    and the buyers the Cafe has onboarded. Same database as the cases, so a restart keeps all of it."""

    def __init__(self, engine: Engine) -> None:
        self.engine = engine
        meta.create_all(engine)

    def get(self, key: str) -> str | None:
        with self.engine.connect() as c:
            return c.execute(select(settings.c.value).where(settings.c.key == key)).scalar()

    def put(self, key: str, value: str) -> None:
        with self.engine.begin() as c:
            if c.execute(select(settings.c.key).where(settings.c.key == key)).first():
                c.execute(settings.update().where(settings.c.key == key).values(value=value))
            else:
                c.execute(settings.insert().values(key=key, value=value))

    def add_buyer(self, buyer_id: str, name: str, kind: str, mandi: str, by: str, at: datetime) -> None:
        with self.engine.begin() as c:
            c.execute(buyers.insert().values(buyer_id=buyer_id, name=name, kind=kind, mandi=mandi, registered_by=by,
                                             created_at=at))

    def buyer(self, buyer_id: str) -> dict | None:
        with self.engine.connect() as c:
            r = c.execute(select(buyers).where(buyers.c.buyer_id == buyer_id)).first()
        return dict(r._mapping) if r else None

    def buyer_by_name(self, name: str) -> dict | None:
        with self.engine.connect() as c:
            r = c.execute(select(buyers).where(buyers.c.name == name)).first()
        return dict(r._mapping) if r else None
