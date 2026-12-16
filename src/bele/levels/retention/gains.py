"""GET /api/gains: what each party gains from a sale on Bele, built only from the engine's rules (bele.constants) and
the numbers of record in README "Measured", each read from its evidence file at request time. No new number: a figure
whose evidence file is missing is shown as null with "evidence file not found", never filled in.

Every line says its basis: `rule` (code that runs in every sale, with the constant's name), `measured` (an evidence
file and the field read), or `assumed` (a planned figure, from constants.py or docs/BUSINESS.md, marked so).
"""

from __future__ import annotations

import glob
import json
from pathlib import Path
from typing import Any

from bele import constants as C

from . import params as P

WHERE_FILE = "R-where-when_maize_20261210-0923.json"
POOL_FILE = "P-pool_20261210-1047.json"
HARNESS_GLOB = "H-agent_seed*_20261216-1116*.json"


def _read(evidence: Path, name: str) -> dict | None:
    f = Path(evidence) / name
    return json.loads(f.read_text()) if f.is_file() else None


def measured(evidence: Path) -> dict[str, Any]:
    out: dict[str, Any] = {}
    w = _read(evidence, WHERE_FILE)
    v = (w or {}).get("where_variants", {}).get("within_60km")
    out["where"] = ({"file": WHERE_FILE, "field": "where_variants.within_60km",
                     "gain_when_better_per_qtl": v["mean_gain_when_better_per_qtl"],
                     "gain_when_better_per_lot": v["mean_gain_when_better_per_lot"],
                     "share_weeks_better": v["share_weeks_better_elsewhere"],
                     "mean_gain_per_qtl": v["mean_gain_per_qtl"], "mean_gain_per_lot": v["mean_gain_per_lot"],
                     "farmer_weeks": v["farmer_weeks"], "share_weeks_worse_than_home": v["share_weeks_worse_than_home"]}
                    if v else {"file": WHERE_FILE, "error": "evidence file not found"})
    p = _read(evidence, POOL_FILE)
    row = next((r for r in (p or {}).get("rows", []) if r.get("buyer_at") == "Davangere"), None)
    out["village_load"] = ({"file": POOL_FILE, "field": "rows[buyer_at=Davangere].saving_3_lots_rs_per_qtl",
                            "saving_3_lots_per_qtl": row["saving_3_lots_rs_per_qtl"],
                            "saving_3_lots_per_lot": row["saving_3_lots_rs_per_lot"], "lot_qtl": p["lot_qtl"],
                            "kind": "arithmetic on the product's truck cost model, not a field measurement"}
                           if row else {"file": POOL_FILE, "error": "evidence file not found"})
    files = sorted(glob.glob(str(Path(evidence) / HARNESS_GLOB)))
    runs = [json.loads(Path(f).read_text()) for f in files]
    runs = [(Path(f).name, h) for f, h in zip(files, runs) if h.get("failure_probability_each", 0) > 0]
    out["harness"] = ({"files": [n for n, _ in runs], "lots": sum(h["cases"] for _, h in runs),
                       "invariant_violations": sum(len(h["invariant_violations"]) for _, h in runs),
                       "approval_attacks": sum(h["approval_attacks"] for _, h in runs),
                       "approval_attacks_refused": sum(h["approval_attacks_refused"] for _, h in runs),
                       "field": "sum over the seeded runs with failures injected (the control run without failures "
                                "is left out, as in README)"}
                      if runs else {"file": HARNESS_GLOB, "error": "evidence file not found"})
    return out


