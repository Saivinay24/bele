"""L1, the shared research engine (final spec, 16 Dec 2026). Once a day per crop per mandi, every price source into one
store with its date and source; gaps filled by rules and always flagged `estimate: true` with the method. Reused by
every user: one store on the app's database, read by any signed key.

    GET  /api/research/prices?crop=&mandi=&radius_km=   any signed Bele key
    GET  /api/research/status                           public: sources and their state, as_of, age, rows, last cost
    POST /api/research/run                              the Cafe's key, or the demo key when demo mode is on

"Today" in the prototype is the date of the cached real snapshot (F10), printed with its age in days on every answer
that carries a price. The model is never called here: no figure in this level comes from a language model.
Never returned by any endpoint here: a farmer, a lot, a bid, a buyer, dues, a key.
"""

from __future__ import annotations

import threading
from datetime import date
from typing import Any

from fastapi import HTTPException, Query, Request  # module level: postponed annotations
from pydantic import BaseModel, Field

from bele import constants as C
from bele.levels.research import params as P
from bele.levels.research.engine import MARKETS, district_of, latest_week, road_km, run_daily, seed_snapshot, \
    snapshot_day
from bele.levels.research.sources import AgmarknetMirror, DataGovIn, DataGovInFiles
from bele.levels.research.store import ResearchStore, as_api

PRICES, STATUS, RUN = "/api/research/prices", "/api/research/status", "/api/research/run"

# who may read each GET (levels.declared_gets; the privacy matrix reads it). Prices: any signed key, so every role.
GETS = {"public": {STATUS}, "farmer": {PRICES}, "buyer": {PRICES}, "transporter": {PRICES}, "machine": {PRICES},
        "operator": {PRICES}}
GET_QUERY = {PRICES: {"crop": "maize"}}
GET_ALSO_OK: dict[str, list[int]] = {}

LABEL = ("real cached snapshot of Agmarknet prices, not today's market: dated {as_of}, {age} days old by the server's "
         "clock")
LIVE_LABEL = ("real Agmarknet prices from data.gov.in, the newest day reported: dated {as_of}, {age} days old by the "
              "server's clock")


class RunIn(BaseModel):
    day: date | None = None
    crops: list[str] | None = Field(default=None, max_length=10)


def build_sources(root) -> list:
    from bele.forecast import live

    if live.enabled():  # the rows the live layer keeps on disk; a research run never waits on the network
        return [AgmarknetMirror(root / "data" / "raw"), DataGovInFiles(root / "data")]
    return [AgmarknetMirror(root / "data" / "raw"), DataGovIn(set(MARKETS))]


