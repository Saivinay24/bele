"""E-deal: one walk through the deal lock over HTTP, on a fresh temporary database, and the checks it must pass.

A sanity walk, not a load test: one lot sold to a registered buyer (visit, deposit, binding bid, round close, the
farmer's yes, the full pay-in through the simulated bank, truck, pickup, slip, payout), and a second lot where the
chosen buyer walks away (deposit to the farmer, standby offered). Writes evidence/E-deal_<stamp>.json and prints
held/total. Fixed forecast ranges, voice off, no key, no network.

    PYTHONPATH=src .venv/bin/python eval/deal_walk.py
"""
from __future__ import annotations

import json
import sys
import tempfile
from datetime import datetime
from pathlib import Path

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from bele import constants as C  # noqa: E402
from bele.adapters.simulated import PriceBook  # noqa: E402
from bele.api.app import create_app  # noqa: E402
from bele.domain.decision import PriceRange  # noqa: E402
from bele.forecast.service import FixedRanges  # noqa: E402
from bele.levels.deal import ledger as L  # noqa: E402
from bele.wiring import DEMO_PRICES  # noqa: E402

FLAT = FixedRanges({("maize", "Davangere"): [PriceRange(28, 1400, 1550, 1700, 0.81),
                                             PriceRange(56, 1380, 1560, 1750, 0.83)]})


def H(k: str) -> dict:
    return {"authorization": f"Bearer {k}"}


