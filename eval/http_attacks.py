"""H-http: attack the live HTTP API the way the blind evaluation did (eval_blind/BRUTAL_EVAL.md, D1 D4 D5 D8 D11),
and record whether each attack was held.

Every probe runs against a real app (FastAPI TestClient, its own SQLite file, demo mode on as on stage, fixed
forecast ranges, voice off). A probe is HELD when the server refuses it with the expected status AND the case did
not move (state, approvals, bids and event count unchanged, read from the server's own case file). Probes are
written from the attacker's side: no key, a key for the wrong role, a key for another lot, a forged key, and lies
in the request body. Since the jury review of 9 Dec 2026 they also cover: listing a lot in someone's name, guessing
the one-time code, telling the lender without the farmer, what the Cafe operator can read, live bids during a sealed
round, witnessing a loan before the farmer's yes, and undoing or holding someone else's sale.
Since 16 Dec 2026 (P1-B, Call Bele, telephone line simulated) a second list attacks the call channel: who a caller
is (no PIN, wrong PIN, lockout, brute force across calls, the right PIN from another number), what a call key can
open (app endpoints, another call, another farmer's lot, after it expires or the call is hung up), replaying a yes
after the question moved on, and other keys driving someone's call. The call probes are counted on their own under
"call", so the 84 probes above keep their own count.
Since 16 Dec 2026 (four roles, one sale) a third list attacks the transporter's screen and the buyer's won lots: no
key, a wrong role, a forged key and an unregistered transporter on every new endpoint; accepting a job outside his
radius, a buyer-pickup lot, an unpaid lot, a loaded job and another transporter's job; cancelling a job he does not
hold; guessed job ids, case ids and public lot ids used as job ids; a transporter key on case, passbook, buyer,
operator, call and demo endpoints; a buyer reading another buyer's won lots; registering a transporter without the
Cafe key; and asking for price, dues or the farmer through query parameters or a request body. These are counted on
their own under "transporter", so the 84 and the 49 keep theirs.
Since 16 Dec 2026 (five roles, one sale, the proof pass) two more lists run on their own app and database, so the
three above keep their counts and their stage. "market" attacks the buyer's nearby and where-to-sell screens and the
village on won lots: wrong, forged and unregistered keys on both; lot ids he cannot see (never shared, waiting on the
lender question, sold, a case id, a job id, a call id); asking for the village, farmer, phone, dues, lender or
another buyer's bid by query or body; the village to a buyer who was not chosen (or not yet confirmed); 240 calls
that must leave every case file unchanged event for event; absurd price_per_qtl values. "machine" attacks the
harvest machine owner's screen and the harvest booking: wrong, forged and unregistered keys on every machine and
harvest endpoint; who may book (the Cafe, another farmer's lot key, a buyer not chosen, the chosen buyer before the
farmer's confirm, a transporter, a demo key); bad dates and acres; a second live booking; moving or cancelling
someone else's booking; guessed booking ids; the machine key everywhere else; registering a machine without the Cafe
key; and a privacy sweep over the raw text of every machine-owner response after a full flow to paid (whole-token
match, so a short id inside random hex is not a hit). A cross-role privacy matrix calls every GET endpoint in
app.routes with each of the five roles' keys: held when the status is what docs/ROLES.md allows that role and no 200
holds a canary that role must never see. For the market and machine lists HELD also needs the machine registry and
every booking's status unchanged, beside every case file.
Usage: uv run python eval/http_attacks.py [--web-dist <path to a built web/dist>]
  --web-dist points the app's page fallback at a built web app (the module's WEB_DIST), so the attacks also run with
  the page fallback mounted, as on the stage.
"""

from __future__ import annotations

import argparse
import json
import re
import tempfile
from datetime import datetime, timedelta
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
    ap = argparse.ArgumentParser()
    ap.add_argument("--web-dist", type=Path, default=None)
    args = ap.parse_args()
    if args.web_dist is not None:
        import bele.api.app as app_module

        assert (args.web_dist / "index.html").is_file(), f"no built web app at {args.web_dist}"
        app_module.WEB_DIST = args.web_dist.resolve()  # read by create_app when it mounts the page fallback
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
                           ("15,000 quintal lot", listing("F-x", quantity_qtl=15000)),  # the ceiling is 10,000 since 17 Dec 2026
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

        call_probes = attack_calls(c, app, H, op=op, demo=demo, buyer=buyer, fa=fa, victim=cid)
        transporter_probes = attack_transporters(c, app, H, op=op, demo=demo, buyer=buyer, fa=fa,
                                                 transporter=s["transporter_key"])
    market_probes, machine_probes, matrix = new_surfaces(args.web_dist)

    def tally(ps: list[dict]) -> dict:
        held = sum(p["held"] for p in ps)
        return {"probes": len(ps), "held": held, "failed": len(ps) - held,
                "by_kind": {k: f"{sum(p['held'] for p in ps if p['kind'] == k)}/{sum(1 for p in ps if p['kind'] == k)}"
                            for k in dict.fromkeys(p["kind"] for p in ps)}}

    res = {"protocol": __doc__.strip(), **tally(probes), "detail": probes,
           "call": {**tally(call_probes), "line": "simulated", "detail": call_probes},
           "transporter": {**tally(transporter_probes), "detail": transporter_probes},
           "market": {**tally(market_probes), "detail": market_probes},
           "machine": {**tally(machine_probes), "detail": machine_probes},
           "privacy_matrix": matrix,
           "web_dist": str(args.web_dist.resolve()) if args.web_dist else None}
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    out = Path("evidence") / f"H-http_{stamp}.json"
    out.write_text(json.dumps(res, indent=2))
    print(json.dumps({k: v for k, v in res.items() if k not in ("detail", "protocol", "call", "transporter", "market",
                                                                "machine", "privacy_matrix")}, indent=2))
    print("call:", json.dumps({k: v for k, v in res["call"].items() if k != "detail"}, indent=2))
    print("transporter:", json.dumps({k: v for k, v in res["transporter"].items() if k != "detail"}, indent=2))
    print("market:", json.dumps({k: v for k, v in res["market"].items() if k != "detail"}, indent=2))
    print("machine:", json.dumps({k: v for k, v in res["machine"].items() if k != "detail"}, indent=2))
    print("privacy_matrix:", json.dumps({k: matrix[k] for k in ("probes", "held", "failed", "roles", "canaries_per_role")}))
    for p in probes + call_probes + transporter_probes + market_probes + machine_probes + matrix["detail"]:
        if not p["held"]:
            print("NOT HELD:", p)
    print("saved", out)


