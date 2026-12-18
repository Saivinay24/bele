"""The farmer's agenda (final spec F11): standing crops, their phase, the agent's next action, and alerts made on clock
ticks. An alert never acts: writing one inserts a row in retention_alerts and nothing else. No case event, no round,
no money, no state change.

Phases (code, from dates and the case file, never from the model):
  growing      no lot of this crop listed since the crop was entered, and harvest is more than PREHARVEST_DAYS away
  pre_harvest  harvest within PREHARVEST_DAYS (and not yet listed)
  selling      the harvest day has come and nothing is listed yet (next action: list the lot, with his confirm, through
               the ordinary listing route), or a lot of this crop is in the sale (any state but stored, paid, stopped)
  stored       the lot is in the warehouse (State.STORED)
  done         the lot was paid out or the agent stopped and handed it back

A lot is linked to a standing crop when it is the newest lot of the same crop by the same farmer listed on or after the
day the crop was entered. A lot in storage that no standing crop links is an agenda item of its own (daily watch).

Ticks: weekly while growing (every GROWING_TICK_DAYS from the day the crop was entered), daily before harvest and while
stored. The ticks between the last one written and today (by the server's clock, which the demo can move) are written
whenever the agenda is read or the tick control is called; at most ALERT_CATCHUP_MAX per item, the latest, and the
number not written is kept. A tick written late carries the data available when it was written, and says so.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from bele import constants as C
from bele.agent.case import CaseView, State
from bele.domain.decision import recommend
from bele.lang import DEFAULT as DEFAULT_LANG
from bele.lang import en_messages
from bele.lang import get as get_lang
from bele.lang.en import CROPS as CROPS_EN

from . import params as P
from .prices import price_today

TICKED = {"growing": P.GROWING_TICK_DAYS, "pre_harvest": P.DAILY_TICK_DAYS, "stored": P.DAILY_TICK_DAYS}


def created_day(v: CaseView) -> date:
    return v.events[0].at.date()


def linked_case(crop: dict, views: list[CaseView]) -> CaseView | None:
    since = date.fromisoformat(crop["created_at"][:10])
    mine = [v for v in views if v.lot and v.lot.crop == crop["crop"] and created_day(v) >= since]
    return max(mine, key=lambda v: (v.events[0].at, v.case_id)) if mine else None


def case_phase(v: CaseView) -> str:
    if v.state is State.STORED:
        return "stored"
    if v.state is State.PAID or v.state is State.STOPPED:
        return "done"
    return "selling"


def crop_phase(crop: dict, case: CaseView | None, day: date) -> str:
    if case is not None and created_day(case) <= day:
        return case_phase(case)
    to_harvest = (date.fromisoformat(crop["harvest_date"]) - day).days
    if to_harvest > P.PREHARVEST_DAYS:
        return "growing"
    if to_harvest > 0:
        return "pre_harvest"
    return "selling"


def is_due(phase: str, day: date, anchor: date) -> bool:
    step = TICKED.get(phase)
    return step is not None and (day - anchor).days % step == 0


class Agenda:
    def __init__(self, ctx, store) -> None:
        self.ctx, self.store = ctx, store

    # ------------------------------------------------------------ the items of one farmer
    def items(self, fid: str) -> list[dict[str, Any]]:
        views = self.ctx.agent.views_of(fid)
        out, linked = [], set()
        for crop in self.store.crops_of(fid):
            case = linked_case(crop, views)
            if case is not None:
                linked.add(case.case_id)
            out.append({"item": f"crop:{crop['id']}", "crop_record": crop, "case": case,
                        "crop": crop["crop"], "mandi": crop["home_mandi"]})
        for v in views:
            if v.state is State.STORED and v.case_id not in linked and v.lot:
                out.append({"item": f"case:{v.case_id}", "crop_record": None, "case": v, "crop": v.lot.crop,
                            "mandi": v.lot.home_mandi})
        return out

    def phase(self, it: dict, day: date) -> str:
        if it["crop_record"] is None:
            return case_phase(it["case"])
        return crop_phase(it["crop_record"], it["case"], day)

    # ------------------------------------------------------------ ticks
    def tick(self, fid: str, today: date | None = None) -> int:
        """Write the alerts due for this farmer's items up to today. Returns how many were written. Inserts alert rows
        and tick marks only."""
        today = today or self.ctx.clock.now().date()
        made = 0
        for it in self.items(fid):
            last, skipped = self.store.last_tick(it["item"])
            if it["crop_record"] is not None:
                anchor = date.fromisoformat(it["crop_record"]["created_at"][:10])
            else:
                anchor = today if last is None else date.fromisoformat(last)
            start = anchor if last is None else date.fromisoformat(last) + timedelta(days=1)
            due = []
            d = start
            while d <= today:
                ph = self.phase(it, d)
                if is_due(ph, d, anchor):
                    due.append((d, ph))
                d += timedelta(days=1)
            if len(due) > P.ALERT_CATCHUP_MAX:
                skipped += len(due) - P.ALERT_CATCHUP_MAX
                due = due[-P.ALERT_CATCHUP_MAX:]
            for d, ph in due:
                data = self.alert_data(it, ph, d, today)
                made += self.store.add_alert(it["item"], fid, d.isoformat(), ph, data, self.ctx.clock.now().isoformat())
            if start <= today:
                self.store.set_tick(it["item"], fid, today.isoformat(), skipped)
        return made

    def alert_data(self, it: dict, phase: str, day: date, today: date) -> dict[str, Any]:
        """The figures of one alert, all from code: the price near him (with its source and date), the forecast range
        for harvest week, who needs the crop this week, or the existing sell-or-store rule for a stored lot."""
        crop, mandi = it["crop"], it["mandi"]
        price = price_today(self.ctx.agent.store.engine, self.ctx.price_book, crop, mandi)
        data: dict[str, Any] = {"phase": phase, "crop": crop, "mandi": mandi, "price": price,
                                "written_late": day < today, "acts": False}
        cr = it["crop_record"]
        if cr is not None and phase in ("growing", "pre_harvest"):
            h = date.fromisoformat(cr["harvest_date"])
            data.update({"harvest_date": h.isoformat(), "days_to_harvest": (h - day).days,
                         "preharvest_from": (h - timedelta(days=P.PREHARVEST_DAYS)).isoformat()})
        if phase == "pre_harvest":
            data["range"] = self.harvest_range(crop, mandi, data["days_to_harvest"])
            dm = self.ctx.agent.demand(crop, mandi)
            data["demand"] = {"buyers": dm["buyers"], "quantity_qtl": dm["quantity_qtl"], "week_start": dm["week_start"],
                              "within_km": dm["within_km"], "includes_simulated": dm["includes_simulated"]}
        if phase == "stored":
            data["rule"] = self.storage_rule(crop, mandi, price)
        return data

    def harvest_range(self, crop: str, mandi: str, days_to_harvest: int) -> dict | None:
        fr = self.ctx.ranges.ranges(crop, mandi) if self.ctx.ranges is not None else None
        if not fr:
            return None
        rngs, meta = fr
        r = min(rngs, key=lambda r: (abs(r.horizon_days - days_to_harvest), r.horizon_days))
        return {"low": round(r.low, 1), "mid": round(r.mid, 1), "high": round(r.high, 1), "horizon_days": r.horizon_days,
                "measured_coverage": r.measured_coverage, "model": meta.get("model"), "as_of": meta.get("as_of"),
                "note": f"the forecast horizon nearest to harvest ({r.horizon_days} days); an 80% range, not a promise",
                "estimate": True}

    def storage_rule(self, crop: str, mandi: str, price: dict | None) -> dict | None:
        """domain/decision.recommend, unchanged, on today's market price near him (a stored lot has no bids). Both
        sides are market prices, so the selling cost is 0 on each (said on the response)."""
        fr = self.ctx.ranges.ranges(crop, mandi) if self.ctx.ranges is not None else None
        if not fr or not price:
            return None
        rngs, meta = fr
        rec = recommend(crop, price["per_qtl"], rngs)
        sv = rec.store_value
        return {"action": rec.action.value, "reason": rec.reason, "horizon_days": rec.horizon_days,
                "best_now_per_qtl": price["per_qtl"], "min_gain_per_qtl": C.MIN_STORE_GAIN_PER_QTL,
                "store_low": round(sv.low, 1) if sv else None, "store_mid": round(sv.mid, 1) if sv else None,
                "gain_low_per_qtl": round(sv.low - price["per_qtl"], 1) if sv else None,
                "basis": "the sell-or-store rule (domain/decision.py) on today's market price near him; a market price "
                         "on both sides, so no selling cost is taken off either",
                "forecast_as_of": meta.get("as_of")}

    # ------------------------------------------------------------ what the farmer reads
    def next_action(self, it: dict, phase: str, today: date) -> dict[str, Any] | None:
        cr, case = it["crop_record"], it["case"]
        if phase == "growing":
            anchor = date.fromisoformat(cr["created_at"][:10])
            nxt = anchor + timedelta(days=((today - anchor).days // P.GROWING_TICK_DAYS + 1) * P.GROWING_TICK_DAYS)
            return {"what": "weekly_check", "when": nxt.isoformat(), "by": "agent",
                    "then": f"daily alerts from {(date.fromisoformat(cr['harvest_date']) - timedelta(days=P.PREHARVEST_DAYS)).isoformat()}"}
        if phase == "pre_harvest":
            return {"what": "daily_price_watch", "when": (today + timedelta(days=1)).isoformat(), "by": "agent",
                    "then": f"list the lot on or after {cr['harvest_date']}, with your confirm"}
        if phase == "selling" and case is None:
            return {"what": "list_the_lot", "when": today.isoformat(), "by": "farmer",
                    "how": "POST /api/cases (the ordinary listing route); nothing is listed without his confirm"}
        if phase == "selling":
            return {"what": "follow_the_sale", "when": today.isoformat(), "by": "agent", "case_state": case.state.value}
        if phase == "stored":
            return {"what": "daily_storage_watch", "when": (today + timedelta(days=1)).isoformat(), "by": "agent",
                    "to_sell": f"POST /api/cases/{case.case_id}/relist asks buyers again; the sale still needs his yes"}
        return None

    def render(self, data: dict, lang: str) -> str:
        M, crop = messages_and_crop(lang, data["crop"])
        ph = data["phase"]
        parts = []
        if ph == "growing":
            parts.append(M["ret_growing"].format(crop=crop, days=data["days_to_harvest"], date=data["harvest_date"],
                                                 start=data["preharvest_from"]))
        elif ph == "pre_harvest":
            parts.append(M["ret_preharvest"].format(crop=crop, days=data["days_to_harvest"], date=data["harvest_date"]))
        elif ph == "stored":
            rule = data.get("rule")
            if rule is None:
                parts.append(M["ret_stored_noforecast"].format(crop=crop))
            elif rule["action"] == "store":
                parts.append(M["ret_stored_wait"].format(crop=crop, gain=f"{rule['gain_low_per_qtl']:.0f}"))
            else:
                parts.append(M["ret_stored_sell"].format(crop=crop))
        p = data.get("price")
        if p:
            # the mandi in his script and the source in his words: the price book's source is an English note
            # ("illustrative price, not market data (...)") and was printed as it is inside a Kannada line
            src = p["as_of"] or (M["ret_src_illustrative"] if "illustrative" in str(p["source"]) else p["source"])
            parts.append(M["ret_price"].format(mandi=M.get("ret_mandi_" + str(data["mandi"]).lower().replace(".", "").replace(" ", "_"), data["mandi"]),
                                               price=f"{p['per_qtl']:.0f}", src=src))
        if ph == "pre_harvest" and data.get("range"):
            r = data["range"]
            parts.append(M["ret_range"].format(low=f"{r['low']:.0f}", high=f"{r['high']:.0f}"))
        if ph == "pre_harvest" and data.get("demand"):
            parts.append(M["ret_demand"].format(n=data["demand"]["buyers"], crop=crop))
        parts.append(M["ret_tells_only"])
        return "".join(parts)

    def for_farmer(self, fid: str) -> dict[str, Any]:
        today = self.ctx.clock.now().date()
        written = self.tick(fid, today)
        f = self.ctx.server.farmer(fid) if hasattr(self.ctx.server, "farmer") else None
        lang = (f or {}).get("lang") or DEFAULT_LANG
        items = []
        for it in self.items(fid):
            ph = self.phase(it, today)
            cr, case = it["crop_record"], it["case"]
            _last, skipped = self.store.last_tick(it["item"])
            alerts = [{"day": a["day"], "phase": a["phase"], "said": self.render(a["data"], lang),
                       "said_en": self.render(a["data"], "en") if lang != "en" else None,
                       "figures": a["data"], "acts": False}
                      for a in self.store.alerts(it["item"], P.ALERTS_SHOWN)]
            items.append({"item": it["item"], "crop": it["crop"], "phase": ph,
                          "standing_crop": ({k: cr[k] for k in ("id", "crop", "acres", "harvest_date", "home_mandi",
                                                                 "village_cluster", "created_at")} if cr else None),
                          "case_id": case.case_id if case else None,
                          "case_state": case.state.value if case else None,
                          "next_action": self.next_action(it, ph, today),
                          "alerts": alerts, "alerts_not_written_on_catch_up": skipped})
        return {"today": today.isoformat(), "lang": lang, "items": items, "alerts_written_now": written,
                "rule": ("alerts are written on clock ticks: weekly while growing, daily in the "
                         f"{P.PREHARVEST_DAYS} days before harvest and daily while stored; an alert tells, it never "
                         "acts: no round is opened, no money moves and no lot changes state")}


def messages_and_crop(lang: str, crop: str) -> tuple[dict[str, str], str]:
    """The sentence table and the crop's name in a farmer language, or the English mirror for "en"."""
    if lang == "en":
        return en_messages(), CROPS_EN.get(crop, crop)
    L = get_lang(lang)
    return L.messages, L.crops.get(crop, crop)
