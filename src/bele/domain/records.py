"""What each party earns by finishing the sale on Bele, read off the case files. Pure functions over case views.

A sale agreed over the phone after hearing Bele's prices leaves none of this behind:
  passbook         the farmer's dated record of what he sold, what reached him, and every debt cleared with the
                   lender's own receipt. He can show it to a bank or a society when he asks for a crop loan
  seller_record    what a buyer may see about an unnamed seller: how his past lots weighed and tested against
                   what he said
  buyer_standing   how a buyer has paid: on the day he promised, late, or never. Farmers hear it; a buyer who
                   never paid is not invited for a while
  supply_calendar  what is coming up for sale, by crop, mandi area and week, as counts and weights only

Nothing here names a farmer to a buyer or a buyer's price to anyone.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, timedelta
from typing import Any, Iterable

from bele.agent.case import CaseView, State

WEIGHT_AS_SAID_PCT = 0.01
"""[ours] A lot counts as "at the weight he said" when the farm-gate scale is within 1% of the declared weight."""


def _paid_at(v: CaseView) -> datetime | None:
    return next((e.at for e in reversed(v.events) if e.type in ("paid_out", "loan_paid_out")), None)


def passbook(views: Iterable[CaseView]) -> dict[str, Any]:
    """One farmer's completed sales and loans, newest first, with a summary a lender can read at a glance."""
    entries: list[dict[str, Any]] = []
    for v in views:
        at = _paid_at(v)
        if at is None or not v.lot:
            continue
        if v.loan and v.loan.get("paid_out"):
            loan_at = next((e.at for e in v.events if e.type == "loan_paid_out"), at)
            entries.append({
                "kind": "warehouse_loan", "date": loan_at.date().isoformat(), "case_id": v.case_id, "crop": v.lot.crop,
                "quantity_qtl": v.lot.quantity_qtl, "loan_paise": v.loan.get("amount_paise"),
                "lender_name": v.dues.trader_name if v.dues else None,
                "lender_paid_paise": v.loan.get("trader_paise", 0), "in_hand_paise": v.loan.get("farmer_paise", 0)})
        if v.state is State.PAID and v.settlement and v.settlement.get("paid_out"):
            s = v.settlement
            bid = next((r for r in v.ranking if v.chosen and r["bid_id"] == v.chosen.get("bid_id")), None)
            lender = sum(p["paise"] for p in s["payouts"] if p["to"].startswith("trader:"))
            bank = sum(p["paise"] for p in s["payouts"] if p["to"].startswith("lender"))
            rec = v.trader_receipt or {}
            entries.append({
                "kind": "sale", "date": at.date().isoformat(), "case_id": v.case_id, "crop": v.lot.crop,
                "quantity_qtl": (v.pickup or {}).get("weighment_qtl", v.lot.quantity_qtl),
                "buyer_name": bid["buyer_name"] if bid else None, "price_per_qtl": bid["price_per_qtl"] if bid else None,
                "sale_paise": s["gross_paise"], "in_hand_paise": s["farmer_paise"],
                "lender_name": v.dues.trader_name if v.dues and lender else None, "lender_paid_paise": lender,
                "bank_loan_repaid_paise": bank,
                # "full" only when the lender himself acknowledged it; otherwise the bank reference is the proof
                "lender_receipt": (rec.get("kind") if rec.get("acknowledged") else "bank_reference") if lender else None,
                "lender_reference": rec.get("utr") if lender else None,
                "dues_left_paise": s.get("dues_carried_forward_paise", 0),
                "weighed_at_farm_gate": bool(v.pickup)})
    entries.sort(key=lambda e: (e["date"], e["case_id"]), reverse=True)
    sales = [e for e in entries if e["kind"] == "sale"]
    return {"entries": entries, "summary": {
        "sales": len(sales), "sold_paise": sum(e["sale_paise"] for e in sales),
        "in_hand_paise": sum(e["in_hand_paise"] for e in sales),
        "repaid_to_lenders_paise": sum(e["lender_paid_paise"] for e in entries),
        "bank_loans_repaid_paise": sum(e.get("bank_loan_repaid_paise", 0) for e in sales),
        "debts_cleared_in_full": sum(1 for e in sales if e["lender_paid_paise"] and not e["dues_left_paise"]),
        "with_lender_receipt": sum(1 for e in sales if e["lender_receipt"] in ("full", "part")),
        "first": entries[-1]["date"] if entries else None, "last": entries[0]["date"] if entries else None}}


