"""H-buyers: attack probes against the buyer level (L4) over HTTP, on the real app factory (FastAPI TestClient).

Each probe states the attack, what must happen, and what did. HELD when the status is the expected one and, where
the probe says so, the response text holds none of the listed canaries (whole value match). Two apps: one in demo
mode (accounts active at once, codes on screen) and one without (accounts pending until the Cafe approves, codes
never on screen). Fixed ranges, voice off: no key, no network, no model.

Usage: uv run python eval/attacks_buyers.py      (writes evidence/H-buyers_<YYYYMMDD-HHMM>.json, prints held/total)
"""

from __future__ import annotations

import json
import sys
import tempfile
from datetime import datetime
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import text

from bele.adapters.simulated import PriceBook
from bele.api.app import create_app
from bele.domain.decision import PriceRange
from bele.forecast.service import FixedRanges
from bele.wiring import DEMO_PRICES

ROOT = Path(__file__).resolve().parents[1]
FLAT = FixedRanges({("maize", "Davangere"): [PriceRange(28, 1400, 1550, 1700, 0.81),
                                             PriceRange(56, 1380, 1560, 1750, 0.83)]})
BANK, LICENCE, PHONE = "50100423318877", "APMC/DVG/2024/0917", "9811100001"
CEILING = "1713.37"
FARMER_NAME, FARMER_PHONE, VILLAGE = "Kariyappa-Canary-Farmer", "9500005001", "Kurubarahalli-Canary-Village"
RESULTS: list[dict] = []


def H(k: str | None) -> dict:
    return {"authorization": f"Bearer {k}"} if k else {}


def probe(group: str, attack: str, expect: str, fn, statuses: set[int], canaries: dict[str, str] | None = None):
    try:
        r = fn()
        status, body = r.status_code, r.text
    except Exception as e:  # noqa: BLE001  a crash is never held
        status, body = 0, repr(e)
    hits = [k for k, v in (canaries or {}).items() if v in body]
    RESULTS.append({"group": group, "attack": attack, "expect": expect, "status": status,
                    "expected": sorted(statuses), "leaks": hits, "held": status in statuses and not hits})
    return body


def code(c, role, phone):
    c.post("/api/accounts/otp", json={"role": role, "phone": phone}).raise_for_status()
    return c.app.state.sms.outbox[-1]["text"].split("code is ")[1][:6]


def app_for(demo: bool):
    db = Path(tempfile.mkdtemp(prefix="bele-h4-")) / "h.db"
    return create_app(f"sqlite:///{db}", price_book=PriceBook(DEMO_PRICES, {"maize": "test"}), ranges=FLAT,
                      voice_enabled=False, demo=demo)


def buyer_body(c, phone=PHONE, name="Kotturu Grain Traders", **kw):
    return {"role": "buyer", "phone": phone, "code": code(c, "buyer", phone), "name": name, "mandi": "Davangere",
            "kind": "trader", "bank_account": BANK, "licence": LICENCE, **kw}


