"""Who needs this crop this week: the farmer's side of what buyers have posted.

Pure functions, no I/O. A buyer posts a standing need (crop, quintals, week). The farmer is told only how many
buyers within the invite radius need his crop this week, by kind, and how much they want in all. Never who they
are, never a price, never one buyer's quantity: bids are sealed, and a need is not a bid. It is the same rule as
the village load, which buyers see as a size only.
"""

from __future__ import annotations

import re
from datetime import date, timedelta

from bele import constants as C
from bele.geo import MANDIS, road_km

KIND_ORDER = ("trader", "processor", "fpo", "bulk", "retailer")
"""The order kinds are read out in: the yard first, the others after it."""

assert set(KIND_ORDER) == set(C.BUYER_KINDS)


def week_start(d: date) -> date:
    """The Monday of the week `d` falls in."""
    return d - timedelta(days=d.weekday())


def parse_week(text: str) -> date:
    """A week as a buyer may give it: an ISO week ("2026-W51") or any date in it ("2026-12-16"). Returns its Monday."""
    t = text.strip()
    m = re.fullmatch(r"(\d{4})-W(\d{2})", t)
    if m:
        return date.fromisocalendar(int(m.group(1)), int(m.group(2)), 1)
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", t):
        return week_start(date.fromisoformat(t))
    raise ValueError("week: give an ISO week like 2026-W51 or a date in that week like 2026-12-16")


def summarize(needs: list[dict], crop: str, home_mandi: str, week: date,
              radius_km: float = C.INVITE_RADIUS_KM) -> dict:
    """Count the buyers within `radius_km` of `home_mandi` who need `crop` in `week`. Each need is a dict with
    buyer_id, kind, mandi, crop, quantity_qtl, week_start. A buyer counts once however many needs he posted."""
    wk = week_start(week).isoformat()
    kinds: dict[str, str] = {}
    qty = 0.0
    simulated = False
    for n in needs:
        if n["crop"] != crop or n["week_start"] != wk or n["mandi"] not in MANDIS or home_mandi not in MANDIS \
                or road_km(home_mandi, n["mandi"]) > radius_km:
            continue
        kinds[n["buyer_id"]] = n["kind"]
        qty += float(n["quantity_qtl"])
        simulated = simulated or bool(n.get("simulated"))
    by_kind = {k: sum(1 for v in kinds.values() if v == k) for k in KIND_ORDER}
    return {"crop": crop, "week_start": wk, "within_km": radius_km, "home_mandi": home_mandi,
            "buyers": len(kinds), "by_kind": {k: n for k, n in by_kind.items() if n},
            "quantity_qtl": round(qty, 2), "includes_simulated": simulated}

