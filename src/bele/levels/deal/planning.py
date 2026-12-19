"""The farmer's planning screens (same build as the deal lock, not behind its switch): what the price may do, and where
his crop would fetch the most after freight. Read only. Real data only, each figure with its date and source; nothing
is invented when there is no data (empty lists and a note).

  GET /api/farmer/outlook?crop=&mandi=          the last price ("today") and the range with its middle at 4 and 8 weeks:
                                                the driver model where its file covers the yard, else calibrated Chronos-2 (forecast/service.py,
                                                with the held-out coverage and n from the backtest evidence file), and
                                                the observed monthly history from the downloaded Agmarknet rows
                                                (data/raw/<crop>, forecast/data.py), labelled "history, not a forecast"
  GET /api/farmer/prices?crop=&quantity_qtl=&mandi=   markets ranked by net to hand after freight: the research store's
                                                latest row for a market when it has one, else the committed Agmarknet
                                                snapshot; freight from the ranking's truck model; every row an estimate

Who: a registered farmer, by his person key (x-bele-person) or the key of one of his lots.
"""

from __future__ import annotations

from datetime import date
from statistics import median
from typing import Any

from fastapi import HTTPException, Query, Request  # module level: postponed annotations

from bele import constants as C
from bele.api.market import freight
from bele.forecast.service import HORIZON_WEEKS, latest_backtest
from bele.geo import MANDIS
from bele.levels.retention import prices as RP
from bele.market import FREIGHT_NOTE, farm_to_market_km, load_snapshot

HISTORY_LABEL = "history, not a forecast"
FORECAST_LABEL = "calibrated price range from the Chronos-2 model; the held-out coverage says how often such a range held"


def _bad(status: int, code: str, message: str) -> HTTPException:
    return HTTPException(status, {"code": code, "message": message})


def seasonal(data_dir, crop: str, mandi: str) -> list[dict]:
    """By calendar month: the average of each year's mean daily modal price in that month, then the lowest, middle and
    highest of those yearly averages and how many years had data. Observed, not forecast."""
    daily = RP._daily_from_history(data_dir, crop, mandi)
    by: dict[tuple[int, int], list[float]] = {}
    for d, p in daily:
        y, m = int(d[:4]), int(d[5:7])
        by.setdefault((y, m), []).append(p)
    months: dict[int, list[float]] = {}
    for (y, m), ps in sorted(by.items()):
        months.setdefault(m, []).append(sum(ps) / len(ps))
    return [{"month": m, "low": round(min(xs), 1), "median": round(median(xs), 1), "high": round(max(xs), 1),
             "years": len(xs)} for m, xs in sorted(months.items())]