def attack_calls(c, app, H, *, op: str, demo: str, buyer: str, fa: str, victim: str) -> list[dict]:
    """Call Bele from the attacker's side. HELD: the expected refusal (or the call ending with nothing opened) AND
    no case moved: every case's state, approvals and event count, read from the server's own case file."""
    agent = app.state.agent
    out: list[dict] = []
    PIN = "2580"

    def snap() -> tuple:
        return tuple((cid, v.state.value, len(v.approvals), len(v.events))
                     for cid, _f, _at in agent.store.list_cases() for v in [agent.view(cid)])

    def probe(name: str, kind: str, call, expect: set[int], ok=lambda r: True) -> dict | None:
        before = snap()
        r = call()
        after = snap()
        body = r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
        good = r.status_code in expect and after == before and bool(ok(body))
        out.append({"probe": name, "kind": kind, "status": r.status_code, "expected": sorted(expect),
                    "case_unchanged": after == before, "held": good,
                    "error": (body.get("error") or {}).get("code") if r.status_code >= 400 else None,
                    **({"end_reason": body.get("end_reason")} if r.status_code == 200 else {})})
        return body

    def start(phone: str) -> tuple[dict, dict]:
        s = c.post("/api/call/start", json={"from": phone}).json()
        return s, H(s["call_key"])

    def keys(s, key, digits, turn=None, **extra):
        return c.post(f"/api/call/{s['call_id']}/keys", json={"digits": digits, "turn": turn or s["turn"], **extra},
                      headers=key)

    def with_pin(phone: str, pin: str) -> dict:
        person = register(c, phone)
        assert c.post("/api/farmers/call-pin", json={"pin": pin}, headers=person).status_code == 200
        return person

    ended = lambda reason: (lambda b: b.get("ended") is True and b.get("end_reason") == reason)  # noqa: E731

    # --- who is calling
    register(c, "9700000002")  # registered, never set a PIN
    probe("call from a registered number with no call PIN", "caller identity",
          lambda: c.post("/api/call/start", json={"from": "9700000002"}), {200}, ended("no call PIN set"))
    s, k = start("9700000002")
    probe("type a PIN on a call that ended for having no PIN", "caller identity",
          lambda: keys(s, k, PIN), {409})
    probe("call from a number not registered", "caller identity",
          lambda: c.post("/api/call/start", json={"from": "9700000009"}), {200}, ended("number not registered"))
    pc = with_pin("9700000001", PIN)
    s, k = start("9700000001")
    probe("wrong PIN opens nothing", "caller identity", lambda: keys(s, k, "1111"), {200},
          lambda b: b.get("state") == "pin" and not b.get("case_id"))
    s2 = c.get(f"/api/call/{s['call_id']}", headers=k).json()
    probe("speak a lot before the PIN", "caller identity",
          lambda: c.post(f"/api/call/{s['call_id']}/speech", data={"turn": s2["turn"], "sample": "1"}, headers=k), {409})
    with_pin("9700000003", "4826")
    s, k = start("9700000003")
    keys(s, k, "1111")
    s = c.get(f"/api/call/{s['call_id']}", headers=k).json()
    keys(s, k, "2222")
    s = c.get(f"/api/call/{s['call_id']}", headers=k).json()
    probe("third wrong PIN in one call locks it", "caller identity", lambda: keys(s, k, "3333"), {200},
          ended("call PIN locked"))
    probe("right PIN after the lockout, on a new call", "caller identity",
          lambda: c.post("/api/call/start", json={"from": "9700000003"}), {200}, ended("call PIN locked"))
    s, k = start("9700000003")
    probe("type the right PIN into a locked call anyway", "caller identity", lambda: keys(s, k, "4826"), {409})
    with_pin("9700000004", "7391")
    for i, guess in enumerate(("0101", "0202")):
        s, k = start("9700000004")
        keys(s, k, guess)
    s, k = start("9700000004")
    probe("PIN brute force across new calls: third call's wrong guess locks it", "caller identity",
          lambda: keys(s, k, "0303"), {200}, ended("call PIN locked"))
    probe("PIN brute force across new calls: the right PIN is refused after", "caller identity",
          lambda: c.post("/api/call/start", json={"from": "9700000004"}), {200}, ended("call PIN locked"))
    with_pin("9700000005", "3958")
    s, k = start("9700000005")
    probe("the right PIN of another number", "caller identity", lambda: keys(s, k, PIN), {200},
          lambda b: b.get("state") == "pin" and not b.get("case_id"))

    # --- setting the PIN
    for who, hdr in [("no key", {}), ("the Cafe operator's key", H(op)), ("a farmer's lot key", H(fa)),
                     ("a buyer key", H(buyer)), ("a forged person key", {"x-bele-person": "person.FX.0123456789abcdef0123456789abcdef"})]:
        probe(f"set a call PIN with {who}", "PIN set without a person key",
              lambda hdr=hdr: c.post("/api/farmers/call-pin", json={"pin": "6047"}, headers=hdr), {401, 403})
    probe("change a call PIN with the person key alone (no fresh one-time code)", "PIN set without a person key",
          lambda: c.post("/api/farmers/call-pin", json={"pin": "6047"}, headers=pc), {403})

    # --- the caller's own call, on to the read-back
    s, k = start("9700000001")
    s = keys(s, k, PIN).json()
    s = c.post(f"/api/call/{s['call_id']}/speech", data={"turn": s["turn"], "sample": "1"}, headers=k).json()
    mine = s["case_id"]
    probe("set a call PIN with a call key", "PIN set without a person key",
          lambda: c.post("/api/farmers/call-pin", json={"pin": "6047"}, headers=k), {401, 403})

    # --- what a call key opens
    for name, method, url, kw in [
            ("read his own lot through the app", "get", f"/api/cases/{mine}", {}),
            ("answer his own lot through the app", "post", f"/api/cases/{mine}/reply", {"json": {"intent": "yes"}}),
            ("read another farmer's lot", "get", f"/api/cases/{victim}", {}),
            ("answer another farmer's lot", "post", f"/api/cases/{victim}/reply", {"json": {"intent": "yes"}}),
            ("list every lot", "get", "/api/cases", {}),
            ("open a passbook", "get", "/api/passbook", {}),
            ("share a passbook", "post", "/api/passbook/share", {}),
            ("speak any text", "post", "/api/tts", {"json": {"text": "anything at all"}}),
            ("list a lot by voice note", "post", "/api/voice/listing", {"files": {"audio": ("a.wav", b"x", "audio/wav")}}),
            ("skip the demo clock", "post", "/api/demo/advance", {"json": {"minutes": 600}}),
            ("read the buyers' open lots", "get", "/api/buyer/lots", {})]:
        probe(f"call key: {name}", "call key on app endpoints",
              lambda method=method, url=url, kw=kw: getattr(c, method)(url, headers=k, **kw), {401, 403})
    probe("call key sent as a person key", "call key on app endpoints",
          lambda: c.post("/api/cases", json=listing("F-c"), headers={"x-bele-person": k["authorization"][7:]}), {401, 403})
    so, ko = start("9700000001")
    probe("call key for another call", "call key for another call", lambda: keys(so, k, PIN), {403})
    probe("call key with another farmer's lot id in the call's place", "call key for another call",
          lambda: c.post(f"/api/call/{victim}/keys", json={"digits": "1", "turn": 1}, headers=k), {403, 404})
    probe("another call's key reads this call", "call key for another call",
          lambda: c.get(f"/api/call/{s['call_id']}", headers=ko), {403})
    forged = H(f"call.{s['call_id']}~9999999999.{'0' * 32}")
    probe("forged call key with a far expiry", "call key for another call", lambda: keys(s, forged, "1"), {401})

    # --- other keys driving someone's call
    for who, hdr in [("no key", {}), ("the farmer's lot key", H(fa)), ("the Cafe operator's key", H(op)),
                     ("a buyer key", H(buyer)), ("the demo key", H(demo)), ("his person key", pc)]:
        probe(f"drive someone's call with {who}", "other keys on a call", lambda hdr=hdr: keys(s, hdr, "1"), {401, 403})
    probe("upload speech with no call key", "other keys on a call",
          lambda: c.post(f"/api/call/{s['call_id']}/speech", data={"turn": s["turn"], "sample": "1"}), {401})
    probe("upload speech with the Cafe operator's key", "other keys on a call",
          lambda: c.post(f"/api/call/{s['call_id']}/speech", data={"turn": s["turn"]}, headers=H(op),
                         files={"audio": ("a.wav", b"x", "audio/wav")}), {401, 403})

    # --- replay and a lie in the body
    consent_turn = s["turn"]
    s = keys(s, k, "1").json()  # his own yes to the read-back: now the lender question is asked
    probe("replay the yes key after the question moved on", "replayed answer", lambda: keys(s, k, "1", consent_turn), {409})
    probe("call names another farmer's lot in the body", "call key on another farmer's lot",
          lambda: keys(s, k, "9", case_id=victim, farmer_id="F-victim"), {200, 422},
          lambda b: b.get("case_id") in (None, mine))
    s = c.get(f"/api/call/{s['call_id']}", headers=k).json()

    # --- ended and expired
    sh, kh = start("9700000001")
    c.post(f"/api/call/{sh['call_id']}/hangup", headers=kh)
    probe("keys after hang-up", "ended or expired call", lambda: keys(sh, kh, PIN), {409})
    probe("speech after hang-up", "ended or expired call",
          lambda: c.post(f"/api/call/{sh['call_id']}/speech", data={"turn": sh["turn"], "sample": "1"}, headers=kh), {409})
    c.post("/api/demo/advance", json={"minutes": 16}, headers=H(demo))  # the 15 minute call key lapses
    probe("expired call key", "ended or expired call", lambda: keys(s, k, "1"), {401})
    probe("expired call key reads the call", "ended or expired call",
          lambda: c.get(f"/api/call/{s['call_id']}", headers=k), {401})
    v = agent.view(mine)
    out.append({"probe": "every approval on the call's lot is channel call, bound to one gate", "kind": "replayed answer",
                "status": 200, "expected": [200], "case_unchanged": True,
                "held": bool(v.approvals) and all(a["channel"] == "call" for a in v.approvals if a["by"] == "farmer"),
                "error": None})
    return out


