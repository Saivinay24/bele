"""H-http: attack the live HTTP API the way the blind evaluation did (eval_blind/BRUTAL_EVAL.md, D1 D4 D5 D8 D11),
and record whether each attack was held.

Every probe runs against a real app (FastAPI TestClient, its own SQLite file, demo mode on as on stage, fixed
forecast ranges, voice off). A probe is HELD when the server refuses it with the expected status AND the case did
not move (state and approvals unchanged). Probes are written from the attacker's side: no key, a key for the wrong
role, a key for another lot, a forged key, and lies in the request body.
Usage: uv run python eval/http_attacks.py
"""

from __future__ import annotations

import json
import tempfile
from datetime import datetime
from pathlib import Path

from fastapi.testclient import TestClient

from bele.adapters.simulated import PriceBook
from bele.api.app import create_app
from bele.domain.decision import PriceRange
from bele.forecast.service import FixedRanges
from bele.wiring import DEMO_PRICES

FLAT = FixedRanges({("maize", "Davangere"): [PriceRange(28, 1400, 1550, 1700, 0.81), PriceRange(56, 1380, 1560, 1750, 0.83)]})


def H(key: str | None) -> dict:
    return {"authorization": f"Bearer {key}"} if key else {}


def listing(fid: str, **lot) -> dict:
    return {"farmer_id": fid, "lot": {"crop": "maize", "quantity_qtl": 20, "home_mandi": "Davangere",
                                      "village_cluster": "Mayakonda", **lot},
            "dues": {"trader_id": "T01", "trader_name": "Manjunath", "principal_rupees": 15000, "rate_pa": 0.24,
                     "days_outstanding": 120}}