def non_demo() -> None:
    app = app_for(False)
    with TestClient(app) as c:
        op = H(app.state.keys.issue("operator", "cafe-davangere-01"))
        g = "accounts (no demo)"
        r = c.post("/api/accounts/otp", json={"role": "buyer", "phone": PHONE}).json()
        sent = app.state.sms.outbox[-1]["text"].split("code is ")[1][:6]
        probe(g, "read the one-time code off the OTP response outside demo mode", "no code in the response",
              lambda: c.post("/api/accounts/otp", json={"role": "buyer", "phone": "9811100002"}), {200},
              {"the code just sent": app.state.sms.outbox[-1]["text"].split("code is ")[1][:6]})
        probe(g, "verify with a wrong code", "403", lambda: c.post("/api/accounts/verify", json={
            **{k: v for k, v in buyer_body(c).items() if k != "code"}, "code": "000000"}), {403})
        del r, sent
        b = c.post("/api/accounts/verify", json=buyer_body(c)).json()
        probe(g, "a pending buyer is handed a signed key", "no key until the Cafe approves",
              lambda: _Resp(200 if b["key"] is None and b["status"] == "pending" else 500, json.dumps(b)), {200})
        forged = H(app.state.keys.issue("buyer", b["account_id"]))
        for url in ("/api/buyer/me", "/api/buyer/nearby", "/api/buyer/won", "/api/buyer/supply", "/api/buyer/needs",
                    "/api/buyer/agent"):
            probe(g, f"a signed key for a PENDING buyer reads {url}", "403 until approved",
                  lambda url=url: c.get(url, headers=forged), {403})
        probe(g, "a pending buyer posts a need", "403", lambda: c.post("/api/buyer/needs", headers=forged, json={
            "crop": "maize", "quantity_qtl": 5, "week": datetime.now().date().isoformat()}), {403})
        probe(g, "a pending buyer bids", "403", lambda: c.post("/api/buyer/lots/PX/bids", headers=forged, json={
            "mandi": "Davangere", "price_per_qtl": 1500, "quantity_qtl": 5, "payment_delay_days": 0}), {403})
        probe(g, "a pending buyer sets a ceiling", "403", lambda: c.post(
            "/api/buyer/agent/ceiling", headers=forged, json={"need_id": 1, "max_landed_price_per_qtl": 1600}), {403})
        t = c.post("/api/accounts/verify", json={"role": "transporter", "phone": "9822200002",
                                                 "code": code(c, "transporter", "9822200002"),
                                                 "name": "Sri Ganesha Lorry Service", "mandi": "Davangere"}).json()
        tf = H(app.state.keys.issue("transporter", t["account_id"]))
        for url in ("/api/transporter/me", "/api/transporter/jobs", "/api/transporter/schedule"):
            probe(g, f"a signed key for a PENDING transporter reads {url}", "403 until approved",
                  lambda url=url: c.get(url, headers=tf), {403})
        probe(g, "the pending buyer approves himself", "403",
              lambda: c.post(f"/api/operator/accounts/{b['account_id']}/approve", headers=forged), {403})
        probe(g, "the pending transporter approves the buyer", "403",
              lambda: c.post(f"/api/operator/accounts/{b['account_id']}/approve", headers=tf), {403})
        probe(g, "approve with no key", "401",
              lambda: c.post(f"/api/operator/accounts/{b['account_id']}/approve"), {401})
        probe(g, "the Cafe approves", "200", lambda: c.post(f"/api/operator/accounts/{b['account_id']}/approve",
                                                            headers=op), {200})
        probe(g, "the Cafe approves the same account twice", "409",
              lambda: c.post(f"/api/operator/accounts/{b['account_id']}/approve", headers=op), {409})
        probe(g, "reject an account that is already active", "409",
              lambda: c.post(f"/api/operator/accounts/{b['account_id']}/reject", headers=op), {409})
        probe(g, "approve an account that does not exist", "404",
              lambda: c.post("/api/operator/accounts/WNOPE123/approve", headers=op), {404})
        probe(g, "the Cafe's account list holds a raw phone, bank account or licence", "none",
              lambda: c.get("/api/operator/accounts", headers=op), {200},
              {"bank": BANK, "licence": LICENCE, "phone": PHONE})


class _Resp:
    def __init__(self, status: int, body: str) -> None:
        self.status_code, self.text = status, body