def seller_record(views: Iterable[CaseView]) -> dict[str, int]:
    """How this seller's past lots measured at the farm gate against what he had said. No name, no place."""
    lots = as_said = in_spec = refused = 0
    for v in views:
        for e in v.events:
            if e.type == "pickup_refused":
                refused += 1
            elif e.type == "picked_up":
                lots += 1
                d = e.data
                as_said += d["weighment_qtl"] >= d["declared_qtl"] * (1 - WEIGHT_AS_SAID_PCT)
                m, base = d.get("moisture_pct"), d.get("moisture_base_pct")
                in_spec += (m is None or base is None or m <= base)
    return {"lots_loaded": lots, "weight_as_said": as_said, "moisture_in_spec": in_spec, "not_loaded": refused}


def buyer_standing(views: Iterable[CaseView]) -> dict[str, dict[str, Any]]:
    """Per buyer: lots won, paid on the promised day, paid after a reminder, never paid (and when)."""
    out: dict[str, dict[str, Any]] = defaultdict(lambda: {"won": 0, "paid_on_time": 0, "paid_late": 0,
                                                          "never_paid": 0, "last_never_paid_at": None})
    for v in views:
        cur, chased = None, False
        for e in v.events:
            if e.type == "funds_requested":
                cur, chased = e.data.get("buyer_id"), False
            elif e.type == "payment_chased":
                chased = True
            elif e.type == "funds_received" and cur:
                out[cur]["won"] += 1
                out[cur]["paid_late" if chased else "paid_on_time"] += 1
                cur = None
            elif e.type == "recovery" and e.data.get("what") == "buyer_no_funds" and cur:
                out[cur]["won"] += 1
                out[cur]["never_paid"] += 1
                out[cur]["last_never_paid_at"] = e.at.isoformat()
                cur = None
            elif e.type == "sale_cancelled":
                cur = None  # the farmer changed his mind: nothing to hold against the buyer
    return dict(out)


def cooling_off(standing: dict[str, dict[str, Any]], now: datetime, days: int) -> set[str]:
    """Buyers who won a lot and never paid in within the last `days`: not invited until it has passed."""
    return {b for b, s in standing.items()
            if s["last_never_paid_at"] and now - datetime.fromisoformat(s["last_never_paid_at"]) < timedelta(days=days)}


def _week_start(d: date) -> date:
    return d - timedelta(days=d.weekday())


OPEN_FOR_SUPPLY = (State.BIDDING, State.MATCH_WINDOW, State.AWAITING_FARMER, State.STORED)


def supply_calendar(views: Iterable[CaseView], today: date) -> list[dict[str, Any]]:
    """Lots a farmer has agreed to show buyers, grouped by crop, mandi area and the week they are ready. Stored
    crop counts for the current week: it can be sold any day. Counts and quintals only."""
    cells: dict[tuple, dict[str, Any]] = {}
    for v in views:
        if not v.lot or v.state not in OPEN_FOR_SUPPLY or (v.state is not State.STORED and v.chosen):
            continue
        try:
            ready = date.fromisoformat(v.lot.ready_date) if v.lot.ready_date else today
        except ValueError:
            ready = today
        wk = _week_start(max(ready, today))
        key = (v.lot.crop, v.lot.home_mandi, wk)
        c = cells.setdefault(key, {"crop": v.lot.crop, "near": v.lot.home_mandi, "week_start": wk.isoformat(),
                                   "lots": 0, "quantity_qtl": 0.0, "stored_qtl": 0.0, "villages": set()})
        c["lots"] += 1
        c["quantity_qtl"] += v.lot.quantity_qtl
        c["stored_qtl"] += v.lot.quantity_qtl if v.state is State.STORED else 0.0
        c["villages"].add(v.lot.village_cluster)
    rows = [{**c, "villages": len(c["villages"])} for c in cells.values()]
    return sorted(rows, key=lambda r: (r["week_start"], r["crop"], r["near"]))