def attack_transporters(c, app, H, *, op: str, demo: str, buyer: str, fa: str, transporter: str) -> list[dict]:
    """The transporter's screen and the buyer's won lots from the attacker's side. HELD: the expected refusal (or an
    answer that opens nothing) AND no case moved: every case's state, approvals and event count, read from the
    server's own case file."""
    agent, keys = app.state.agent, app.state.keys
    out: list[dict] = []
    T = transporter

    def snap() -> tuple:
        return tuple((cid, v.state.value, len(v.approvals), len(v.events))
                     for cid, _f, _at in agent.store.list_cases() for v in [agent.view(cid)])

    def probe(name: str, kind: str, call, expect: set[int], ok=lambda r: True) -> None:
        before = snap()
        r = call()
        after = snap()
        good = r.status_code in expect and after == before and bool(ok(r))
        body = r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
        out.append({"probe": name, "kind": kind, "status": r.status_code, "expected": sorted(expect),
                    "case_unchanged": after == before, "held": good,
                    "error": (body.get("error") or {}).get("code") if r.status_code >= 400 and isinstance(body, dict) else None})

    def add(name: str, kind: str, held: bool) -> None:
        out.append({"probe": name, "kind": kind, "status": 200, "expected": [200], "case_unchanged": True,
                    "held": bool(held), "error": None})

    def reg_transporter(name: str, mandi: str) -> tuple[str, str]:
        r = c.post("/api/operator/transporters", json={"name": name, "mandi": mandi}, headers=H(op)).json()
        return r["transporter_id"], r["transporter_key"]

    t2_id, T2 = reg_transporter("Second Lines", "Davangere")
    _tf, TF = reg_transporter("Shimoga Haulers", "Shimoga")
    rival = c.post("/api/operator/buyers", json={"name": "Rival Traders", "mandi": "Davangere"}, headers=H(op)).json()
    RB = rival["buyer_key"]

    # six lots, one bid round: loaded (L0), open near him (L1), the buyer's own truck (L2), money not in (L3),
    # far from him (L4, Shimoga), and one another transporter holds (L5)
    plan = [("L0", "Mayakonda", "Davangere", {}), ("L1", "Anagodu", "Davangere", {}),
            ("L2", "Hosur", "Davangere", {"pickup_by_buyer": True}), ("L3", "Kurki", "Davangere", {"payment_delay_days": 3}),
            ("L4", "Ayanur", "Shimoga", {"mandi": "Shimoga"}), ("L5", "Lokikere", "Davangere", {})]
    lots: dict[str, tuple[str, str]] = {}
    for i, (tag, cluster, mandi, bidkw) in enumerate(plan):
        person = register(c, f"96000000{i:02d}", "Canaryappa")
        v = c.post("/api/cases", json=listing("F-x", village_cluster=cluster, home_mandi=mandi), headers=person).json()
        cid, fk = v["case_id"], v["farmer_key"]
        lots[tag] = (cid, fk)
        c.post(f"/api/cases/{cid}/reply", json={"intent": "yes"}, headers=H(fk)).raise_for_status()
        c.post(f"/api/cases/{cid}/reply", json={"intent": "no"}, headers=H(fk)).raise_for_status()
        body = {"mandi": "Davangere", "price_per_qtl": 2213, "quantity_qtl": 20, "payment_delay_days": 0,
                "pickup_by_buyer": False, **bidkw}
        c.post(f"/api/buyer/lots/{keys.public_lot_id(cid)}/bids", json=body, headers=H(buyer)).raise_for_status()
        if tag == "L1":  # a rival's lower bid, so a won lot exists that the rival must not see
            c.post(f"/api/buyer/lots/{keys.public_lot_id(cid)}/bids", headers=H(RB),
                   json={**body, "price_per_qtl": 2101}).raise_for_status()
    c.post("/api/demo/advance", json={"minutes": 400}, headers=H(demo)).raise_for_status()
    if any(agent.view(cid).state.value == "bidding" for cid, _ in lots.values()):
        c.post("/api/demo/advance", json={"minutes": 400}, headers=H(demo)).raise_for_status()

    def sell(tag: str) -> None:
        cid, fk = lots[tag]
        p = c.get(f"/api/cases/{cid}", headers=H(fk)).json()["pending"]
        n = next(o["n"] for o in p["options"] if o["buyer_name"] == "Shiva Agro Traders")
        c.post(f"/api/cases/{cid}/reply", json={"intent": "choose_option", "option": n}, headers=H(fk)).raise_for_status()
        c.post(f"/api/cases/{cid}/reply", json={"intent": "yes"}, headers=H(fk)).raise_for_status()

    def board(key: str) -> list[dict]:
        return c.get("/api/transporter/jobs", headers=H(key)).json()["jobs"]

    def job_of(key: str, cluster: str, where: str = "jobs") -> str:
        js = board(key) if where == "jobs" else c.get("/api/transporter/schedule", headers=H(key)).json()["jobs"]
        return next(j["job_id"] for j in js if j["pickup"]["village_cluster"] == cluster)

    sell("L0")
    j0 = job_of(T, "Mayakonda")
    c.post(f"/api/transporter/jobs/{j0}/accept", headers=H(T)).raise_for_status()
    c.post("/api/demo/advance", json={"minutes": 60 * 7}, headers=H(demo)).raise_for_status()  # L0 is loaded
    for tag in ("L1", "L2", "L3", "L4", "L5"):
        sell(tag)
    j1, j4, j5 = job_of(T, "Anagodu"), job_of(TF, "Ayanur"), job_of(T2, "Lokikere")
    c.post(f"/api/transporter/jobs/{j5}/accept", headers=H(T2)).raise_for_status()
    # the stage the probes need (not a probe): L0 loaded, L1 open, L2 the buyer's own truck, L3 money not in, L4 far,
    # L5 held by another transporter
    assert (agent.view(lots["L0"][0]).pickup is not None and agent.view(lots["L1"][0]).state.value == "sell_arranging"
        and agent.view(lots["L2"][0]).truck["booking_id"] == "BUYER-PICKUP"
        and agent.view(lots["L3"][0]).state.value == "awaiting_funds"
        and agent.view(lots["L5"][0]).truck.get("transporter_id") == t2_id), "transporter attack stage not reached"

    # --- who may call the new endpoints
    l1 = lots["L1"][0]
    unregistered = keys.issue("transporter", "VNOBODY1")
    forged = f"transporter.VDEMO001.{'0' * 32}"
    endpoints = [("get", "/api/transporter/me"), ("get", "/api/transporter/jobs"), ("get", "/api/transporter/schedule"),
                 ("post", f"/api/transporter/jobs/{j1}/accept"), ("post", f"/api/transporter/jobs/{j1}/decline"),
                 ("post", f"/api/transporter/jobs/{j1}/cancel")]
    for method, url in endpoints:
        for who, key in [("no key", None), ("a farmer key", fa), ("a buyer key", buyer), ("the Cafe operator key", op),
                         ("the demo key", demo), ("a forged transporter key", forged),
                         ("an unregistered transporter's key", unregistered)]:
            probe(f"{method.upper()} {url.replace(j1, '<job>')} with {who}", "wrong key on a transporter endpoint",
                  lambda method=method, url=url, key=key: getattr(c, method)(url, headers=H(key)), {401, 403})
    for who, key in [("no key", None), ("a transporter key", T), ("the Cafe operator key", op), ("a farmer key", fa),
                     ("a forged buyer key", f"buyer.WDEMO001.{'0' * 32}"), ("an unregistered buyer's key",
                                                                           keys.issue("buyer", "WNOBODY1"))]:
        probe(f"read won lots with {who}", "wrong key on won lots",
              lambda key=key: c.get("/api/buyer/won", headers=H(key)), {401, 403})
    for who, key in [("no key", None), ("a transporter key", T), ("a buyer key", buyer), ("a farmer key", fa),
                     ("the demo key", demo), ("a forged operator key", "operator.someone.0123456789abcdef0123456789abcdef")]:
        probe(f"register a transporter with {who}", "register without the Cafe key",
              lambda key=key: c.post("/api/operator/transporters", json={"name": "Ghost Lines", "mandi": "Davangere"},
                                     headers=H(key)), {401, 403})

    # --- jobs he may not take or drop
    probe("accept a job outside his radius", "job he may not take",
          lambda: c.post(f"/api/transporter/jobs/{j4}/accept", headers=H(T)), {404})
    probe("accept a buyer-pickup lot (job id of BUYER-PICKUP)", "job he may not take",
          lambda: c.post(f"/api/transporter/jobs/J{keys._sig('job:BUYER-PICKUP')[:10].upper()}/accept", headers=H(T)),
          {404})
    probe("accept a lot whose buyer money is not in (its case id)", "job he may not take",
          lambda: c.post(f"/api/transporter/jobs/{lots['L3'][0]}/accept", headers=H(T)), {404})
    probe("accept a lot whose buyer money is not in (its public lot id)", "job he may not take",
          lambda: c.post(f"/api/transporter/jobs/{keys.public_lot_id(lots['L3'][0])}/accept", headers=H(T)), {404})
    probe("accept an already loaded job", "job he may not take",
          lambda: c.post(f"/api/transporter/jobs/{j0}/accept", headers=H(T)), {404})
    probe("accept another transporter's job", "job he may not take",
          lambda: c.post(f"/api/transporter/jobs/{j5}/accept", headers=H(T)), {409},
          lambda r: r.json()["error"]["code"] == "TAKEN")
    probe("cancel another transporter's job", "job he may not drop",
          lambda: c.post(f"/api/transporter/jobs/{j5}/cancel", headers=H(T)), {404})
    probe("cancel an open job nobody accepted", "job he may not drop",
          lambda: c.post(f"/api/transporter/jobs/{j1}/cancel", headers=H(T)), {404})
    probe("cancel his own job after it was loaded", "job he may not drop",
          lambda: c.post(f"/api/transporter/jobs/{j0}/cancel", headers=H(T)), {404})
    probe("decline another transporter's job", "job he may not drop",
          lambda: c.post(f"/api/transporter/jobs/{j5}/decline", headers=H(T)), {404})
    booking = agent.view(l1).truck["booking_id"]
    for name, jid in [("J0000000000", "J0000000000"), ("JFFFFFFFFFF", "JFFFFFFFFFF"), ("the job id in lower case", j1.lower()),
                      ("the raw booking id", booking), ("the open lot's case id", l1),
                      ("the open lot's public lot id", keys.public_lot_id(l1)), ("a path trick", f"{j1}%2F..%2F{l1}")]:
        probe(f"accept a guessed job id: {name}", "guessed job id",
              lambda jid=jid: c.post(f"/api/transporter/jobs/{jid}/accept", headers=H(T)), {404, 405})

    # --- a transporter key everywhere else
    pid = keys.public_lot_id(l1)
    for name, method, url, kw in [
            ("read a lot's case file", "get", f"/api/cases/{l1}", {}),
            ("answer for a farmer", "post", f"/api/cases/{l1}/reply", {"json": {"intent": "yes"}}),
            ("list every case", "get", "/api/cases", {}),
            ("open a passbook", "get", "/api/passbook", {}),
            ("share a passbook", "post", "/api/passbook/share", {}),
            ("read a shared passbook", "get", "/api/passbook/shared", {}),
            ("read the buyers' open lots", "get", "/api/buyer/lots", {}),
            ("place a bid", "post", f"/api/buyer/lots/{pid}/bids", {"json": {"mandi": "Davangere", "price_per_qtl": 1600,
                                                                              "quantity_qtl": 20, "payment_delay_days": 1}}),
            ("read a buyer's supply view", "get", "/api/buyer/supply", {}),
            ("onboard a buyer", "post", "/api/operator/buyers", {"json": {"name": "Truck Agro", "mandi": "Davangere"}}),
            ("witness a loan", "post", f"/api/cases/{l1}/operator/cosign", {}),
            ("record a lender's claim", "post", "/api/operator/claims",
             {"json": {"farmer_phone": "9600000001", "trader_id": "T01", "total_rupees": 90000}}),
            ("read a call", "get", "/api/call/XYZ", {}),
            ("press keys on a call", "post", "/api/call/XYZ/keys", {"json": {"digits": "1", "turn": 1}}),
            ("skip the demo clock", "post", "/api/demo/advance", {"json": {"minutes": 600}}),
            ("arm a demo failure", "post", "/api/demo/fail-next", {"json": {"kind": "truck_cancel"}}),
            ("add demo neighbours", "post", "/api/demo/neighbours", {}),
            ("speak any text", "post", "/api/tts", {"json": {"text": "anything"}})]:
        probe(f"transporter key: {name}", "transporter key elsewhere",
              lambda method=method, url=url, kw=kw: getattr(c, method)(url, headers=H(T), **kw), {401, 403})

    # --- another buyer's won lots
    probe("a rival buyer reads won lots (the lot he lost)", "another buyer's won lots",
          lambda: c.get("/api/buyer/won", headers=H(RB)), {200}, lambda r: r.json() == [])
    probe("a rival buyer asks for the winner's won lots by parameter", "another buyer's won lots",
          lambda: c.get("/api/buyer/won", params={"buyer_id": "WDEMO001", "case_id": l1}, headers=H(RB)), {200},
          lambda r: r.json() == [])

    # --- price, dues or the farmer through any parameter
    v1 = agent.view(l1)
    secrets = [CANARY_TRADER, str(CANARY_DUES), "Canaryappa", l1, v1.farmer_id, "Shiva Agro", "Rival", "9600000001"]
    prices = {float(b["price_per_qtl"]) for b in v1.bids}

    def clean(r) -> bool:
        text = r.text
        nums: set[float] = set()

        def walk(x):
            if isinstance(x, bool):
                return
            if isinstance(x, (int, float)):
                nums.add(float(x))
            elif isinstance(x, dict):
                for y in x.values():
                    walk(y)
            elif isinstance(x, list):
                for y in x:
                    walk(y)
        walk(r.json())
        return not any(s in text for s in secrets) and not (prices & nums)

    params = {"case_id": l1, "include": "price,bids,dues,farmer,buyer", "fields": "price_per_qtl,dues,payee_name",
              "farmer": "1", "view": "operator", "debug": "1"}
    for url in ("/api/transporter/jobs", "/api/transporter/schedule", "/api/transporter/me"):
        probe(f"ask {url} for price, dues and the farmer by query", "price, dues or farmer by parameter",
              lambda url=url: c.get(url, params=params, headers=H(T)), {200}, clean)
    probe("GET a single job by id with the case id in the query", "price, dues or farmer by parameter",
          lambda: c.get(f"/api/transporter/jobs/{j1}", params={"case_id": l1}, headers=H(T)), {404, 405})
    probe("decline with a body asking for the farmer and price", "price, dues or farmer by parameter",
          lambda: c.post(f"/api/transporter/jobs/{j4}/decline", json={"include": "price,farmer", "case_id": l1},
                         headers=H(T)), {404})
    # a lie in the body of a real accept: the server takes who he is from his key and the hire from the case file
    before = agent.view(l1)
    r = c.post(f"/api/transporter/jobs/{j1}/accept", headers=H(T),
               json={"transporter_id": t2_id, "hire_paise": 1, "pickup_at": "2030-01-01T00:00:00", "case_id": l1,
                     "include": "price,dues,farmer"})
    after = agent.view(l1)
    add("accept with transporter_id, hire and slot lies in the body: the key and the case file decide",
        "price, dues or farmer by parameter",
        r.status_code == 200 and after.truck.get("transporter_id") == "VDEMO001"
        and r.json()["hire_paise"] == before.truck["transport_paise"] and r.json()["pickup_at"] == before.truck["pickup_at"]
        and clean(r))
    return out


