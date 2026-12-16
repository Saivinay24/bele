"""A registered transporter's schedule: one fixed block per accepted job, and an overlap check. Nothing else.

There is no route, no travel time and no optimiser here, on purpose. A job blocks his truck for the half-open
interval [pickup_at, pickup_at + C.TRANSPORT_JOB_BLOCK_HOURS); a new job may be accepted only if its block overlaps
none of the blocks he already holds. Two blocks that only touch (one ends at the minute the other starts) do not
overlap.
"""

from __future__ import annotations

from datetime import datetime, timedelta

from bele import constants as C


def block(pickup_at: datetime, hours: float = C.TRANSPORT_JOB_BLOCK_HOURS) -> tuple[datetime, datetime]:
    """The interval a job holds the truck: [pickup_at, pickup_at + hours)."""
    return pickup_at, pickup_at + timedelta(hours=hours)


def overlaps(a: tuple[datetime, datetime], b: tuple[datetime, datetime]) -> bool:
    """Half-open intervals [start, end): true when they share any instant. Touching ends do not overlap."""
    return a[0] < b[1] and b[0] < a[1]


def first_clash(new: tuple[datetime, datetime], held: list[tuple[str, tuple[datetime, datetime]]]) -> str | None:
    """The id of the first held job whose block overlaps `new`, in the order given, or None."""
    for job_id, blk in held:
        if overlaps(new, blk):
            return job_id
    return None