def gains(evidence: Path) -> dict[str, Any]:
    m = measured(evidence)
    where, load, hz = m["where"], m["village_load"], m["harness"]
    fee = C.BUYER_FEE_PER_QTL
    cafe = round(fee * P.CAFE_SHARE_OF_BUYER_FEE, 2)
    maize = C.CROPS["maize"]

    def line(what: str, basis: str, source: str, figure: Any = None, unit: str | None = None) -> dict[str, Any]:
        return {"what": what, "basis": basis, "source": source, "figure": figure, "unit": unit}

    parties = {
        "farmer": [
            line("more for his crop when a better buyer than his home mandi is within 60 km", "measured",
                 f"{where.get('file')} {where.get('field', '')}".strip(), where.get("gain_when_better_per_qtl"), "Rs per qtl"),
            line("share of weeks a better buyer was within 60 km", "measured", where.get("file", ""),
                 where.get("share_weeks_better"), "share of weeks"),
            line("averaged over every week of the year", "measured", where.get("file", ""),
                 where.get("mean_gain_per_qtl"), "Rs per qtl"),
            line("less on the truck when three neighbours' lots ride together", "measured",
                 f"{load.get('file')} ({load.get('kind', '')})", load.get("saving_3_lots_per_qtl"), "Rs per qtl"),
            line("pays nothing to Bele: commission on the farmer", "rule", "constants.COMMISSION_PCT_FARMER",
                 C.COMMISSION_PCT_FARMER, "share of sale"),
            line("his lender can keep the crop only by beating the best open bid", "rule",
                 "constants.LAST_LOOK_BEAT_PER_QTL", C.LAST_LOOK_BEAT_PER_QTL, "Rs per qtl more than the best bid"),
            line("no truck moves before the buyer's money is in settlement; reminders, then the bid is dropped",
                 "rule", "constants.PAYMENT_CHASE_HOURS", list(C.PAYMENT_CHASE_HOURS), "hours"),
            line("money and consent rules held in the agent harness (violations, refused bad approvals)", "measured",
                 ", ".join(hz.get("files", [])) or hz.get("file", ""),
                 {"lots": hz.get("lots"), "violations": hz.get("invariant_violations"),
                  "refused": hz.get("approval_attacks_refused"), "attempted": hz.get("approval_attacks")}, None),
            line("a passbook and a season-by-season sales statement a bank can read with his key", "rule",
                 "GET /api/passbook, GET /api/passbook/statement"),
            line("a floor guarantee quote for storable crops after a closed sale on Bele (a plan, no money moves)",
                 "assumed", "GET /api/guarantee/quote; params.GUARANTEE_*"),
            line("a crop advisor that answers only from official guides, for farmers selling on Bele", "rule",
                 "POST /api/advisor/ask; data/advisor/"),
        ],
        "trader_or_buyer": [
            line("weighed, consented lots from villages beyond his own, with each seller's record", "rule",
                 "records.seller_record; GET /api/buyer/nearby"),
            line("a moisture table fixed before he bids", "rule", "constants.MOISTURE_CUT_PER_POINT",
                 C.MOISTURE_CUT_PER_POINT, "share of price per point above the base"),
            line("a lender who advanced inputs is paid first, in full, the same day, from the sale", "rule",
                 "domain/settlement.py (lender paid first)"),
            line("planned buyer fee per quintal won (not charged in the prototype)", "assumed",
                 "constants.BUYER_FEE_PER_QTL", fee, "Rs per qtl"),
        ],
        "transporter": [
            line("no trip before the buyer has paid in", "rule", "orchestrator: no truck before funds"),
            line("a fuller truck when a village load rides together", "measured", load.get("file", ""),
                 load.get("saving_3_lots_per_qtl"), "Rs per qtl saved for the farmers on one truck"),
            line("hire from Bele's truck cost model, stated on the job", "assumed", "constants.TRUCK_COST_PER_KM",
                 C.TRUCK_COST_PER_KM, "Rs per km"),
        ],
        "warehouse": [
            line("rent on lots the farmer chooses to store", "assumed", "constants.CROPS['maize'].storage_cost_per_qtl_month",
                 maize.storage_cost_per_qtl_month, "Rs per qtl per month"),
            line("on the 2015-2017 maize replay the rule advised selling now every time, so stored lots are few "
                 "until the price outlook says wait", "measured", f"{WHERE_FILE} (when)"),
        ],
        "bank": [
            line("a pledge loan against a warehouse receipt, at a stated loan to value", "rule",
                 "constants.WAREHOUSE_LOAN_TO_VALUE", C.WAREHOUSE_LOAN_TO_VALUE, "share of value"),
            line("the loan rate", "assumed", "constants.WAREHOUSE_LOAN_RATE_PA", C.WAREHOUSE_LOAN_RATE_PA, "per year"),
            line("a borrower with a dated record of sales and repayments, shown with his yes", "rule",
                 "GET /api/passbook/shared, GET /api/passbook/statement"),
        ],
        "cafe": [
            line("share of the buyer fee (planned)", "assumed", "docs/BUSINESS.md; params.CAFE_SHARE_OF_BUYER_FEE",
                 cafe, "Rs per qtl"),
        ],
        "bele": [
            line("buyer fee less the Cafe's share (planned)", "assumed",
                 "constants.BUYER_FEE_PER_QTL, params.CAFE_SHARE_OF_BUYER_FEE", round(fee - cafe, 2), "Rs per qtl"),
            line("loan sourcing fee on stored lots (planned)", "assumed", "docs/BUSINESS.md; params.LOAN_SOURCING_FEE",
                 P.LOAN_SOURCING_FEE, "share of the loan"),
            line("nothing from the farmer", "rule", "constants.COMMISSION_PCT_FARMER", C.COMMISSION_PCT_FARMER,
                 "share of sale"),
        ],
    }
    return {"parties": parties, "measured": m,
            "note": ("Measured results are on maize only, on 2015 to 2017 Agmarknet prices with simulated buyers. "
                     "Assumed figures are planned and not charged in the prototype. Nobody is removed: the lender is "
                     "paid first, traders bid in the same round, and the farmer keeps the difference."),
            "bases": {"rule": "code that runs in every sale", "measured": "read from the evidence file named",
                      "assumed": "a planned figure, to be tested in a pilot"}}