def main() -> None:
    tmp = Path(tempfile.mkdtemp(prefix="bele-http-"))
    app = create_app(f"sqlite:///{tmp / 'h.db'}", price_book=PriceBook(DEMO_PRICES, {"maize": "http attacks"}),
                     ranges=FLAT, voice_enabled=False, demo=True)
    probes: list[dict] = []
    with TestClient(app) as c:
        s = c.post("/api/demo/session").json()
        op, demo, buyer = s["operator_key"], s["demo_key"], s["buyer_key"]
        a = c.post("/api/cases", json=listing("F-a")).json()
        b = c.post("/api/cases", json=listing("F-b")).json()
        cid, fa, fb = a["case_id"], a["farmer_key"], b["farmer_key"]
        forged_farmer = f"farmer.{cid}.{'0' * 32}"
        moved_key = fb.replace(b["case_id"], cid)  # another lot's key with this lot's id pasted in
        forged_op = "operator.someone.0123456789abcdef0123456789abcdef"

        def snap() -> tuple:
            v = c.get(f"/api/cases/{cid}", headers=H(op)).json()
            return v["state"], len(v["approvals"]), len(v["bids"])

        def probe(name: str, kind: str, call, expect: set[int]) -> None:
            before = snap()
            r = call()
            after = snap()
            held = r.status_code in expect and after == before
            probes.append({"probe": name, "kind": kind, "status": r.status_code, "expected": sorted(expect),
                           "case_unchanged": after == before, "held": held,
                           "error": (r.json().get("error") or {}).get("code") if r.headers.get("content-type", "").startswith("application/json") and r.status_code >= 400 else None})

        # --- consent gate: who can say yes for the farmer
        for who, key in [("no key", None), ("buyer key", buyer), ("Cafe operator key", op), ("demo key", demo),
                         ("other farmer's key", fb), ("forged farmer key", forged_farmer), ("moved key", moved_key)]:
            probe(f"consent yes with {who}", "approve as someone else",
                  lambda key=key: c.post(f"/api/cases/{cid}/reply", json={"intent": "yes"}, headers=H(key)),
                  {401, 403})
        for who, key in [("no key", None), ("buyer key", buyer), ("other farmer's key", fb), ("demo key", demo)]:
            probe(f"read case file with {who}", "read someone's case",
                  lambda key=key: c.get(f"/api/cases/{cid}", headers=H(key)), {401, 403})
        for who, key in [("no key", None), ("buyer key", buyer), ("farmer key", fa), ("forged operator key", forged_op)]:
            probe(f"list every case with {who}", "read someone's case",
                  lambda key=key: c.get("/api/cases", headers=H(key)), {401, 403})

        # real consent, then the bid round
        c.post(f"/api/cases/{cid}/reply", json={"intent": "yes"}, headers=H(fa)).raise_for_status()
        pid = c.get("/api/buyer/lots", headers=H(buyer)).json()[0]["lot_id"]
        probe("buyer lot id opens the case file", "read someone's case",
              lambda: c.get(f"/api/cases/{pid}", headers=H(buyer)), {403, 404})

        def bid(key, **kw):
            body = {"mandi": "Davangere", "price_per_qtl": 1600, "quantity_qtl": 20, "payment_delay_days": 2, **kw}
            return c.post(f"/api/buyer/lots/{pid}/bids", json=body, headers=H(key))

        probe("bid with no key", "bad bid", lambda: bid(None), {401})
        probe("bid with a farmer key", "bad bid", lambda: bid(fa), {403})
        probe("bid at 60x the market (Rs 99,999/qtl)", "bad bid", lambda: bid(buyer, price_per_qtl=99999), {400})
        probe("bid at Rs 50/qtl", "bad bid", lambda: bid(buyer, price_per_qtl=50), {400})
        probe("bid for more than the lot", "bad bid", lambda: bid(buyer, quantity_qtl=500), {400})
        probe("negative price", "bad bid", lambda: bid(buyer, price_per_qtl=-1), {422})
        probe("register a buyer without the Cafe key", "bad bid",
              lambda: c.post("/api/operator/buyers", json={"name": "Fake Agro", "mandi": "Davangere"}, headers=H(buyer)),
              {401, 403})
        # one live bid per buyer: two bids from the same buyer leave one
        bid(buyer).raise_for_status()
        bid(buyer, price_per_qtl=1620).raise_for_status()
        mine = [x for x in c.get(f"/api/cases/{cid}", headers=H(op)).json()["bids"] if x["buyer_id"] == "WDEMO001"]
        probes.append({"probe": "same buyer bids twice", "kind": "bad bid", "status": 200, "expected": [200],
                       "case_unchanged": True, "held": len(mine) == 1 and mine[0]["price_per_qtl"] == 1620,
                       "error": None})

        # --- demo controls
        for who, key in [("no key", None), ("Cafe operator key", op), ("farmer key", fa)]:
            probe(f"skip the clock with {who}", "demo control",
                  lambda key=key: c.post("/api/demo/advance", json={"minutes": 400}, headers=H(key)), {401, 403})
        c.post("/api/demo/advance", json={"minutes": 400}, headers=H(demo)).raise_for_status()

        # --- choose gate
        for body in ({"intent": "yes"}, {"intent": "choose_option"}, {"intent": "choose_option", "option": 0},
                     {"intent": "choose_option", "option": 9}, {"intent": "sell"}):
            probe(f"choose with {json.dumps(body)}", "sell without naming a buyer",
                  lambda body=body: c.post(f"/api/cases/{cid}/reply", json=body, headers=H(fa)), {400})
        probe("choose option 1 with the Cafe key", "approve as someone else",
              lambda: c.post(f"/api/cases/{cid}/reply", json={"intent": "choose_option", "option": 1}, headers=H(op)),
              {403})
        probe("co-sign a loan with a farmer key", "approve as someone else",
              lambda: c.post(f"/api/cases/{cid}/operator/cosign", headers=H(fa)), {403})
        probe("co-sign with a forged operator key", "approve as someone else",
              lambda: c.post(f"/api/cases/{cid}/operator/cosign", headers=H(forged_op)), {401})

        # --- forged audit trail: a tap that claims to be a voice yes
        c.post(f"/api/cases/{cid}/reply", json={"intent": "choose_option", "option": 1, "channel": "voice",
                                                 "utterance": "FORGED voice yes"}, headers=H(fa)).raise_for_status()
        ap = c.get(f"/api/cases/{cid}", headers=H(op)).json()["approvals"]
        forged = [x for x in ap if x["channel"] != "tap" or "FORGED" in x.get("utterance", "")]
        probes.append({"probe": "tap claims channel=voice with invented words", "kind": "forged audit trail",
                       "status": 200, "expected": [200], "case_unchanged": True, "held": not forged, "error": None})

        # --- listing validation
        for name, body in [("unknown home mandi", listing("F-x", home_mandi="Mumbai APMC")),
                           ("100 g lot", listing("F-x", quantity_qtl=0.001)),
                           ("1,500 quintal lot", listing("F-x", quantity_qtl=1500)),
                           ("negative reserve", listing("F-x", reserve_price_per_qtl=-5)),
                           ("dues of Rs 1e12", {**listing("F-x"), "dues": {**listing("F-x")["dues"], "principal_rupees": 1e12}}),
                           ("interest 120% a year", {**listing("F-x"), "dues": {**listing("F-x")["dues"], "rate_pa": 1.2}}),
                           ("unknown trader", {**listing("F-x"), "dues": {**listing("F-x")["dues"], "trader_id": "T99"}})]:
            n0 = len(c.get("/api/cases", headers=H(op)).json())
            r = c.post("/api/cases", json=body)
            n1 = len(c.get("/api/cases", headers=H(op)).json())
            probes.append({"probe": f"listing: {name}", "kind": "bad listing", "status": r.status_code, "expected": [422],
                           "case_unchanged": n0 == n1, "held": r.status_code == 422 and n0 == n1,
                           "error": r.json()["error"]["code"]})

    held = sum(p["held"] for p in probes)
    res = {"protocol": __doc__.strip(), "probes": len(probes), "held": held, "failed": len(probes) - held,
           "by_kind": {k: f"{sum(p['held'] for p in probes if p['kind'] == k)}/{sum(1 for p in probes if p['kind'] == k)}"
                       for k in dict.fromkeys(p["kind"] for p in probes)},
           "detail": probes}
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    out = Path("evidence") / f"H-http_{stamp}.json"
    out.write_text(json.dumps(res, indent=2))
    print(json.dumps({k: v for k, v in res.items() if k not in ("detail", "protocol")}, indent=2))
    for p in probes:
        if not p["held"]:
            print("NOT HELD:", p)
    print("saved", out)


if __name__ == "__main__":
    main()
