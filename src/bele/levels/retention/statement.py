"""The sales record for credit: income by season from finished sales, read off the existing passbook
(domain/records.passbook). It adds nothing a sale did not write: every figure is a sum of passbook entries.

Season: the agricultural year July to June (params.AGRI_YEAR_START_MONTH) and its half, by the sale's date:
"2025-26 kharif half" (July to December 2025) or "2025-26 rabi half" (January to June 2026). Buyer names and case ids
are left out, as on the shared passbook: they are not a lender's business.
"""

from __future__ import annotations

from datetime import date
from typing import Any

from bele.domain import records

from . import params as P


def season_of(day: str) -> str:
    d = date.fromisoformat(day)
    start = d.year if d.month >= P.AGRI_YEAR_START_MONTH else d.year - 1
    half = "kharif half" if d.month >= P.AGRI_YEAR_START_MONTH else "rabi half"
    return f"{start}-{str(start + 1)[2:]} {half}"


def statement(views) -> dict[str, Any]:
    pbk = records.passbook(views)
    seasons: dict[str, dict[str, Any]] = {}
    for e in sorted(pbk["entries"], key=lambda e: e["date"]):
        s = seasons.setdefault(season_of(e["date"]), {
            "season": season_of(e["date"]), "sales": 0, "quantity_qtl": 0.0, "sold_paise": 0, "in_hand_paise": 0,
            "repaid_to_lenders_paise": 0, "bank_loans_repaid_paise": 0, "warehouse_loans": 0,
            "warehouse_loan_paise": 0, "crops": set(), "first": e["date"], "last": e["date"]})
        s["last"] = e["date"]
        s["crops"].add(e["crop"])
        if e["kind"] == "sale":
            s["sales"] += 1
            s["quantity_qtl"] = round(s["quantity_qtl"] + float(e["quantity_qtl"]), 2)
            s["sold_paise"] += e["sale_paise"]
            s["in_hand_paise"] += e["in_hand_paise"]
            s["repaid_to_lenders_paise"] += e["lender_paid_paise"]
            s["bank_loans_repaid_paise"] += e.get("bank_loan_repaid_paise", 0)
        elif e["kind"] == "warehouse_loan":
            s["warehouse_loans"] += 1
            s["warehouse_loan_paise"] += e["loan_paise"] or 0
    rows = [{**s, "crops": sorted(s["crops"])} for s in seasons.values()]
    return {"source": "the farmer's Bele passbook: finished sales only (a sale agreed outside Bele leaves nothing here)",
            "season_rule": ("agricultural year July to June; a sale is counted in the half of the year its date falls in "
                            "(July to December: kharif half; January to June: rabi half)"),
            "seasons": rows, "summary": pbk["summary"],
            "entries": [{k: v for k, v in e.items() if k not in ("buyer_name", "case_id")} for e in pbk["entries"]],
            "money_in": "paise"}
