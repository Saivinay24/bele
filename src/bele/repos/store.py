"""Case store: append-only events in SQLite (any SQLAlchemy URL works, Postgres included).

Appends are transactional and sequence-checked, so two writers cannot interleave a case's history.
"""

from __future__ import annotations

import json
from datetime import datetime

from sqlalchemy import (Boolean, Column, DateTime, Float, Integer, MetaData, String, Table, Text, UniqueConstraint,
                        create_engine, inspect, select, text)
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
    # what he buys, as a JSON list; NULL on buyers registered before the demand view (the kind's default applies)
    Column("crops", Text, nullable=True),
)

needs = Table(
    # a buyer's standing need for one crop in one week. There is no price column, on purpose: a need is a count the
    # farmer hears before he lists, not a bid. Prices only ever arrive sealed, in a bid round
    "needs", meta,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("buyer_id", String, nullable=False, index=True),
    Column("crop", String, nullable=False),
    Column("quantity_qtl", Float, nullable=False),
    Column("week_start", String, nullable=False, index=True),  # the Monday of the week, ISO date
    Column("created_at", DateTime, nullable=False),
    Column("open", Boolean, nullable=False, default=True),
)


farmers = Table(
    "farmers", meta,
    Column("farmer_id", String, primary_key=True),  # keyed hash of the mobile number; the number itself is not kept
    Column("name", String, nullable=False),  # the name on the bank account money is paid to; read back on the slip
    Column("phone_last4", String, nullable=False),
    Column("created_at", DateTime, nullable=False),
    # the language he chose: every case he lists is read, written and heard in it unless he picks another
    Column("lang", String, nullable=False, server_default="kn"),
)

otps = Table(
    "otps", meta,
    Column("farmer_id", String, primary_key=True),
    Column("code_hash", String, nullable=False),
    Column("expires_at", DateTime, nullable=False),
    Column("tries", Integer, nullable=False, default=0),
)

claims = Table(
    "claims", meta,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("farmer_id", String, nullable=False, index=True),
    Column("trader_id", String, nullable=False),
    Column("trader_name", String, nullable=False),
    Column("total_rupees", Integer, nullable=False),
    Column("recorded_by", String, nullable=False),
    Column("created_at", DateTime, nullable=False),
    Column("open", Boolean, nullable=False, default=True),
)


transporters = Table(
    # a transporter the Cafe has onboarded: base mandi and vehicle. Like a buyer, he acts with his own signed key
    "transporters", meta,
    Column("transporter_id", String, primary_key=True),
    Column("name", String, nullable=False),
    Column("mandi", String, nullable=False),
    Column("vehicle", String, nullable=False),
    Column("capacity_qtl", Float, nullable=False),
    Column("registered_by", String, nullable=False),
    Column("created_at", DateTime, nullable=False),
)

transporter_declines = Table(
    # an open job a transporter said no to: hidden from his board only. It never touches a case file
    "transporter_declines", meta,
    Column("transporter_id", String, primary_key=True),
    Column("job_id", String, primary_key=True),
    Column("at", DateTime, nullable=False),
)