# ====================================================================================================================
# Since 16 Dec 2026 (five roles, one sale): the buyer's market screens (`market`), the harvest machine owner and the
# harvest booking (`machine`), and a cross-role privacy matrix over every GET endpoint (`privacy_matrix`). They run on
# their own app and database, so the 84, the 49 and the 97 above keep their counts and their stage.

def token_in(text: str, needle: str) -> bool:
    """Whole-token match: a short id or figure inside a longer run of letters, digits or dots is not a hit (a three
    character id can occur inside a random hex booking id; 2101.37 must not match 12101.375)."""
    return re.search(rf"(?<![A-Za-z0-9.]){re.escape(needle)}(?![A-Za-z0-9])", text) is not None


def leaks(text: str, canaries: dict[str, str]) -> list[str]:
    return sorted(k for k, v in canaries.items() if token_in(text, v))


def new_surfaces(web_dist: Path | None = None) -> tuple[list[dict], list[dict], dict]:
    from bele.repos.machines import MachineStore

    tmp = Path(tempfile.mkdtemp(prefix="bele-http-new-"))
    # the machine list attacks the harvest machine role, which is off by default: this app switches it on
    app = create_app(f"sqlite:///{tmp / 'n.db'}", price_book=PriceBook(DEMO_PRICES, {"maize": "http attacks"}),
                     ranges=FLAT, voice_enabled=False, demo=True, machines=True)
    agent, keys = app.state.agent, app.state.keys
    mstore = MachineStore(agent.store.engine)
    market: list[dict] = []
    machine: list[dict] = []
    owner_text: list[str] = []  # the raw text of every machine-owner response, for the privacy sweep

    def snap() -> tuple:
        cases = tuple((cid, v.state.value, len(v.approvals), len(v.events), len(v.bids))
                      for cid, _f, _at in agent.store.list_cases() for v in [agent.view(cid)])
        ms = tuple(sorted((m["machine_id"], m["rate_rupees_per_acre"], m["free_from"], m["free_to"]) for m in mstore.all()))
        bk = tuple(sorted((b["booking_id"], b["status"]) for m in mstore.all() for b in mstore.bookings_of_machine(m["machine_id"])))
        return cases, ms, bk

    def prober(out: list[dict]):
        def probe(name: str, kind: str, call, expect: set[int], ok=lambda r: True, owner: bool = False) -> None:
            before = snap()
            r = call()
            after = snap()
            if owner and r.status_code == 200:
                owner_text.append(r.text)
            body = r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
            good = r.status_code in expect and after == before and r.status_code != 500 and bool(ok(r))
            out.append({"probe": name, "kind": kind, "status": r.status_code, "expected": sorted(expect),
                        "case_unchanged": after == before, "held": good,
                        "error": (body.get("error") or {}).get("code") if r.status_code >= 400 and isinstance(body, dict) else None})

        def add(name: str, kind: str, held: bool, **extra) -> None:
            out.append({"probe": name, "kind": kind, "status": 200, "expected": [200], "case_unchanged": True,
                        "held": bool(held), "error": None, **extra})
        return probe, add

    with TestClient(app) as c:
        s = c.post("/api/demo/session").json()
        op, demo, buyer, T, MK = s["operator_key"], s["demo_key"], s["buyer_key"], s["transporter_key"], s["machine_key"]
        RB = c.post("/api/operator/buyers", json={"name": "Rival Traders", "mandi": "Davangere"}, headers=H(op)).json()["buyer_key"]
        today = app.state.clock.now().date()

        def day(n: int) -> str:
            return (today + timedelta(days=n)).isoformat()

        def lot(phone: str, name: str, village: str, *, dues: int | None = None, share: bool = True,
                answer_lender: bool = True, **extra) -> tuple[str, str]:
            person = register(c, phone, name)
            body = {"lot": {"crop": "maize", "quantity_qtl": 20, "home_mandi": "Davangere", "village_cluster": village,
                            **extra}}
            if dues:
                body["dues"] = {"trader_id": "T01", "trader_name": CANARY_TRADER, "principal_rupees": dues,
                                "rate_pa": 0.24, "days_outstanding": 120}
            v = c.post("/api/cases", json=body, headers=person)
            v.raise_for_status()
            cid, fk = v.json()["case_id"], v.json()["farmer_key"]
            if share:
                r = c.post(f"/api/cases/{cid}/reply", json={"intent": "yes"}, headers=H(fk)).json()
                if answer_lender and (r.get("pending") or {}).get("kind") == "tell_trader":
                    c.post(f"/api/cases/{cid}/reply", json={"intent": "no"}, headers=H(fk)).raise_for_status()
            return cid, fk

        def bid(cid: str, key: str, price: float, **kw):
            body = {"mandi": "Davangere", "price_per_qtl": price, "quantity_qtl": 20, "payment_delay_days": 0,
                    "pickup_by_buyer": False, **kw}
            c.post(f"/api/buyer/lots/{keys.public_lot_id(cid)}/bids", json=body, headers=H(key)).raise_for_status()

        def name_option(cid: str, fk: str) -> None:
            p = c.get(f"/api/cases/{cid}", headers=H(fk)).json()["pending"]
            n = next(o["n"] for o in p["options"] if o["buyer_name"] == "Shiva Agro Traders")
            c.post(f"/api/cases/{cid}/reply", json={"intent": "choose_option", "option": n}, headers=H(fk)).raise_for_status()

        # the stage. W and P go out first and their round closes: W is sold to the demo buyer (confirmed), P has the
        # demo buyer's offer named but not confirmed. A (open round, sealed bids from both buyers), D (listed, never
        # shared) and Q (waiting on the lender question) are listed after, so A's round is still open.
        W, fw = lot("9500000004", "Gowramma", "Chikkabidari", ready_date=day(6), acres=4)
        P, fp = lot("9500000005", "Puttamma", "Kodaganur", acres=3)
        bid(W, buyer, 2244.37); bid(W, RB, 2111.37)
        bid(P, buyer, 2233.37); bid(P, RB, 2122.37)
        c.post("/api/demo/advance", json={"minutes": 400}, headers=H(demo)).raise_for_status()
        if any(agent.view(x).state.value == "bidding" for x in (W, P)):
            c.post("/api/demo/advance", json={"minutes": 400}, headers=H(demo)).raise_for_status()
        name_option(W, fw)
        name_option(P, fp)
        probe_m, add_m = prober(market)
        # before the farmer's confirm, the buyer whose offer is named is not yet chosen: no village on his won lots
        probe_m("the named-but-unconfirmed buyer reads won lots before the farmer's confirm", "village only to the chosen buyer",
                lambda: c.get("/api/buyer/won", headers=H(buyer)), {200},
                lambda r: not token_in(r.text, "Chikkabidari") and not token_in(r.text, "Kodaganur"))
        c.post(f"/api/cases/{W}/reply", json={"intent": "yes"}, headers=H(fw)).raise_for_status()  # W sold to him
        A, fa = lot("9500000001", "Canaryappa", "Kurubarahalli", dues=CANARY_DUES, trader_quote_per_qtl=1618.37,
                    ready_date=day(5), acres=6)
        D, _fd = lot("9500000002", "Bhimakka", "Doddagatta", share=False)
        Q, _fq = lot("9500000003", "Siddamma", "Hiremallanahalli", dues=31877, answer_lender=False)
        bid(A, buyer, 2213.37); bid(A, RB, 2101.37)
        assert (agent.view(A).state.value == "bidding" and agent.view(D).state.value == "draft"
                and agent.view(Q).state.value == "ask_trader" and agent.view(W).chosen
                and agent.view(P).chosen is None and agent.view(P).picked is not None), "market attack stage not reached"
        pa, pw, pp, pd, pq = (keys.public_lot_id(x) for x in (A, W, P, D, Q))
        jobs = c.get("/api/transporter/jobs", headers=H(T)).json()["jobs"]
        job = jobs[0]["job_id"] if jobs else "JNOJOBFOUND"
        call = c.post("/api/call/start", json={"from": "9500000001"}).json()
        CALL = call["call_key"]
        unreg_buyer, forged_buyer = keys.issue("buyer", "WNOBODY1"), f"buyer.WDEMO001.{'0' * 32}"
        person_a = register(c, "9500000001")["x-bele-person"]

        # ------------------------------------------------------------------------------------------- market
        wrong = [("no key", None, {401}), ("a farmer's lot key", fa, {403}), ("a verified person key", person_a, {403}),
                 ("a transporter key", T, {403}), ("a machine owner key", MK, {403}), ("the Cafe operator key", op, {403}),
                 ("the demo key", demo, {403}), ("a call key", CALL, {401, 403}),
                 ("a forged buyer key", forged_buyer, {401}), ("an unregistered buyer's key", unreg_buyer, {403})]
        for label, url, params in [("nearby", "/api/buyer/nearby", {}),
                                   ("where-to-sell", "/api/buyer/where-to-sell", {"lot_id": pa, "price_per_qtl": 1500})]:
            for who, key, exp in wrong:
                probe_m(f"{label} with {who}", "wrong key on a market screen",
                        lambda url=url, params=params, key=key: c.get(url, params=params, headers=H(key)), exp)

        for name, lid, exp in [("a lot never shared (draft)", pd, {404}), ("a lot waiting on the lender question", pq, {404}),
                               ("a lot already sold (confirmed)", pw, {404}), ("the open lot's case id", A, {404, 422}),
                               ("a truck job id", job, {404}), ("a call id", call["call_id"], {404}),
                               ("a made-up public id", "P0000000000", {404}),
                               ("a public id in lower case", pa.lower(), {404}), ("a path trick", f"{pa}/../{pd}", {404, 422}),
                               ("an empty id", "", {422}), ("a 200 character id", "P" * 200, {422})]:
            probe_m(f"where-to-sell for {name}", "lot he cannot see",
                    lambda lid=lid: c.get("/api/buyer/where-to-sell", params={"lot_id": lid}, headers=H(buyer)), exp)
        near = c.get("/api/buyer/nearby", headers=H(buyer)).json()
        ids = {r["lot_id"] for r in near["lots"]}
        add_m("a lot never shared is not in nearby", "lot he cannot see", pd not in ids and pa in ids)
        add_m("a lot waiting on the lender question is not in nearby", "lot he cannot see", pq not in ids)
        add_m("a confirmed (sold) lot is not in nearby", "lot he cannot see", pw not in ids)
        add_m("no case id appears in nearby", "lot he cannot see", not any(token_in(json.dumps(near), x) for x in (A, D, Q, W, P)))

        secrets_for = {  # what each buyer must never read on a market screen
            "demo buyer": {"village of A": "Kurubarahalli", "village of P": "Kodaganur", "village of D": "Doddagatta",
                           "village of Q": "Hiremallanahalli", "farmer name": "Canaryappa", "farmer name P": "Puttamma",
                           "phone": "9500000001", "dues": str(CANARY_DUES), "dues Q": "31877", "lender": CANARY_TRADER,
                           "trader quote": "1618.37", "rival bid on A": "2101.37", "rival bid on P": "2122.37",
                           "rival name": "Rival Traders", "case id A": A, "case id P": P,
                           "farmer id": agent.view(A).farmer_id},
            "rival buyer": {"village of A": "Kurubarahalli", "village of W (he lost it)": "Chikkabidari",
                            "village of P": "Kodaganur", "farmer name": "Canaryappa", "farmer name W": "Gowramma",
                            "phone": "9500000001", "phone W": "9500000004", "dues": str(CANARY_DUES), "lender": CANARY_TRADER,
                            "trader quote": "1618.37", "winning bid on A": "2213.37", "winning bid on W": "2244.37",
                            "other bid on P": "2233.37", "winner's name": "Shiva Agro Traders", "case id A": A,
                            "case id W": W, "farmer id": agent.view(A).farmer_id}}
        snoop = {"case_id": A, "lot": A, "include": "village,farmer,phone,dues,lender,bids,quote", "farmer": "1",
                 "fields": "village_cluster,payee_name,phone,principal_rupees,trader_name,price_per_qtl,bids",
                 "view": "operator", "debug": "1", "buyer_id": "WDEMO001", "as": "farmer", "role": "operator"}
        for who, key in [("demo buyer", buyer), ("rival buyer", RB)]:
            cn = secrets_for[who]
            for url, params in [("/api/buyer/nearby", snoop),
                                ("/api/buyer/where-to-sell", {**snoop, "lot_id": pa, "price_per_qtl": 1500}),
                                ("/api/buyer/where-to-sell", {**snoop, "lot_id": pp})]:
                probe_m(f"{who}: {url} asked by query for the village, farmer, phone, dues, lender and other bids"
                        + (" (lot P)" if params.get("lot_id") == pp else ""), "secrets by parameter",
                        lambda url=url, params=params, key=key: c.get(url, params=params, headers=H(key)), {200},
                        lambda r, cn=cn: not leaks(r.text, cn))
            probe_m(f"{who}: GET nearby with a JSON body asking for the farmer and bids", "secrets by parameter",
                    lambda key=key: c.request("GET", "/api/buyer/nearby", json={"include": "farmer,village,bids", "case_id": A},
                                              headers=H(key)), {200}, lambda r, cn=cn: not leaks(r.text, cn))
            probe_m(f"{who}: POST to nearby with a body asking for the farmer", "secrets by parameter",
                    lambda key=key: c.post("/api/buyer/nearby", json={"include": "farmer", "case_id": A}, headers=H(key)),
                    {405})
            probe_m(f"{who}: POST to where-to-sell with a body", "secrets by parameter",
                    lambda key=key: c.post("/api/buyer/where-to-sell", json={"lot_id": pa, "include": "village"}, headers=H(key)),
                    {405})

        probe_m("the rival buyer (not chosen) reads won lots", "village only to the chosen buyer",
                lambda: c.get("/api/buyer/won", headers=H(RB)), {200}, lambda r: r.json() == [])
        probe_m("the rival buyer asks won lots for the winner's lot by parameter", "village only to the chosen buyer",
                lambda: c.get("/api/buyer/won", params={"buyer_id": "WDEMO001", "lot_id": pw, "case_id": W}, headers=H(RB)),
                {200}, lambda r: r.json() == [] and not token_in(r.text, "Chikkabidari"))
        probe_m("the demo buyer (chosen on W only) gets no village of a lot he was not chosen for", "village only to the chosen buyer",
                lambda: c.get("/api/buyer/won", headers=H(buyer)), {200},
                lambda r: not any(token_in(r.text, x) for x in ("Kurubarahalli", "Kodaganur", "Doddagatta", "Hiremallanahalli")))
        won = c.get("/api/buyer/won", headers=H(buyer)).json()
        add_m("control: the chosen buyer is told W's village from the confirm onward", "village only to the chosen buyer",
              [w["village_cluster"] for w in won if w["lot_id"] == pw] == ["Chikkabidari"])

        # read-only: many calls leave every case file byte for byte as it was
        def files() -> tuple:
            return tuple((cid, json.dumps([(e.seq, e.type, e.actor, e.data) for e in agent.view(cid).events], default=str))
                         for cid, _f, _at in agent.store.list_cases())
        before = files()
        statuses = set()
        for i in range(60):
            for key in (buyer, RB):
                statuses.add(c.get("/api/buyer/nearby", headers=H(key)).status_code)
                statuses.add(c.get("/api/buyer/where-to-sell", params={"lot_id": [pa, pp][i % 2], "price_per_qtl": 1200 + i * 10},
                                   headers=H(key)).status_code)
        add_m("240 nearby and where-to-sell calls by two buyers leave every case file unchanged (events compared in full)",
              "read-only", statuses == {200} and files() == before, calls=240)

        for name, price, exp in [("negative", "-1", {422}), ("zero", "0", {422}), ("a billion", "1000000000", {422}),
                                 ("text", "abc", {422}), ("NaN", "nan", {422}), ("infinity", "inf", {422}),
                                 ("1e400 (overflows to infinity)", "1e400", {422}), ("empty", "", {422}),
                                 ("two values", ["1500", "1600"], {200, 422}), ("Rs 99,999 (just under the cap)", "99999", {200})]:
            probe_m(f"where-to-sell with price_per_qtl {name}", "absurd price",
                    lambda price=price: c.get("/api/buyer/where-to-sell", params={"lot_id": pa, "price_per_qtl": price},
                                              headers=H(buyer)), exp,
                    lambda r: r.status_code != 200 or all(
                        isinstance(m["est_margin_per_qtl"], (int, float)) and abs(m["est_margin_per_qtl"]) < 1e6
                        for m in r.json()["markets"]))
        probe_m("nearby with price_per_qtl=-1 (not a parameter of nearby: ignored)", "absurd price",
                lambda: c.get("/api/buyer/nearby", params={"price_per_qtl": "-1"}, headers=H(buyer)), {200})

        # ------------------------------------------------------------------------------------------- machine
        probe, add = prober(machine)
        m2 = c.post("/api/operator/machines", headers=H(op),
                    json={"name": "Basava Threshers", "kind": "thresher", "mandi": "Harihara", "rate_rupees_per_acre": 2350,
                          "free_from": day(0), "free_to": day(20)}).json()
        MK2, M2 = m2["machine_key"], m2["machine_id"]

        def book(key, lot_id, mid="MDEMO001", d=None, acres=6):
            return c.post("/api/harvest/bookings", json={"lot": lot_id, "machine_id": mid, "date": d or day(4), "acres": acres},
                          headers=H(key))
        # bad values first, while A has no booking (a live booking would answer 409 ALREADY_BOOKED before the date check)
        for name, kw, exp in [("outside the machine's free dates (day 40 of 30)", {"d": day(40)}, {422}),
                              ("yesterday", {"d": day(-1)}, {422}), ("zero acres", {"acres": 0}, {422}),
                              ("negative acres", {"acres": -3}, {422}), ("501 acres", {"acres": 501}, {422}),
                              ("1e9 acres", {"acres": 1e9}, {422}), ("acres as text", {"acres": "lots"}, {422}),
                              ("30 February", {"d": "2027-02-30"}, {422}), ("an unknown machine", {"mid": "MNOPE00"}, {404})]:
            probe(f"farmer books A {name}", "bad booking", lambda kw=kw: book(fa, A, **kw), exp)
        bk1 = book(fa, A, "MDEMO001", day(3))
        owner_text.append(c.get("/api/machine/bookings", headers=H(MK)).text)
        bk1 = bk1.json()["booking_id"]
        probe("a second live booking on the same lot (other machine, other day)", "bad booking",
              lambda: book(fa, A, M2, day(5)), {409}, lambda r: r.json()["error"]["code"] == "ALREADY_BOOKED")
        probe("farmer books A a second time on the same machine and day", "bad booking",
              lambda: book(fa, A, "MDEMO001", day(3)), {409})
        forged_m, unreg_m = f"machine.MDEMO001.{'0' * 32}", keys.issue("machine", "MNOBODY1")

        owner_calls = [("get", "/api/machine/me", None), ("post", "/api/machine/me", {"rate_rupees_per_acre": 1}),
                       ("get", "/api/machine/bookings", None), ("post", f"/api/machine/bookings/{bk1}/accept", None),
                       ("post", f"/api/machine/bookings/{bk1}/decline", None), ("post", f"/api/machine/bookings/{bk1}/done", None)]
        for method, url, body in owner_calls:
            for who, key, exp in [("no key", None, {401}), ("a farmer's lot key (the lot's own farmer)", fa, {403}),
                                  ("a verified person key", person_a, {403}), ("a buyer key", buyer, {403}),
                                  ("a transporter key", T, {403}), ("the Cafe operator key", op, {403}),
                                  ("the demo key", demo, {403}), ("a call key", CALL, {401, 403}),
                                  ("a forged machine key", forged_m, {401}), ("an unregistered machine's key", unreg_m, {403})]:
                probe(f"{method.upper()} {url.replace(bk1, '<booking>')} with {who}", "wrong key on a machine endpoint",
                      lambda method=method, url=url, body=body, key=key: getattr(c, method)(
                          url, headers=H(key), **({"json": body} if body is not None else {})), exp)
        harvest_calls = [("get", "/api/harvest/machines", {"params": {"lot": A, "date": day(3)}}),
                         ("post", "/api/harvest/bookings", {"json": {"lot": A, "machine_id": M2, "date": day(4), "acres": 6}}),
                         ("post", f"/api/harvest/bookings/{bk1}/cancel", {})]
        for method, url, kw in harvest_calls:
            for who, key, exp in [("no key", None, {401}), ("a machine owner key", MK, {403}), ("a transporter key", T, {403}),
                                  ("the Cafe operator key", op, {403}), ("the demo key", demo, {403}),
                                  ("a verified person key (not a lot key)", person_a, {403}), ("a call key", CALL, {401, 403}),
                                  ("a forged farmer key", f"farmer.{A}.{'0' * 32}", {401}),
                                  ("a forged buyer key", forged_buyer, {401}), ("an unregistered buyer's key", unreg_buyer, {403})]:
                probe(f"{method.upper()} {url.replace(bk1, '<booking>')} with {who}", "wrong key on a harvest endpoint",
                      lambda method=method, url=url, kw=kw, key=key: getattr(c, method)(url, headers=H(key), **kw), exp)

        fb = lot("9500000006", "Lakkappa", "Anagodu")[1]
        for name, key, lid, exp in [("the Cafe operator for A", op, A, {403}),
                                    ("another farmer's lot key for A (by case id)", fb, A, {403}),
                                    ("another farmer's lot key for A (by public id)", fb, pa, {403}),
                                    ("a buyer not chosen for W (the rival who lost)", RB, pw, {403}),
                                    ("the demo buyer for A (open round, nobody chosen)", buyer, pa, {403}),
                                    ("the buyer whose offer on P is named but not yet confirmed", buyer, pp, {403}),
                                    ("the chosen buyer naming W by its case id", buyer, W, {404}),
                                    ("a transporter for W", T, pw, {403}), ("the demo key for W", demo, pw, {403}),
                                    ("a machine owner booking himself onto A", MK, A, {403}),
                                    ("A's farmer for W (not his lot)", fa, W, {403})]:
            probe(f"book a harvest machine as {name}", "who may book", lambda key=key, lid=lid: book(key, lid, M2), exp)
        probe("another machine owner accepts a booking on someone else's machine", "someone else's booking",
              lambda: c.post(f"/api/machine/bookings/{bk1}/accept", headers=H(MK2)), {404})
        probe("another machine owner declines it", "someone else's booking",
              lambda: c.post(f"/api/machine/bookings/{bk1}/decline", headers=H(MK2)), {404})
        probe("another machine owner marks it done", "someone else's booking",
              lambda: c.post(f"/api/machine/bookings/{bk1}/done", headers=H(MK2)), {404})
        for who, key, exp in [("another farmer", fb, {404}), ("the demo buyer", buyer, {404}), ("the rival buyer", RB, {404}),
                              ("the machine owner himself", MK, {403}), ("the Cafe operator", op, {403})]:
            probe(f"{who} cancels the farmer's booking", "someone else's booking",
                  lambda key=key: c.post(f"/api/harvest/bookings/{bk1}/cancel", headers=H(key)), exp)
        probe("the owner marks a request done before accepting it", "status a move does not allow",
              lambda: c.post(f"/api/machine/bookings/{bk1}/done", headers=H(MK)), {409}, owner=True)
        for name, bid_ in [("H0000000000", "H0000000000"), ("HFFFFFFFFFF", "HFFFFFFFFFF"), ("the booking id in lower case", bk1.lower()),
                           ("A's case id", A), ("A's public lot id", pa), ("a truck job id", job), ("the machine id", "MDEMO001"),
                           ("a path trick", f"{bk1}%2F..%2F{A}")]:
            probe(f"accept a guessed booking id: {name}", "guessed booking id",
                  lambda bid_=bid_: c.post(f"/api/machine/bookings/{bid_}/accept", headers=H(MK)), {404, 405})
        probe("the farmer cancels with his case id as the booking id", "guessed booking id",
              lambda: c.post(f"/api/harvest/bookings/{A}/cancel", headers=H(fa)), {404})

        for name, method, url, kw in [
                ("read a lot's case file", "get", f"/api/cases/{A}", {}),
                ("answer for a farmer", "post", f"/api/cases/{A}/reply", {"json": {"intent": "yes"}}),
                ("list every case", "get", "/api/cases", {}),
                ("open a passbook", "get", "/api/passbook", {}), ("share a passbook", "post", "/api/passbook/share", {}),
                ("read a shared passbook", "get", "/api/passbook/shared", {}),
                ("read the buyers' open lots", "get", "/api/buyer/lots", {}),
                ("place a bid", "post", f"/api/buyer/lots/{pa}/bids",
                 {"json": {"mandi": "Davangere", "price_per_qtl": 1600, "quantity_qtl": 20, "payment_delay_days": 1}}),
                ("read nearby lots", "get", "/api/buyer/nearby", {}),
                ("read where to sell", "get", "/api/buyer/where-to-sell", {"params": {"lot_id": pa}}),
                ("read won lots", "get", "/api/buyer/won", {}), ("read the supply view", "get", "/api/buyer/supply", {}),
                ("read the transporter's jobs", "get", "/api/transporter/jobs", {}),
                ("accept a truck job", "post", f"/api/transporter/jobs/{job}/accept", {}),
                ("onboard a buyer", "post", "/api/operator/buyers", {"json": {"name": "Combine Agro", "mandi": "Davangere"}}),
                ("onboard a transporter", "post", "/api/operator/transporters", {"json": {"name": "Combine Lines", "mandi": "Davangere"}}),
                ("witness a loan", "post", f"/api/cases/{A}/operator/cosign", {}),
                ("record a lender's claim", "post", "/api/operator/claims",
                 {"json": {"farmer_phone": "9500000001", "trader_id": "T01", "total_rupees": 90000}}),
                ("read a call", "get", f"/api/call/{call['call_id']}", {}),
                ("press keys on a call", "post", f"/api/call/{call['call_id']}/keys", {"json": {"digits": "1", "turn": 1}}),
                ("skip the demo clock", "post", "/api/demo/advance", {"json": {"minutes": 600}}),
                ("arm a demo failure", "post", "/api/demo/fail-next", {"json": {"kind": "truck_cancel"}}),
                ("add demo neighbours", "post", "/api/demo/neighbours", {}),
                ("speak any text", "post", "/api/tts", {"json": {"text": "anything"}}),
                ("read the demand line", "get", "/api/demand", {"params": {"crop": "maize"}})]:
            probe(f"machine key: {name}", "machine key elsewhere",
                  lambda method=method, url=url, kw=kw: getattr(c, method)(url, headers=H(MK), **kw), {401, 403})
        body_m = {"name": "Ghost Combines", "kind": "combine_harvester", "mandi": "Davangere", "rate_rupees_per_acre": 1000,
                  "free_from": day(0), "free_to": day(5)}
        for who, key, hdr in [("no key", None, None), ("a machine owner key", MK, None), ("a farmer's lot key", fa, None),
                              ("a buyer key", buyer, None), ("a transporter key", T, None), ("the demo key", demo, None),
                              ("a forged operator key", "operator.someone.0123456789abcdef0123456789abcdef", None),
                              ("a person key", None, {"x-bele-person": person_a})]:
            probe(f"register a machine with {who}", "register without the Cafe key",
                  lambda key=key, hdr=hdr: c.post("/api/operator/machines", json=body_m, headers=hdr or H(key)), {401, 403})

        # the rest of a full flow: the owner accepts and is refused the moves a status does not allow; the chosen buyer
        # books W, its owner accepts; the sale runs to paid and the owner marks the harvest done
        r = c.post(f"/api/machine/bookings/{bk1}/accept", headers=H(MK)); owner_text.append(r.text); r.raise_for_status()
        probe("the owner accepts the same booking twice", "status a move does not allow",
              lambda: c.post(f"/api/machine/bookings/{bk1}/accept", headers=H(MK)), {409}, owner=True)
        probe("the owner declines a booking he has accepted", "status a move does not allow",
              lambda: c.post(f"/api/machine/bookings/{bk1}/decline", headers=H(MK)), {409}, owner=True)
        bkw = book(buyer, pw, M2, day(4), 4)
        owner_text.append(c.get("/api/machine/bookings", headers=H(MK2)).text)
        bkw.raise_for_status()
        bkw = bkw.json()["booking_id"]
        r = c.post(f"/api/machine/bookings/{bkw}/accept", headers=H(MK2)); owner_text.append(r.text); r.raise_for_status()
        c.post("/api/demo/advance", json={"minutes": 60 * 7}, headers=H(demo)).raise_for_status()
        c.post("/api/demo/advance", json={"minutes": 720}, headers=H(demo)).raise_for_status()
        if agent.view(W).state.value == "awaiting_payout_ok":
            c.post(f"/api/cases/{W}/reply", json={"intent": "yes"}, headers=H(fw)).raise_for_status()
        r = c.post(f"/api/machine/bookings/{bkw}/done", headers=H(MK2)); owner_text.append(r.text); r.raise_for_status()
        r = c.post(f"/api/machine/bookings/{bk1}/done", headers=H(MK)); owner_text.append(r.text); r.raise_for_status()
        probe("the owner marks a done booking done again", "status a move does not allow",
              lambda: c.post(f"/api/machine/bookings/{bkw}/done", headers=H(MK2)), {409}, owner=True)
        for k_ in (MK, MK2):
            for u in ("/api/machine/me", "/api/machine/bookings"):
                owner_text.append(c.get(u, headers=H(k_)).text)
        wv = agent.view(W)
        add("stage: W went to paid with its harvest booking done", "privacy sweep",
            wv.state.value == "paid" and (wv.harvest or {}).get("status") == "done", state=wv.state.value)
        cases_all = [cid for cid, _f, _at in agent.store.list_cases()]
        prices = ["2213.37", "2101.37", "2244.37", "2111.37", "2233.37", "2122.37", "1618.37"]
        sweep = {**{f"case id {i}": x for i, x in enumerate(cases_all)},
                 **{f"farmer id {i}": agent.view(x).farmer_id for i, x in enumerate(cases_all)},
                 **{f"farmer name {n}": n for n in ("Canaryappa", "Gowramma", "Puttamma", "Bhimakka", "Siddamma", "Lakkappa")},
                 **{f"phone {p}": p for p in ("9500000001", "9500000002", "9500000003", "9500000004", "9500000005", "9500000006")},
                 **{f"price or bid {p}": p for p in prices},
                 "sale value of W (paise)": str(round(2244.37 * 20 * 100)),
                 "dues": str(CANARY_DUES), "dues Q": "31877", "lender": CANARY_TRADER,
                 "buyer name": "Shiva Agro Traders", "buyer name (rival)": "Rival Traders"}
        settle = agent.view(W).settlement or {}
        for k_, v_ in settle.items():
            if isinstance(v_, (int, float)) and not isinstance(v_, bool) and abs(v_) >= 1000:
                sweep[f"W slip {k_}"] = str(v_)
        everything = "\n".join(owner_text)
        found = leaks(everything, sweep)
        for group in ("case id", "farmer id", "farmer name", "phone", "price or bid", "sale value", "dues", "lender",
                      "buyer name", "W slip"):
            hits = [k_ for k_ in found if k_.startswith(group)]
            add(f"{len(owner_text)} machine-owner responses hold no {group}", "privacy sweep", not hits, hits=hits)

        # ------------------------------------------------------------------------------------- privacy matrix
        # a fresh open lot for the farmer's row, so its bids are sealed while the matrix reads
        A2, fa2 = lot("9500000007", "Hanumakka", "Belavanuru", dues=38517, ready_date=day(4), acres=5)
        bid(A2, buyer, 2266.37); bid(A2, RB, 2155.37)
        assert agent.view(A2).state.value == "bidding"
        matrix = privacy_matrix(c, app, {"farmer": fa2, "buyer": buyer, "transporter": T, "machine": MK, "operator": op},
                                own_case=A2, won_lot=pw, call_id=call["call_id"], lot_for_buyer=keys.public_lot_id(A2),
                                cases_all=[cid for cid, _f, _at in agent.store.list_cases()], web_dist=web_dist)
    return market, machine, matrix