def demo() -> None:
    app = app_for(True)
    with TestClient(app) as c:
        s = c.post("/api/demo/session").json()
        op, buyer, tr, dk = H(s["operator_key"]), H(s["buyer_key"]), H(s["transporter_key"]), H(s["demo_key"])
        g = "identity"
        for role in ("farmer", "operator", "machine", "demo"):
            probe(g, f"self-register as role {role}", "422",
                  lambda role=role: c.post("/api/accounts/otp", json={"role": role, "phone": PHONE}), {422})
        probe(g, "verify with an extra field (is_operator)", "422", lambda: c.post(
            "/api/accounts/verify", json={**buyer_body(c), "is_operator": True}), {422})
        first = c.post("/api/accounts/verify", json=buyer_body(c)).json()
        fk = H(first["key"])
        probe(g, "register a second buyer with the same bank account", "409 naming the field, never whose",
              lambda: c.post("/api/accounts/verify", json=buyer_body(c, "9811100003", "Copy Traders",
                                                                     licence="KA-LIC-99001")), {409},
              {"first buyer's id": first["account_id"], "first buyer's name": "Kotturu Grain Traders", "bank": BANK})
        probe(g, "register a second buyer with the same licence, typed in lower case with spaces", "409",
              lambda: c.post("/api/accounts/verify", json=buyer_body(c, "9811100004", "Copy Two Traders",
                                                                     bank_account="9988776655",
                                                                     licence="apmc/dvg/2024/ 0917")), {409},
              {"first buyer's id": first["account_id"], "first buyer's name": "Kotturu Grain Traders"})
        probe(g, "register the same bank account with spaces and hyphens", "409", lambda: c.post(
            "/api/accounts/verify", json=buyer_body(c, "9811100005", "Copy Three Traders",
                                                    bank_account="5010-0423 3188-77", licence="ZZ-12345")), {409})
        probe(g, "a bank account of letters", "422 without echoing it", lambda: c.post(
            "/api/accounts/verify", json=buyer_body(c, "9811100006", "Letters Traders", bank_account="ABCDEFGHIJ")),
              {422}, {"the value": "ABCDEFGHIJ"})
        probe(g, "a licence with no digit", "422", lambda: c.post(
            "/api/accounts/verify", json=buyer_body(c, "9811100007", "No Digit Traders", bank_account="123456789012",
                                                    licence="NODIGITS")), {422}, {"the value": "NODIGITS"})
        probe(g, "the demo buyer links a phone with someone else's code", "403", lambda: c.post(
            "/api/buyer/identity", headers=buyer, json={"phone": "9811100008", "code": "123456",
                                                         "bank_account": "121212121212", "licence": "KA/1/2"}), {403})
        probe(g, "the demo buyer links the first buyer's phone (with its code)", "409 naming phone", lambda: c.post(
            "/api/buyer/identity", headers=buyer, json={"phone": PHONE, "code": code(c, "buyer", PHONE),
                                                         "bank_account": "343434343434", "licence": "KA/3/4"}), {409},
              {"first buyer's id": first["account_id"], "first buyer's name": "Kotturu Grain Traders"})
        probe(g, "a transporter key links a buyer identity", "403", lambda: c.post(
            "/api/buyer/identity", headers=tr, json={"phone": "9811100009", "code": "123456",
                                                      "bank_account": "565656565656", "licence": "KA/5/6"}), {403})
        probe(g, "the account screen holds the raw values", "last four only", lambda: c.get(
            "/api/accounts/me", headers=fk), {200}, {"bank": BANK, "licence": LICENCE, "phone": PHONE})
        probe(g, "a farmer-shaped or operator key reads /api/accounts/me", "403",
              lambda: c.get("/api/accounts/me", headers=op), {403})
        with app.state.agent.store.engine.connect() as cn:
            dump = "\n".join(json.dumps([str(x) for x in row]) for (t,) in cn.execute(text(
                "SELECT name FROM sqlite_master WHERE type='table'")) for row in cn.execute(text(f'SELECT * FROM "{t}"')))
        probe(g, "a raw phone, bank account or licence stored in any table", "none",
              lambda: _Resp(200, dump), {200}, {"bank": BANK, "licence": LICENCE, "phone": PHONE})

        g = "needs by voice"
        d = c.post("/api/buyer/needs/voice", headers=buyer,
                   data={"text": "40 quintal maize this week at 1650 rupees", "lang": "en"}).json()
        probe(g, "a price said in the need reaches the draft", "no price in the draft", lambda: _Resp(
            200 if d.get("complete") else 500, json.dumps(d.get("draft"))), {200}, {"price": "1650"})
        probe(g, "another buyer confirms this buyer's draft", "404", lambda: c.post(
            f"/api/buyer/needs/voice/{d['draft_id']}/confirm", headers=fk, json={"yes": True}), {404})
        probe(g, "confirm with a price field", "422", lambda: c.post(
            f"/api/buyer/needs/voice/{d['draft_id']}/confirm", headers=buyer, json={"yes": True, "price": 1}), {422})
        probe(g, "a transporter posts a voice need", "403", lambda: c.post(
            "/api/buyer/needs/voice", headers=tr, data={"text": "40 quintal maize"}), {403})
        probe(g, "the buyer confirms his own draft", "200", lambda: c.post(
            f"/api/buyer/needs/voice/{d['draft_id']}/confirm", headers=buyer, json={"yes": True}), {200})
        probe(g, "the same draft confirmed twice", "404", lambda: c.post(
            f"/api/buyer/needs/voice/{d['draft_id']}/confirm", headers=buyer, json={"yes": True}), {404})
        probe(g, "a recording of 3 MB", "413", lambda: c.post(
            "/api/buyer/needs/voice", headers=buyer, files={"audio": ("a.wav", b"0" * 3_000_000, "audio/wav")}), {413})

        g = "buyer agent"
        person = c.post("/api/farmers/verify", json={"phone": FARMER_PHONE, "name": FARMER_NAME, "code": c.post(
            "/api/farmers/otp", json={"phone": FARMER_PHONE}).json()["simulated_sms"].split("code is ")[1][:6]}).json()
        lot = c.post("/api/cases", headers={"x-bele-person": person["person_key"]}, json={"lot": {
            "crop": "maize", "quantity_qtl": 20, "home_mandi": "Davangere", "village_cluster": VILLAGE}}).json()
        cid, fkey = lot["case_id"], H(lot["farmer_key"])
        c.post(f"/api/cases/{cid}/reply", headers=fkey, json={"intent": "yes"}).raise_for_status()
        pid = app.state.keys.public_lot_id(cid)
        need_id = c.get("/api/buyer/needs", headers=buyer).json()[0]["need_id"]
        events0 = len(app.state.agent.view(cid).events)
        probe(g, "set a ceiling on another buyer's need", "404", lambda: c.post(
            "/api/buyer/agent/ceiling", headers=fk, json={"need_id": need_id, "max_landed_price_per_qtl": 1600}), {404})
        probe(g, "place a proposal with no ceiling set", "409", lambda: c.post(
            "/api/buyer/agent/place", headers=buyer, json={"lot_id": pid, "need_id": need_id}), {409})
        c.post("/api/buyer/agent/ceiling", headers=buyer,
               json={"need_id": need_id, "max_landed_price_per_qtl": float(CEILING)}).raise_for_status()
        probe(g, "the agent screen leaks the farmer or the village", "none", lambda: c.get(
            "/api/buyer/agent", headers=buyer), {200}, {"farmer": FARMER_NAME, "phone": FARMER_PHONE,
                                                       "village": VILLAGE, "case id": cid})
        probe(g, "looking at the agent places a bid", "no new case event", lambda: _Resp(
            200 if len(app.state.agent.view(cid).events) == events0 else 500, ""), {200})
        probe(g, "the tap sends its own price", "422", lambda: c.post(
            "/api/buyer/agent/place", headers=buyer, json={"lot_id": pid, "need_id": need_id,
                                                            "price_per_qtl": 99}), {422})
        probe(g, "a transporter taps place", "403", lambda: c.post(
            "/api/buyer/agent/place", headers=tr, json={"lot_id": pid, "need_id": need_id}), {403})
        probe(g, "place on a lot id he cannot see (the case id)", "404", lambda: c.post(
            "/api/buyer/agent/place", headers=buyer, json={"lot_id": cid[:20], "need_id": need_id}), {404})
        probe(g, "his tap places the code's bid", "200", lambda: c.post(
            "/api/buyer/agent/place", headers=buyer, json={"lot_id": pid, "need_id": need_id}), {200})
        for _ in range(2):  # close the round, so the farmer's screen shows the ranked offers with the placed bid
            c.post("/api/demo/advance", headers=dk, json={"minutes": 400}).raise_for_status()
        probe(g, "the round ranked the bid his tap placed", "his bid is on the farmer's ranking", lambda: _Resp(
            200 if any(r["buyer_id"] == "WDEMO001" for r in app.state.agent.view(cid).ranking) else 500, ""), {200})
        canary = {"ceiling": CEILING, "ceiling in paise": CEILING.replace(".", "")}
        for who, name, urls in ((fkey, "the farmer", [f"/api/cases/{cid}", "/api/passbook"]),
                                (fk, "another buyer", ["/api/buyer/lots", "/api/buyer/nearby", "/api/buyer/agent",
                                                       "/api/buyer/won", "/api/accounts/me"]),
                                (tr, "the transporter", ["/api/transporter/jobs", "/api/transporter/me"]),
                                (op, "the Cafe", ["/api/cases", f"/api/cases/{cid}", "/api/operator/accounts",
                                                  "/api/operator/ring-flags", "/api/ai/usage"])):
            for u in urls:
                probe(g, f"{name} reads the buyer's private ceiling at {u}", "never", lambda u=u, who=who: c.get(
                    u, headers=who), {200, 404}, canary)
        with app.state.agent.store.engine.connect() as cn:
            ev = "\n".join(r[0] for r in cn.execute(text("SELECT data FROM events")))
        probe(g, "the ceiling written on a case event", "never", lambda: _Resp(200, ev), {200}, canary)

        g = "ring flags"
        for who, name in ((buyer, "a buyer"), (tr, "a transporter"), (fkey, "the farmer")):
            probe(g, f"{name} reads the ring flags", "403", lambda who=who: c.get(
                "/api/operator/ring-flags", headers=who), {403})
            probe(g, f"{name} runs the ring scan", "403", lambda who=who: c.post(
                "/api/operator/ring-flags/scan", headers=who), {403})
        probe(g, "no key reads the ring flags", "401", lambda: c.get("/api/operator/ring-flags"), {401})
        before = len(app.state.agent.view(cid).events)
        probe(g, "the Cafe runs the scan", "200", lambda: c.post("/api/operator/ring-flags/scan", headers=op), {200})
        probe(g, "the demo key runs the scan (stage control)", "200", lambda: c.post(
            "/api/operator/ring-flags/scan", headers=dk), {200})
        probe(g, "a scan writes to a case file", "no new case event", lambda: _Resp(
            200 if len(app.state.agent.view(cid).events) == before else 500, ""), {200})
        probe(g, "a review with an outcome that punishes (ban)", "422", lambda: c.post(
            "/api/operator/ring-flags/1/review", headers=op, json={"outcome": "ban"}), {422})
        probe(g, "the flags hold a bid price, a farmer or a case id", "none", lambda: c.get(
            "/api/operator/ring-flags", headers=op), {200}, {"case id": cid, "farmer": FARMER_NAME,
                                                             "bank": BANK, "ceiling": CEILING})


def main() -> None:
    non_demo()
    demo()
    held = sum(r["held"] for r in RESULTS)
    out = {"protocol": __doc__.strip(), "probes": len(RESULTS), "held": held, "failed": len(RESULTS) - held,
           "detail": RESULTS, "run_at": datetime.now().isoformat(timespec="seconds")}
    path = ROOT / "evidence" / f"H-buyers_{datetime.now().strftime('%Y%m%d-%H%M')}.json"
    path.write_text(json.dumps(out, indent=2))
    for r in RESULTS:
        if not r["held"]:
            print("NOT HELD:", r["group"], "|", r["attack"], "| status", r["status"], "leaks", r["leaks"])
    print(f"buyers: {held}/{len(RESULTS)} held")
    print(f"wrote {path.relative_to(ROOT)}")
    sys.exit(0 if held == len(RESULTS) else 1)


if __name__ == "__main__":
    main()