class ServerStore:
    """Small server-side records next to the case events: settings (the signing secret, the demo clock offset)
    and the buyers the Cafe has onboarded. Same database as the cases, so a restart keeps all of it."""

    def __init__(self, engine: Engine) -> None:
        self.engine = engine
        meta.create_all(engine)
        migrate(engine)

    def get(self, key: str) -> str | None:
        with self.engine.connect() as c:
            return c.execute(select(settings.c.value).where(settings.c.key == key)).scalar()

    def put(self, key: str, value: str) -> None:
        with self.engine.begin() as c:
            if c.execute(select(settings.c.key).where(settings.c.key == key)).first():
                c.execute(settings.update().where(settings.c.key == key).values(value=value))
            else:
                c.execute(settings.insert().values(key=key, value=value))

    def add_buyer(self, buyer_id: str, name: str, kind: str, mandi: str, by: str, at: datetime,
                  crops: list[str] | None = None) -> None:
        with self.engine.begin() as c:
            c.execute(buyers.insert().values(buyer_id=buyer_id, name=name, kind=kind, mandi=mandi, registered_by=by,
                                             created_at=at, crops=json.dumps(crops) if crops is not None else None))

    def buyer(self, buyer_id: str) -> dict | None:
        with self.engine.connect() as c:
            r = c.execute(select(buyers).where(buyers.c.buyer_id == buyer_id)).first()
        return _buyer_row(r)

    # ---- a buyer's standing needs: crop, quintals, week. Never a price
    def add_need(self, buyer_id: str, crop: str, quantity_qtl: float, week_start: str, at: datetime) -> int:
        with self.engine.begin() as c:
            return int(c.execute(needs.insert().values(buyer_id=buyer_id, crop=crop, quantity_qtl=quantity_qtl,
                                                       week_start=week_start, created_at=at, open=True))
                       .inserted_primary_key[0])

    def needs_of(self, buyer_id: str) -> list[dict]:
        with self.engine.connect() as c:
            rows = c.execute(select(needs).where(needs.c.buyer_id == buyer_id, needs.c.open.is_(True))
                             .order_by(needs.c.week_start, needs.c.id)).all()
        return [dict(r._mapping) for r in rows]

    def close_need(self, buyer_id: str, need_id: int) -> bool:
        """Close one of HIS needs. False if there is no open need with that id that is his."""
        with self.engine.begin() as c:
            return c.execute(needs.update().where(needs.c.id == need_id, needs.c.buyer_id == buyer_id,
                                                  needs.c.open.is_(True)).values(open=False)).rowcount == 1

    def open_needs(self, week_start: str) -> list[dict]:
        """Every open need for one week, with the posting buyer's kind and mandi (for the radius)."""
        with self.engine.connect() as c:
            rows = c.execute(select(needs.c.buyer_id, needs.c.crop, needs.c.quantity_qtl, needs.c.week_start,
                                    buyers.c.kind, buyers.c.mandi)
                             .join(buyers, buyers.c.buyer_id == needs.c.buyer_id)
                             .where(needs.c.week_start == week_start, needs.c.open.is_(True))).all()
        return [dict(r._mapping) for r in rows]

    # ---- farmers: a number proved by a one-time code, and the name money is paid to
    def farmer(self, farmer_id: str) -> dict | None:
        with self.engine.connect() as c:
            r = c.execute(select(farmers).where(farmers.c.farmer_id == farmer_id)).first()
        return dict(r._mapping) if r else None

    def save_farmer(self, farmer_id: str, name: str, last4: str, at: datetime, lang: str | None = None) -> None:
        with self.engine.begin() as c:
            if c.execute(select(farmers.c.farmer_id).where(farmers.c.farmer_id == farmer_id)).first():
                c.execute(farmers.update().where(farmers.c.farmer_id == farmer_id)
                          .values(name=name, **({"lang": lang} if lang else {})))
            else:
                c.execute(farmers.insert().values(farmer_id=farmer_id, name=name, phone_last4=last4, created_at=at,
                                                  lang=lang or "kn"))

    def set_farmer_lang(self, farmer_id: str, lang: str) -> None:
        with self.engine.begin() as c:
            c.execute(farmers.update().where(farmers.c.farmer_id == farmer_id).values(lang=lang))

    def put_otp(self, farmer_id: str, code_hash: str, expires_at: datetime) -> None:
        with self.engine.begin() as c:
            c.execute(otps.delete().where(otps.c.farmer_id == farmer_id))
            c.execute(otps.insert().values(farmer_id=farmer_id, code_hash=code_hash, expires_at=expires_at, tries=0))

    def try_otp(self, farmer_id: str, code_hash: str, now: datetime, max_tries: int) -> str:
        """'ok' (and the code is used up), 'wrong', 'expired' or 'locked'. Every try counts."""
        with self.engine.begin() as c:
            r = c.execute(select(otps).where(otps.c.farmer_id == farmer_id)).first()
            if r is None or now > r.expires_at:
                return "expired"
            if r.tries >= max_tries:
                return "locked"
            if r.code_hash != code_hash:
                c.execute(otps.update().where(otps.c.farmer_id == farmer_id).values(tries=r.tries + 1))
                return "wrong"
            c.execute(otps.delete().where(otps.c.farmer_id == farmer_id))
            return "ok"

    # ---- a lender's claim, lodged through the Cafe, to be put to the farmer when he lists
    def add_claim(self, farmer_id: str, trader_id: str, trader_name: str, total_rupees: int, by: str, at: datetime) -> None:
        with self.engine.begin() as c:
            c.execute(claims.insert().values(farmer_id=farmer_id, trader_id=trader_id, trader_name=trader_name,
                                             total_rupees=total_rupees, recorded_by=by, created_at=at, open=True))

    def open_claim(self, farmer_id: str) -> dict | None:
        with self.engine.connect() as c:
            r = c.execute(select(claims).where(claims.c.farmer_id == farmer_id, claims.c.open.is_(True))
                          .order_by(claims.c.id.desc())).first()
        return dict(r._mapping) if r else None

    # ---- transporters onboarded by the Cafe, and the open jobs each has declined
    def add_transporter(self, transporter_id: str, name: str, mandi: str, vehicle: str, capacity_qtl: float, by: str,
                        at: datetime) -> None:
        with self.engine.begin() as c:
            c.execute(transporters.insert().values(transporter_id=transporter_id, name=name, mandi=mandi, vehicle=vehicle,
                                                   capacity_qtl=capacity_qtl, registered_by=by, created_at=at))

    def transporter(self, transporter_id: str) -> dict | None:
        with self.engine.connect() as c:
            r = c.execute(select(transporters).where(transporters.c.transporter_id == transporter_id)).first()
        return dict(r._mapping) if r else None

    def transporter_by_name(self, name: str) -> dict | None:
        with self.engine.connect() as c:
            r = c.execute(select(transporters).where(transporters.c.name == name)).first()
        return dict(r._mapping) if r else None

    def decline(self, transporter_id: str, job_id: str, at: datetime) -> None:
        with self.engine.begin() as c:
            if not c.execute(select(transporter_declines.c.job_id).where(
                    transporter_declines.c.transporter_id == transporter_id,
                    transporter_declines.c.job_id == job_id)).first():
                c.execute(transporter_declines.insert().values(transporter_id=transporter_id, job_id=job_id, at=at))

    def declined(self, transporter_id: str) -> set[str]:
        with self.engine.connect() as c:
            return {r[0] for r in c.execute(select(transporter_declines.c.job_id)
                                            .where(transporter_declines.c.transporter_id == transporter_id))}

    def buyer_by_name(self, name: str) -> dict | None:
        with self.engine.connect() as c:
            r = c.execute(select(buyers).where(buyers.c.name == name)).first()
        return _buyer_row(r)


def _buyer_row(r) -> dict | None:
    if r is None:
        return None
    d = dict(r._mapping)
    d["crops"] = json.loads(d["crops"]) if d.get("crops") else None
    return d


def migrate(engine: Engine) -> None:
    """Columns added after a database was made. `create_all` makes missing tables but never changes one that
    exists, and the local bele.sqlite3 and the live VM database both predate the farmer's language. Adding a
    column with a default keeps every existing row (they are Kannada, the only language there was)."""
    cols = {c["name"] for c in inspect(engine).get_columns("farmers")}
    if "lang" not in cols:
        with engine.begin() as c:
            c.execute(text("ALTER TABLE farmers ADD COLUMN lang VARCHAR NOT NULL DEFAULT 'kn'"))
    # what a buyer buys (the demand view): NULL on older rows, where the kind's default applies
    if "crops" not in {c["name"] for c in inspect(engine).get_columns("buyers")}:
        with engine.begin() as c:
            c.execute(text("ALTER TABLE buyers ADD COLUMN crops TEXT"))