def mount(app: Any, ctx: Any) -> None:
    store = ResearchStore(ctx.agent.store.engine)
    sources = build_sources(ctx.root)
    seed_lock = threading.Lock()
    app.state.research = {"store": store, "sources": sources}

    def signed(request: Request) -> tuple[str, str]:
        h = request.headers.get("authorization", "")
        tok = h[7:].strip() if h.lower().startswith("bearer ") else request.headers.get("x-bele-key")
        who = ctx.keys.read(tok)
        if who is None:
            raise HTTPException(401, {"code": "UNAUTHENTICATED", "message": "a Bele key is needed for this"})
        return who

    def ensure(crop: str) -> None:
        """The first read of a crop fills the shared store from the cached snapshot (once; later reads reuse it)."""
        day = snapshot_day(crop, sources)
        behind = lambda: store.last_day(crop) is None or (day is not None and store.last_day(crop) < day.isoformat())  # noqa: E731
        if behind():  # never run, or the snapshot has moved on since (live prices: a new day came in)
            with seed_lock:
                if behind():
                    seed_snapshot(store, sources, crop, ctx.clock.now())

    def age(as_of: str | None) -> dict[str, Any]:
        today = ctx.clock.now().date()
        if as_of is None:
            return {"as_of": None, "today": today.isoformat(), "age_days": None, "label": "no research run yet"}
        days = (today - date.fromisoformat(as_of)).days
        return {"as_of": as_of, "today": today.isoformat(), "age_days": days,
                "label": (LIVE_LABEL if as_of > "2017-12-31" else LABEL).format(as_of=as_of, age=f"{days:,}")}

    def check_crop(crop: str) -> str:
        crop = crop.strip().lower()
        if crop not in C.CROPS:
            raise HTTPException(422, {"code": "INVALID_INPUT", "message": f"crop: one of {', '.join(C.CROPS)}"})
        return crop

    @app.get(PRICES)
    def prices(request: Request, crop: str = Query(default="maize", max_length=20),
               mandi: str | None = Query(default=None, max_length=40),
               radius_km: float | None = Query(default=None, gt=0, le=500)):
        signed(request)
        crop = check_crop(crop)
        if mandi is not None and mandi not in MARKETS:
            raise HTTPException(422, {"code": "INVALID_INPUT", "message": f"mandi: one of {', '.join(MARKETS)}"})
        if radius_km is not None and mandi is None:
            raise HTTPException(422, {"code": "INVALID_INPUT", "message": "radius_km needs a mandi"})
        ensure(crop)
        as_of = store.last_day(crop)
        if mandi is None:
            chosen = [(m, None) for m in MARKETS]
        elif radius_km is None:
            chosen = [(mandi, 0.0)]
        else:
            chosen = sorted(((m, round(road_km(mandi, m), 1)) for m in MARKETS if road_km(mandi, m) <= radius_km),
                            key=lambda x: (x[1], x[0]))
        rows = []
        for m, km in chosen:
            mine = store.rows(crop, market=m, until=as_of) if as_of else []
            latest = mine[-1] if mine else None
            rows.append({"market": m, "district": district_of(m), "distance_km": km,
                         "latest": as_api(latest) if latest else None,
                         "week": latest_week([r for r in mine if not r["estimate"]])})
        return {"crop": crop, **age(as_of), "mandi": mandi, "radius_km": radius_km,
                "distance_note": ("estimated road distance between town centres (great circle x 1.3); not a routed "
                                  "distance") if mandi else None,
                "estimate_note": ("a row with estimate true was not reported that day: its method says how it was "
                                  "filled (own last real price within 7 days, or nearby yards the same day)"),
                "markets": rows, **store.counts(crop)}

    @app.get(STATUS)
    def status():
        if ctx.demo_on:  # demo mode: the store has run once (maize, from the cached snapshot) before anyone presses run
            ensure("maize")
        last = store.runs()[-1] if store.runs() else None
        as_of = store.last_day()
        from bele.forecast import live

        return {**age(as_of), "live_prices": live.status(ctx.data),
                "sources": [{"name": s.name, "real": s.real, "url": s.url, "status": s.status("maize")}
                            for s in sources],
                "also_checked": P.SOURCES_CHECKED, "mapping": P.BOLBHAV, "markets": list(MARKETS),
                **store.counts(),
                "last_run": last, "model_used": False,
                "rules": {"own_last_days": P.OWN_LAST_DAYS, "neighbour_radius_km": P.NEIGHBOUR_RADIUS_KM,
                          "neighbour_min": P.NEIGHBOUR_MIN}}

    @app.post(RUN)
    def run(request: Request, body: RunIn | None = None):
        role, _sub = signed(request)
        if not (role == "operator" or (role == "demo" and ctx.demo_on)):
            raise HTTPException(403, {"code": "FORBIDDEN", "message": f"a {role} key cannot do this"})
        body = body or RunIn()
        crops = [check_crop(c) for c in (body.crops or ["maize"])]
        today = ctx.clock.now().date()
        if body.day is not None and not (date(2008, 1, 1) <= body.day <= today):
            raise HTTPException(422, {"code": "INVALID_INPUT", "message": "day: from 2008-01-01 to today"})
        out = []
        with seed_lock:
            for crop in crops:
                if body.day is None:  # the cached snapshot's window, ending on its date (F10)
                    runs = seed_snapshot(store, sources, crop, ctx.clock.now())
                    day = snapshot_day(crop, sources)
                    out.append({"crop": crop, "day": day.isoformat() if day else None, "days_run": len(runs),
                                "already_run": all(r["already_run"] for r in runs) if runs else None,
                                "last": runs[-1] if runs else None})
                else:
                    r = run_daily(store, sources, body.day, [crop], ctx.clock.now())[0]
                    out.append({"crop": crop, "day": body.day.isoformat(), "days_run": 1,
                                "already_run": r["already_run"], "last": r})
        return {"runs": out, **store.counts()}