def mount(app: Any, ctx: Any) -> None:
    def farmer_of(request: Request) -> str:
        p = ctx.keys.read(request.headers.get("x-bele-person") or "")
        h = request.headers.get("authorization", "")
        tok = h[7:].strip() if h.lower().startswith("bearer ") else request.headers.get("x-bele-key")
        w = p if p and p[0] == "person" else ctx.keys.read(tok)
        if w is None:
            raise _bad(401, "UNAUTHENTICATED", "a farmer's key is needed for this")
        role, subject = w
        if role == "person":
            if ctx.server.farmer(subject) is None:
                raise _bad(403, "FORBIDDEN", "this number is not registered")
            return subject
        if role == "farmer":
            return ctx.get(subject).farmer_id
        raise _bad(403, "FORBIDDEN", f"a {role} key cannot do this")

    def crop_mandi(crop: str, mandi: str) -> None:
        if crop not in C.CROPS:
            raise _bad(422, "INVALID_INPUT", f"crop: one of {', '.join(C.CROPS)}")
        if mandi not in MANDIS:
            raise _bad(422, "INVALID_INPUT", f"mandi: one of {', '.join(MANDIS)}")

    @app.get("/api/farmer/outlook")
    def outlook(request: Request, crop: str = Query(max_length=20), mandi: str = Query("Davangere", max_length=40)):
        farmer_of(request)
        crop_mandi(crop, mandi)
        fr = ctx.ranges.ranges(crop, mandi) if ctx.ranges is not None else None
        forecast, as_of, model, today = [], None, None, None
        if fr:
            rngs, meta = fr
            today = meta.get("last_price")
            bt = latest_backtest(ctx.evidence, crop) or {}
            by = bt.get("by_horizon_weeks") or {}
            as_of, model = meta.get("as_of"), meta.get("model")
            for r in rngs:
                w = r.horizon_days // 7
                forecast.append({"weeks": w, "low": round(r.low, 1), "mid": round(r.mid, 1), "high": round(r.high, 1),
                                 "held_out_coverage": r.measured_coverage,
                                 "n": (meta.get("coverage_n") or {}).get(w, (by.get(str(w)) or {}).get("n")),
                                 "coverage_measured_on": meta.get("coverage_measured_on"),
                                 "coverage_2015_2017": (meta.get("coverage_of_record_2015_2017") or {}).get(w)})
            forecast = [f for f in forecast if f["weeks"] in HORIZON_WEEKS]
        season = seasonal(ctx.data, crop, mandi)
        notes = []
        if not forecast:
            notes.append(f"no calibrated forecast for {crop} at {mandi}")
        if not season:
            notes.append(f"no downloaded price history for {crop} at {mandi}")
        return {"crop": crop, "mandi": mandi, "as_of": as_of, "today": round(today, 1) if today else None,
                "forecast": forecast, "seasonal": season,
                "labels": {"forecast": FORECAST_LABEL, "seasonal": HISTORY_LABEL},
                "source": {"forecast": (f"{model}, calibrated on the backtest evidence file" if model else None),
                           "seasonal": (("Agmarknet modal price: public mirror to June 2017, data.gov.in after it; daily rows"
                                         if (as_of or "") > "2017-12-31" else
                                         "Agmarknet modal price, public mirror (data/raw), daily rows, arrivals-weighted")
                                        if season else None)},
                "note": "; ".join(notes) or None}

    @app.get("/api/farmer/prices")
    def prices(request: Request, crop: str = Query(max_length=20), quantity_qtl: float = Query(20.0, gt=0, le=10000),
               mandi: str = Query("Davangere", max_length=40)):
        farmer_of(request)
        crop_mandi(crop, mandi)
        snap = load_snapshot(crop)
        rows, dates, used = [], [], set()
        for m in (snap or {}).get("markets", []):
            res = RP._research_rows(ctx.agent.store.engine, crop, m["market"])
            if res:
                price, day, src = res[-1]["modal"], res[-1]["day"], f"research store ({res[-1]['source']})"
                est = res[-1]["estimate"]
            else:
                price, day, src, est = m["modal_price_per_qtl"], m["price_week_of"], snap["source"], False
            used.add(src)
            km = round(farm_to_market_km(mandi, m["market"]), 1)
            fr_ = freight(km, quantity_qtl)
            net = round(price - fr_, 2)
            dates.append(day)
            rows.append({"market": m["market"], "distance_km": km, "price_per_qtl": round(float(price), 2),
                         "price_as_of": day, "freight_per_qtl": fr_, "net_per_qtl": net,
                         "net_to_hand_rupees": int(round(net * quantity_qtl)), "estimate": True,
                         "price_estimated": bool(est)})
        rows.sort(key=lambda r: (-r["net_per_qtl"], r["distance_km"], r["market"]))
        as_of = max(dates) if dates else None
        age = (ctx.clock.now().date() - date.fromisoformat(as_of[:10])).days if as_of else None
        return {"crop": crop, "mandi": mandi, "quantity_qtl": quantity_qtl, "as_of": as_of, "age_days": age,
                "rows": rows, "source": sorted(used),
                "note": (f"real prices, the latest in the data ({as_of})"
                         + ("" if age == 0 else ", not today's") + "; net is the price less an estimated "
                         f"truck hire ({FREIGHT_NOTE}); before any yard charges" if rows else
                         f"no market price data for {crop} in Bele yet, so no markets are shown")}
