"""Harvest machines the Cafe has onboarded and the bookings made for them, next to the cases in the same database.

A machine (combine harvester, thresher, maize sheller) has a base mandi, the rate its owner posts per acre and the
dates it is free. A booking is one machine for one lot on one day. The rate is copied onto the booking when it is
made, so a later change of rate does not change a hire already agreed. Nothing here touches a case's money: the hire
is paid directly to the owner, outside Bele's settlement.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import Column, DateTime, Float, MetaData, String, Table, select
from sqlalchemy.engine import Engine

meta = MetaData()

machines = Table(
    "machines", meta,
    Column("machine_id", String, primary_key=True),
    Column("name", String, nullable=False),
    Column("kind", String, nullable=False),  # combine_harvester | thresher | maize_sheller
    Column("mandi", String, nullable=False),  # base mandi: distance is measured from here
    Column("village", String, nullable=True),
    Column("rate_rupees_per_acre", Float, nullable=False),  # what the owner posts; never computed by Bele
    Column("free_from", String, nullable=False),  # ISO date, inclusive
    Column("free_to", String, nullable=False),  # ISO date, inclusive
    Column("registered_by", String, nullable=False),
    Column("created_at", DateTime, nullable=False),
)

harvest_bookings = Table(
    "harvest_bookings", meta,
    Column("booking_id", String, primary_key=True),  # random, opens nothing else; never a case id
    Column("machine_id", String, nullable=False, index=True),
    Column("case_id", String, nullable=False, index=True),
    Column("date", String, nullable=False),  # ISO date of the harvest day
    Column("acres", Float, nullable=False),
    Column("rate_rupees_per_acre", Float, nullable=False),  # the owner's posted rate when the request was made
    Column("status", String, nullable=False),  # requested | accepted | declined | done | cancelled
    Column("booked_by", String, nullable=False),  # farmer | buyer
    Column("booker", String, nullable=False),  # the key subject that booked: the case id (farmer) or the buyer id
    Column("created_at", DateTime, nullable=False),
    Column("updated_at", DateTime, nullable=False),
)

MACHINE_FIELDS = ("rate_rupees_per_acre", "free_from", "free_to")


class MachineStore:
    def __init__(self, engine: Engine) -> None:
        self.engine = engine
        meta.create_all(engine)  # also on an old database: the two tables are made at startup if missing

    # ---- machines
    def add(self, machine_id: str, name: str, kind: str, mandi: str, village: str | None, rate: float, free_from: str,
            free_to: str, by: str, at: datetime) -> None:
        with self.engine.begin() as c:
            c.execute(machines.insert().values(machine_id=machine_id, name=name, kind=kind, mandi=mandi, village=village,
                                               rate_rupees_per_acre=rate, free_from=free_from, free_to=free_to,
                                               registered_by=by, created_at=at))

    def get(self, machine_id: str) -> dict | None:
        with self.engine.connect() as c:
            r = c.execute(select(machines).where(machines.c.machine_id == machine_id)).first()
        return dict(r._mapping) if r else None

    def by_name(self, name: str) -> dict | None:
        with self.engine.connect() as c:
            r = c.execute(select(machines).where(machines.c.name == name)).first()
        return dict(r._mapping) if r else None

    def all(self) -> list[dict]:
        with self.engine.connect() as c:
            return [dict(r._mapping) for r in c.execute(select(machines).order_by(machines.c.created_at))]

    def update(self, machine_id: str, **kw) -> None:
        bad = set(kw) - set(MACHINE_FIELDS)
        if bad:
            raise ValueError(f"not a machine field: {bad}")
        with self.engine.begin() as c:
            c.execute(machines.update().where(machines.c.machine_id == machine_id).values(**kw))

    # ---- bookings
    def add_booking(self, booking_id: str, machine_id: str, case_id: str, date: str, acres: float, rate: float,
                    booked_by: str, booker: str, at: datetime) -> None:
        with self.engine.begin() as c:
            c.execute(harvest_bookings.insert().values(booking_id=booking_id, machine_id=machine_id, case_id=case_id,
                                                       date=date, acres=acres, rate_rupees_per_acre=rate,
                                                       status="requested", booked_by=booked_by, booker=booker,
                                                       created_at=at, updated_at=at))

    def booking(self, booking_id: str) -> dict | None:
        with self.engine.connect() as c:
            r = c.execute(select(harvest_bookings).where(harvest_bookings.c.booking_id == booking_id)).first()
        return dict(r._mapping) if r else None

    def bookings_of_machine(self, machine_id: str) -> list[dict]:
        with self.engine.connect() as c:
            rows = c.execute(select(harvest_bookings).where(harvest_bookings.c.machine_id == machine_id)
                             .order_by(harvest_bookings.c.created_at.desc(), harvest_bookings.c.booking_id)).all()
        return [dict(r._mapping) for r in rows]

    def bookings_of_case(self, case_id: str) -> list[dict]:
        with self.engine.connect() as c:
            rows = c.execute(select(harvest_bookings).where(harvest_bookings.c.case_id == case_id)
                             .order_by(harvest_bookings.c.created_at)).all()
        return [dict(r._mapping) for r in rows]

    def set_status(self, booking_id: str, status: str, at: datetime) -> None:
        with self.engine.begin() as c:
            c.execute(harvest_bookings.update().where(harvest_bookings.c.booking_id == booking_id)
                      .values(status=status, updated_at=at))