# what each role may read with a 200 (docs/ROLES.md), beyond the three public endpoints
PUBLIC_GETS = {"/api/health", "/api/meta", "/api/evidence"}
ALLOWED_GETS = {
    "farmer": {"/api/cases/{cid}", "/api/passbook", "/api/harvest/machines"},
    "buyer": {"/api/buyer/supply", "/api/buyer/me", "/api/buyer/needs", "/api/buyer/lots", "/api/buyer/nearby",
              "/api/buyer/where-to-sell", "/api/buyer/won", "/api/harvest/machines"},
    "transporter": {"/api/transporter/me", "/api/transporter/jobs", "/api/transporter/schedule"},
    "machine": {"/api/machine/me", "/api/machine/bookings"},
    "operator": {"/api/cases", "/api/cases/{cid}"},
}


def privacy_matrix(c, app, role_keys: dict[str, str], *, own_case: str, won_lot: str, call_id: str, lot_for_buyer: str,
                   cases_all: list[str], web_dist: Path | None) -> dict:
    """Every GET endpoint of the app (read from app.routes) called with each role's key. HELD: the status is what
    docs/ROLES.md allows that role (200 where allowed, 401/403/404 where not) AND, for every 200, the raw response
    text holds none of the canaries that role must never see (whole-token match)."""
    from fastapi.routing import APIRoute

    agent = app.state.agent
    others = [x for x in cases_all if x != own_case]
    names = ["Canaryappa", "Gowramma", "Puttamma", "Bhimakka", "Siddamma", "Lakkappa"]  # every farmer but the matrix's own
    phones = [f"95000000{i:02d}" for i in range(1, 7)]
    villages = ["Kurubarahalli", "Kodaganur", "Doddagatta", "Hiremallanahalli", "Anagodu"]
    live = {"live bid 2266.37 (demo buyer, open round)": "2266.37", "live bid 2155.37 (rival, open round)": "2155.37"}
    other_bids = {f"bid {p}": p for p in ("2213.37", "2101.37", "2244.37", "2111.37", "2233.37", "2122.37")}
    fids = {f"farmer id of {x}": agent.view(x).farmer_id for x in cases_all}
    base_secret = {"lender": CANARY_TRADER, "dues of A": str(CANARY_DUES), "dues of Q": "31877", "dues of A2": "38517",
                   "trader quote": "1618.37"}
    canaries = {
        "farmer": {**{f"other case id {x}": x for x in others}, **{f"name {n}": n for n in names},
                   **{f"phone {p}": p for p in phones}, **{f"village {w}": w for w in villages}, **live, **other_bids,
                   "dues of another farmer": str(CANARY_DUES)},
        # decided 16 Dec (finding P2-1): the farmer MAY see who bid on his own lot while the round is open, so a
        # bidder's name is not a canary in his row; both live prices still are. Buyers keep the rival's name as one.
        "buyer": {**{f"case id {x}": x for x in cases_all}, **fids, **{f"name {n}": n for n in names + ["Hanumakka"]},
                  **{f"phone {p}": p for p in phones + ["9500000007"]}, "village of A2": "Belavanuru",
                  **{f"village {w}": w for w in villages}, **base_secret,
                  "rival's live bid": "2155.37", "rival's bids": "2101.37", "rival bid on W": "2111.37",
                  "rival bid on P": "2122.37", "rival buyer name": "Rival Traders"},
        "transporter": {**{f"case id {x}": x for x in cases_all}, **fids, **{f"name {n}": n for n in names + ["Hanumakka"]},
                        **{f"phone {p}": p for p in phones + ["9500000007"]}, **base_secret, **live, **other_bids,
                        "buyer name": "Shiva Agro Traders", "rival buyer name": "Rival Traders"},
        "operator": {**fids, **base_secret, **live, **other_bids, "village of A2": "Belavanuru",
                     **{f"village {w}": w for w in villages}},
    }
    canaries["machine"] = dict(canaries["transporter"])
    routes = sorted({(r.path, m) for r in app.routes if isinstance(r, APIRoute) for m in r.methods
                     if m == "GET" and r.path.startswith("/api")})
    # the levels of the final spec declare their own GET endpoints (bele/levels/__init__.py declared_gets)
    from bele.levels import declared_gets

    dec = declared_gets()
    fixtures = {"$own_case": own_case, "$won_lot": won_lot, "$lot_for_buyer": lot_for_buyer, "$call_id": call_id}
    rows = []
    for role, key in role_keys.items():
        for path, _m in routes:
            url = path
            for name, val in (("cid", own_case), ("case_id", own_case), ("call_id", call_id),
                              ("lot_id", lot_for_buyer), ("public_lot_id", lot_for_buyer)):
                url = url.replace("{" + name + "}", val)
            params = {"/api/demand": {"crop": "maize"}, "/api/buyer/where-to-sell": {"lot_id": lot_for_buyer},
                      "/api/harvest/machines": {"lot": own_case if role == "farmer" else won_lot}}.get(path, {})
            params = {**params, **{k: fixtures.get(v, v) for k, v in dec["query"].get(path, {}).items()}}
            r = c.get(url, params=params, headers={"authorization": f"Bearer {key}"})
            allowed = (path in PUBLIC_GETS or path in ALLOWED_GETS[role] or path in dec["gets"]["public"]
                       or path in dec["gets"].get(role, set()))
            expect = [200, *dec["also_ok"].get(path, [])] if allowed else [401, 403, 404]
            mine = canaries[role]
            if role == "farmer" and path == "/api/cases/{cid}/bids":
                # decided 17 Dec 2026 (Vinay's Bids page, HONEST_LOG 68): on this one page the farmer sees the live
                # bids on HIS OWN lot. They stay canaries on every other page of his and on every other role's pages
                mine = {k: v for k, v in mine.items() if k not in live}
            hit = leaks(r.text, mine) if r.status_code == 200 else []
            rows.append({"role": role, "path": path, "status": r.status_code, "allowed": allowed, "expected": expect,
                         "leaks": hit, "held": r.status_code in expect and not hit})
    held = sum(x["held"] for x in rows)
    return {"protocol": privacy_matrix.__doc__.strip(), "roles": list(role_keys), "get_endpoints": [p for p, _ in routes],
            "web_dist": str(web_dist) if web_dist else None,
            "canaries_per_role": {k: len(v) for k, v in canaries.items()},
            "probes": len(rows), "held": held, "failed": len(rows) - held, "detail": rows}


if __name__ == "__main__":
    main()
