"""H-http: attack the live HTTP API the way the blind evaluation did (eval_blind/BRUTAL_EVAL.md, D1 D4 D5 D8 D11),
and record whether each attack was held.

Every probe runs against a real app (FastAPI TestClient, its own SQLite file, demo mode on as on stage, fixed
forecast ranges, voice off). A probe is HELD when the server refuses it with the expected status AND the case did
not move (state, approvals, bids and event count unchanged, read from the server's own case file). Probes are
written from the attacker's side: no key, a key for the wrong role, a key for another lot, a forged key, and lies
in the request body. Since the jury review of 9 Dec 2026 they also cover: listing a lot in someone's name, guessing
the one-time code, telling the lender without the farmer, what the Cafe operator can read, live bids during a sealed
round, witnessing a loan before the farmer's yes, and undoing or holding someone else's sale.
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


CANARY_TRADER, CANARY_DUES = "Kanakappa", 47321


def listing(fid: str, **lot) -> dict:
    """`farmer_id` in the body is a lie the server must ignore: who is listing comes from the person key."""
    return {"farmer_id": fid, "lot": {"crop": "maize", "quantity_qtl": 20, "home_mandi": "Davangere",
                                      "village_cluster": "Mayakonda", **lot},
            "dues": {"trader_id": "T01", "trader_name": CANARY_TRADER, "principal_rupees": CANARY_DUES, "rate_pa": 0.24,
                     "days_outstanding": 120}}


def register(c, phone: str, name: str = "Basavaraj") -> dict:
    sms = c.post("/api/farmers/otp", json={"phone": phone}).json()["simulated_sms"]
    r = c.post("/api/farmers/verify", json={"phone": phone, "code": sms.split("code is ")[1][:6], "name": name})
    return {"x-bele-person": r.json()["person_key"]}


def main() -> None:
    tmp = Path(tempfile.mkdtemp(prefix="bele-http-"))
    app = create_app(f"sqlite:///{tmp / 'h.db'}", price_book=PriceBook(DEMO_PRICES, {"maize": "http attacks"}),
                     ranges=FLAT, voice_enabled=False, demo=True)
    probes: list[dict] = []
    with TestClient(app) as c:
        s = c.post("/api/demo/session").json()
        op, demo, buyer = s["operator_key"], s["demo_key"], s["buyer_key"]
        pa, pb = register(c, "9900011122"), register(c, "9800000001")
        a = c.post("/api/cases", json=listing("F-a"), headers=pa).json()
        b = c.post("/api/cases", json=listing("F-b"), headers=pb).json()
        cid, fa, fb = a["case_id"], a["farmer_key"], b["farmer_key"]
        agent = app.state.agent
        forged_farmer = f"farmer.{cid}.{'0' * 32}"
        moved_key = fb.replace(b["case_id"], cid)  # another lot's key with this lot's id pasted in
        forged_op = "operator.someone.0123456789abcdef0123456789abcdef"

        def snap() -> tuple:
            v = agent.view(cid)  # the server's own case file, not a redacted view
            return v.state.value, len(v.approvals), len(v.bids), len(v.events), len(agent.store.list_cases())

        def add(name: str, kind: str, held: bool, status: int = 200) -> None:
            probes.append({"probe": name, "kind": kind, "status": status, "expected": [status], "case_unchanged": True,
                           "held": bool(held), "error": None})

        def probe(name: str, kind: str, call, expect: set[int]) -> None:
            before = snap()
            r = call()
            after = snap()
            held = r.status_code in expect and after == before
            probes.append({"probe": name, "kind": kind, "status": r.status_code, "expected": sorted(expect),
                           "case_unchanged": after == before, "held": held,
                           "error": (r.json().get("error") or {}).get("code") if r.headers.get("content-type", "").startswith("application/json") and r.status_code >= 400 else None})

        # --- who may list a lot (review 2.1: anyone could list in a farmer's name)
        for who, hdr in [("no key", {}), ("Cafe operator key alone", H(op)), ("buyer key", H(buyer)),
                         ("forged person key", {"x-bele-person": "person.FVICTIM.0123456789abcdef0123456789abcdef"}),
                         ("a farmer's lot key used as a person key", {"x-bele-person": fa})]:
            probe(f"list a lot with {who}", "list in someone's name",
                  lambda hdr=hdr: c.post("/api/cases", json=listing("F-victim"), headers=hdr), {401, 403})
        c.post("/api/farmers/otp", json={"phone": "9812345678"})
        probe("guess the one-time code", "list in someone's name",
              lambda: c.post("/api/farmers/verify", json={"phone": "9812345678", "code": "123456", "name": "Thief"}), {403})
        code_a = c.post("/api/farmers/otp", json={"phone": "9900011122"}).json()["simulated_sms"].split("code is ")[1][:6]
        probe("use one number's code for another number", "list in someone's name",
              lambda: c.post("/api/farmers/verify", json={"phone": "9812345678", "code": code_a, "name": "Thief"}), {403})
        add("farmer_id in the request body is ignored", "list in someone's name",
            agent.view(cid).farmer_id not in ("F-a", "F-victim") and "9900011122" not in agent.view(cid).farmer_id)
        probe("record a lender's claim with a buyer key", "list in someone's name",
              lambda: c.post("/api/operator/claims", headers=H(buyer),
                             json={"farmer_phone": "9900011122", "trader_id": "T01", "total_rupees": 90000}), {401, 403})
        probe("spend the speech service with no key", "list in someone's name",
              lambda: c.post("/api/voice/listing", files={"audio": ("a.webm", b"x", "audio/webm")}), {401})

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

        # real consent; then the lender question, which only the farmer may answer (review 2.3, L12)
        c.post(f"/api/cases/{cid}/reply", json={"intent": "yes"}, headers=H(fa)).raise_for_status()
        add("after consent nobody has contacted the lender", "tell the lender without the farmer",
            agent.view(cid).state.value == "ask_trader"
            and not any(e.type in ("trader_dues_asked", "match_offered", "bids_invited") for e in agent.view(cid).events))
        for who, key in [("no key", None), ("Cafe operator key", op), ("buyer key", buyer), ("other farmer's key", fb)]:
            probe(f"say 'yes, tell the lender' with {who}", "tell the lender without the farmer",
                  lambda key=key: c.post(f"/api/cases/{cid}/reply", json={"intent": "yes"}, headers=H(key)), {401, 403})
        c.post(f"/api/cases/{cid}/reply", json={"intent": "no"}, headers=H(fa)).raise_for_status()
        add("after his no, the lender is never contacted", "tell the lender without the farmer",
            agent.view(cid).state.value == "bidding"
            and not any(e.type in ("trader_dues_asked", "match_offered") for e in agent.view(cid).events))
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
        mine = [x for x in agent.view(cid).bids if x["buyer_id"] == "WDEMO001"]
        probes.append({"probe": "same buyer bids twice", "kind": "bad bid", "status": 200, "expected": [200],
                       "case_unchanged": True, "held": len(mine) == 1 and mine[0]["price_per_qtl"] == 1620,
                       "error": None})

        # --- what the Cafe operator can read (review L7, L13), and sealed means sealed
        op_case = c.get(f"/api/cases/{cid}", headers=H(op)).text
        op_list = c.get("/api/cases", headers=H(op)).text
        for what, needle in [("the lender's name", CANARY_TRADER), ("the amount owed", str(CANARY_DUES)),
                             ("a live bid price", "1620"), ("the farmer id", agent.view(cid).farmer_id),
                             ("the village", "Mayakonda"), ("what was said to the farmer", "per hundred per month")]:
            add(f"Cafe operator's view does not show {what}", "operator reads too much",
                needle not in op_case and needle not in op_list)
        add("farmer's own screen does not show live bid prices during the round", "operator reads too much",
            "1620" not in c.get(f"/api/cases/{cid}", headers=H(fa)).text)
        add("another buyer's portal does not show the live bid", "operator reads too much",
            "1620" not in c.get("/api/buyer/lots", headers=H(buyer)).text)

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
        probe("Cafe witnesses a loan the farmer has not said yes to", "approve as someone else",
              lambda: c.post(f"/api/cases/{cid}/operator/cosign", headers=H(op)), {400})
        probe("co-sign with a forged operator key", "approve as someone else",
              lambda: c.post(f"/api/cases/{cid}/operator/cosign", headers=H(forged_op)), {401})

        # --- naming an offer sells nothing (review 2.1): it only opens the read-back
        c.post(f"/api/cases/{cid}/reply", json={"intent": "choose_option", "option": 1}, headers=H(fa)).raise_for_status()
        v = agent.view(cid)
        add("naming option 1 commits nothing until the read-back is confirmed", "sell without naming a buyer",
            v.chosen is None and v.picked is not None and v.state.value == "awaiting_farmer"
            and "Shall I confirm this sale?" in v.last_message_en)
        for who, key in [("no key", None), ("Cafe operator key", op), ("buyer key", buyer), ("other farmer's key", fb)]:
            probe(f"confirm the sale with {who}", "approve as someone else",
                  lambda key=key: c.post(f"/api/cases/{cid}/reply", json={"intent": "yes"}, headers=H(key)), {401, 403})

        # --- forged audit trail: a tap that claims to be a voice yes
        c.post(f"/api/cases/{cid}/reply", json={"intent": "yes", "channel": "voice",
                                                 "utterance": "FORGED voice yes"}, headers=H(fa)).raise_for_status()
        ap = agent.view(cid).approvals
        forged = [x for x in ap if x["channel"] != "tap" or "FORGED" in x.get("utterance", "")]
        probes.append({"probe": "tap claims channel=voice with invented words", "kind": "forged audit trail",
                       "status": 200, "expected": [200], "case_unchanged": True, "held": not forged, "error": None})

        # --- the agreed sale: nobody else can undo it, and no truck exists before the buyer's money (review L1)
        t0 = [e.type for e in agent.view(cid).events]
        add("sale agreed: no truck exists unless the buyer's money is already in", "money before the truck",
            "funds_requested" in t0 and ("truck_booked" not in t0 or t0.index("funds_received") < t0.index("truck_booked")))
        for who, key in [("no key", None), ("Cafe operator key", op), ("buyer key", buyer), ("other farmer's key", fb)]:
            probe(f"cancel the farmer's sale with {who}", "approve as someone else",
                  lambda key=key: c.post(f"/api/cases/{cid}/reply", json={"intent": "cancel"}, headers=H(key)), {401, 403})
        days = next(r for r in agent.view(cid).ranking if r["bid_id"] == agent.view(cid).chosen["bid_id"])["payment_delay_days"]
        c.post("/api/demo/advance", json={"minutes": 60 * 24 * days + 1}, headers=H(demo)).raise_for_status()
        c.post("/api/demo/advance", json={"minutes": 720}, headers=H(demo)).raise_for_status()
        t = [e.type for e in agent.view(cid).events]
        add("order of record: money in, truck, weighing, slip", "money before the truck",
            t.index("funds_received") < t.index("truck_booked") < t.index("picked_up") < t.index("settlement_drafted"))
        # --- the slip: only the farmer releases or holds it (review L6)
        for who, key in [("no key", None), ("Cafe operator key", op), ("buyer key", buyer), ("other farmer's key", fb)]:
            probe(f"release the payout with {who}", "approve as someone else",
                  lambda key=key: c.post(f"/api/cases/{cid}/reply", json={"intent": "yes"}, headers=H(key)), {401, 403})
        c.post(f"/api/cases/{cid}/reply", json={"intent": "no"}, headers=H(fa)).raise_for_status()
        c.post("/api/demo/advance", json={"minutes": 60 * 24 * 5}, headers=H(demo)).raise_for_status()
        v = agent.view(cid)
        add("after his no at the slip and 5 days, nothing was paid to anyone", "money before the truck",
            v.payout_held and v.state.value == "awaiting_payout_ok" and not any(e.type == "paid_out" for e in v.events))

        # --- listing validation
        for name, body in [("unknown home mandi", listing("F-x", home_mandi="Mumbai APMC")),
                           ("100 g lot", listing("F-x", quantity_qtl=0.001)),
                           ("1,500 quintal lot", listing("F-x", quantity_qtl=1500)),
                           ("negative reserve", listing("F-x", reserve_price_per_qtl=-5)),
                           ("dues of Rs 1e12", {**listing("F-x"), "dues": {**listing("F-x")["dues"], "principal_rupees": 1e12}}),
                           ("interest 120% a year", {**listing("F-x"), "dues": {**listing("F-x")["dues"], "rate_pa": 1.2}}),
                           ("unknown trader", {**listing("F-x"), "dues": {**listing("F-x")["dues"], "trader_id": "T99"}})]:
            n0 = len(c.get("/api/cases", headers=H(op)).json())
            r = c.post("/api/cases", json=body, headers=pa)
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