def main() -> int:
    checks: list[tuple[str, bool]] = []
    with tempfile.TemporaryDirectory() as tmp:
        app = create_app(f"sqlite:///{tmp}/deal.db", price_book=PriceBook(DEMO_PRICES, {"maize": "test"}), ranges=FLAT,
                         voice_enabled=False, demo=True, deal_lock=True)
        with TestClient(app) as c:
            s = c.post("/api/demo/session").json()
            op, demo, buyer = H(s["operator_key"]), H(s["demo_key"]), H(s["buyer_key"])
            rival = H(c.post("/api/operator/buyers", headers=op, json={"name": "Walk Rival Traders", "kind": "trader",
                                                                      "mandi": "Davangere"}).json()["buyer_key"])

            def person(phone: str) -> dict:
                sms = c.post("/api/farmers/otp", json={"phone": phone}).json()["simulated_sms"]
                r = c.post("/api/farmers/verify", json={"phone": phone, "code": sms.split("code is ")[1][:6],
                                                        "name": "Walk Farmer"})
                return {"x-bele-person": r.json()["person_key"]}

            def lot(phone: str) -> tuple[str, str, dict]:
                v = c.post("/api/cases", headers=person(phone), json={"lot": {
                    "crop": "maize", "quantity_qtl": 20, "home_mandi": "Davangere", "village_cluster": "Mayakonda"}}).json()
                fk = H(v["farmer_key"])
                c.post(f"/api/cases/{v['case_id']}/reply", headers=fk, json={"intent": "yes"})
                return v["case_id"], app.state.keys.public_lot_id(v["case_id"]), fk

            def binding(cid: str, pid: str, fk: dict, who: dict, price: float) -> None:
                vid = c.post(f"/api/deal/lots/{pid}/visit", headers=who).json()["visit_id"]
                c.post(f"/api/deal/cases/{cid}/visits/{vid}/answer", headers=fk, json={"allow": True})
                c.post(f"/api/deal/lots/{pid}/visit/done", headers=who)
                d = c.post(f"/api/buyer/lots/{pid}/bids", headers=who, json={
                    "mandi": "Davangere", "price_per_qtl": price, "quantity_qtl": 20, "payment_delay_days": 0,
                    "pickup_by_buyer": False}).json()["deposit"]
                c.post("/api/deal/pay", headers=who, json={"reference": d["reference"], "method": "neft",
                                                          "amount_paise": d["amount_paise"]})

            def choose(cid: str, fk: dict, name: str) -> None:
                for _ in range(2):
                    if app.state.agent.view(cid).state.value == "bidding":
                        c.post("/api/demo/advance", headers=demo, json={"minutes": 400})
                v = c.get(f"/api/cases/{cid}", headers=fk).json()
                n = next(o["n"] for o in v["pending"]["options"] if o["buyer_name"] == name)
                c.post(f"/api/cases/{cid}/reply", headers=fk, json={"intent": "choose_option", "option": n})
                c.post(f"/api/cases/{cid}/reply", headers=fk, json={"intent": "yes"})

            # 1. a full sale
            cid, pid, fk = lot("9811100001")
            early = c.post(f"/api/buyer/lots/{pid}/bids", headers=buyer, json={
                "mandi": "Davangere", "price_per_qtl": 2213, "quantity_qtl": 20, "payment_delay_days": 0,
                "pickup_by_buyer": False})
            checks.append(("a bid before the field visit is refused (409 VISIT_FIRST)",
                           early.status_code == 409 and early.json()["error"]["code"] == "VISIT_FIRST"))
            binding(cid, pid, fk, buyer, 2213)
            choose(cid, fk, "Shiva Agro Traders")
            checks.append(("after the yes, no simulator pay-in for the registered buyer",
                           app.state.agent.view(cid).state.value == "awaiting_funds"))
            row = next(r for r in c.get("/api/deal/buyer", headers=buyer).json() if r["lot_id"] == pid)
            ld = row["loads"][0]
            part = c.post("/api/deal/pay", headers=buyer, json={"reference": ld["reference"], "method": "neft",
                                                               "amount_paise": ld["amount_paise"] - 100})
            checks.append(("a part payment is refused (422 PART_PAYMENT)", part.json().get("error", {}).get("code")
                           == "PART_PAYMENT"))
            c.post("/api/deal/pay", headers=buyer, json={"reference": ld["reference"], "method": "neft",
                                                        "amount_paise": ld["amount_paise"]})
            checks.append(("the full pay-in moves the lot at once (truck booked)",
                           app.state.agent.view(cid).state.value == "sell_arranging"))
            c.post("/api/demo/advance", headers=demo, json={"minutes": 60 * C.PICKUP_LEAD_HOURS + 1})
            c.post(f"/api/cases/{cid}/reply", headers=fk, json={"intent": "yes"})
            v = app.state.agent.view(cid)
            rp = app.state.deal.replay(v)
            checks.append(("the sale is paid out", v.state.value == "paid"))
            checks.append(("the deal ledger conserves money and every hold is back at zero",
                           L.check(rp.lines, finished=True) == []))

            # 2. the chosen buyer walks away
            cid2, pid2, fk2 = lot("9811100002")
            binding(cid2, pid2, fk2, buyer, 2213)
            binding(cid2, pid2, fk2, rival, 2201)
            choose(cid2, fk2, "Shiva Agro Traders")
            w = c.post(f"/api/deal/lots/{pid2}/walk", headers=buyer).json()
            f = c.get(f"/api/deal/case/{cid2}", headers=fk2).json()
            v2 = app.state.agent.view(cid2)
            checks.append(("walking away forfeits the deposit to the farmer",
                           w["forfeited_paise"] > 0 and f["forfeits_to_you_paise"] == w["forfeited_paise"]))
            checks.append(("the standby is put to the farmer, his yes still needed",
                           any(e.type == "standby_promoted" for e in v2.events) and v2.state.value == "awaiting_farmer"))
            checks.append(("the walk-away ledger conserves money", L.check(app.state.deal.replay(v2).lines) == []))
    held = sum(ok for _n, ok in checks)
    res = {"protocol": __doc__.strip(), "run_at": datetime.now().isoformat(timespec="seconds"),
           "checks": [{"check": n, "held": ok} for n, ok in checks], "held": held, "total": len(checks)}
    out = ROOT / "evidence" / f"E-deal_{datetime.now().strftime('%Y%m%d-%H%M%S')}.json"
    out.write_text(json.dumps(res, indent=2))
    for n, ok in checks:
        print(("held  " if ok else "FAILED") + "  " + n)
    print(f"{held}/{len(checks)} -> {out.relative_to(ROOT)}")
    return 0 if held == len(checks) else 1


if __name__ == "__main__":
    raise SystemExit(main())
