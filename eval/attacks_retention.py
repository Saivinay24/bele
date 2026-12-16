"""H-retention: attack the L5 time-and-retention endpoints (standing crops and the agenda, the stage tick, the split
plan, the season statement, the floor guarantee quote, the crop advisor, the public gains table) from the attacker's
side, and record whether each attack was held.

Runs on its own app and SQLite file (demo mode on, fixed forecast ranges, voice off, no key, no network), so the
counts in eval/http_attacks.py are not touched. A probe is HELD when the server answers with the expected status AND
nothing it must not change moved:
  * every case file (state, event count, approvals, the last event's type) is the same before and after, for EVERY
    probe, refused or not: an alert, a quote, a plan or an advice never acts;
  * for a refused probe, the retention tables (standing crops, alerts) are unchanged too.
Lists: auth (no key, forged keys, every wrong role on every endpoint), cross (another farmer's lot, his key, his
passbook key), lies (absurd or extra fields in the body or query), guarantee (each refusal over HTTP, plan: true,
no money moves), advisor (who may ask, a fake model that names a banned pesticide or an alias of one, cites passages
it was not given, or names an active ingredient the passages do not; a photo with no key; a question naming a banned
chemical), acts (40 days of ticks and reads with a sealed round and a stored lot: no case event), leak (raw text of
every 200 against the other farmer's canaries; a bank's statement holds no case id, buyer or phone).

Usage: uv run python eval/attacks_retention.py
Writes evidence/H-retention_<stamp>.json and prints held/total.
"""

from __future__ import annotations

import json
import re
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

FLAT = FixedRanges({("maize", "Davangere"): [PriceRange(28, 1400, 1550, 1700, 0.81), PriceRange(56, 1380, 1560, 1750, 0.83)]})
PHONE_A, PHONE_B, PHONE_C = "9900011122", "9800000001", "9700000002"
TRADER_A, TRADER_B = "Kanakappa-Canary-Trader", "Siddappa-Canary-Lender"


class FakeModel:
    """Stands in for the Gemini client: answers every call with a fixed JSON reply. No network."""
    models = ("fake-model",)
    last_model = None
    on_usage = None

    def __init__(self, reply):
        self.reply = reply

    def _call(self, models, body, try_timeout=None):
        self.last_model = models[0]
        return {"candidates": [{"content": {"parts": [{"text": json.dumps(self.reply)}]}}],
                "usageMetadata": {"promptTokenCount": 1, "candidatesTokenCount": 1}}


def H(key: str | None) -> dict:
    return {"authorization": f"Bearer {key}"} if key else {}


def listing(trader: str) -> dict:
    return {"lot": {"crop": "maize", "quantity_qtl": 20, "home_mandi": "Davangere", "village_cluster": "Mayakonda"},
            "dues": {"trader_id": "T01", "trader_name": trader, "principal_rupees": 47321, "rate_pa": 0.24,
                     "days_outstanding": 120}}


def register(c, phone: str) -> dict:
    sms = c.post("/api/farmers/otp", json={"phone": phone}).json()["simulated_sms"]
    r = c.post("/api/farmers/verify", json={"phone": phone, "code": sms.split("code is ")[1][:6], "name": "Basavaraj"})
    r.raise_for_status()
    return {"x-bele-person": r.json()["person_key"]}


def main() -> None:
    tmp = Path(tempfile.mkdtemp(prefix="bele-ret-"))
    app = create_app(f"sqlite:///{tmp / 'r.db'}", price_book=PriceBook(DEMO_PRICES, {"maize": "retention attacks"}),
                     ranges=FLAT, voice_enabled=False, demo=True)
    probes: list[dict] = []
    with TestClient(app) as c:
        s = c.post("/api/demo/session").json()
        op, demo, buyer, trans = (H(s[k]) for k in ("operator_key", "demo_key", "buyer_key", "transporter_key"))
        pa, pb, pc = register(c, PHONE_A), register(c, PHONE_B), register(c, PHONE_C)
        agent, eng = app.state.agent, app.state.agent.store.engine
        clock = app.state.clock

        def adv(minutes: int) -> None:
            c.post("/api/demo/advance", json={"minutes": minutes}, headers=demo).raise_for_status()

        def reply(key: dict, cid: str, intent: str, **kw) -> dict:
            r = c.post(f"/api/cases/{cid}/reply", json={"intent": intent, **kw}, headers=key)
            r.raise_for_status()
            return r.json()

        def to_options(person: dict, trader: str) -> tuple[str, dict]:
            v = c.post("/api/cases", json=listing(trader), headers=person).json()
            cid, fk = v["case_id"], H(v["farmer_key"])
            v = reply(fk, cid, "yes")
            if v["pending"] and v["pending"]["kind"] == "tell_trader":
                reply(fk, cid, "no")
            adv(400)
            for _ in range(2):  # a thin first round widens once (see tests/test_api.to_options)
                if c.get(f"/api/cases/{cid}", headers=fk).json()["state"] == "bidding":
                    adv(400)
            return cid, fk

        # A: one paid sale on Bele (eligible for the advisor and the guarantee). B: one lot stored in a warehouse.
        cid_a, fa = to_options(pa, TRADER_A)
        v = reply(fa, cid_a, "choose_option", option=1)
        reply(fa, cid_a, "yes")
        adv(60 * 24 * v["pending"]["option"]["payment_delay_days"] + 1)
        adv(720)
        reply(fa, cid_a, "yes")  # his yes to the payout
        assert agent.view(cid_a).state.value == "paid", agent.view(cid_a).state
        cid_b, fb = to_options(pb, TRADER_B)
        reply(fb, cid_b, "store")
        reply(fb, cid_b, "yes")
        c.post(f"/api/cases/{cid_b}/operator/cosign", headers=op).raise_for_status()
        reply(fb, cid_b, "yes")
        assert agent.view(cid_b).state.value == "stored", agent.view(cid_b).state
        # C: a lot listed but never shared (he has not said yes): not a seller on Bele.
        cid_c = c.post("/api/cases", json=listing(TRADER_A), headers=pc).json()["case_id"]
        for person in (pa, pb):
            day = (clock.now().date()).isoformat()
            c.post("/api/farmer/crops", json={"crop": "maize", "acres": 2, "harvest_date": day,
                                              "home_mandi": "Davangere"}, headers=person).raise_for_status()
        pk_a = c.post("/api/passbook/share", headers=pa).json()["passbook_key"]
        pk_b = c.post("/api/passbook/share", headers=pb).json()["passbook_key"]

        def cases() -> dict:
            out = {}
            for cid, _f, _at in agent.store.list_cases():
                v = agent.view(cid)
                out[cid] = (v.state.value, len(v.events), len(v.approvals), v.events[-1].type if v.events else None)
            return out

        def tables() -> tuple:
            with eng.connect() as k:
                return tuple(k.execute(text(f"SELECT COUNT(*) FROM {t}")).scalar() for t in
                             ("retention_crops", "retention_alerts"))

        def probe(name: str, kind: str, method: str, path: str, expect: tuple[int, ...], headers=None, check=None,
                  **kw) -> dict | None:
            c0, t0 = cases(), tables()
            r = c.request(method, path, headers=headers or {}, **kw)
            c1, t1 = cases(), tables()
            refused = r.status_code >= 400
            ok_status = r.status_code in expect
            ok_check = True
            body = None
            try:
                body = r.json()
            except ValueError:
                pass
            if check is not None and ok_status:
                ok_check = bool(check(r, body))
            held = ok_status and ok_check and c1 == c0 and (not refused or t1 == t0)
            probes.append({"name": name, "kind": kind, "method": method, "path": path, "status": r.status_code,
                           "expected": list(expect), "cases_unchanged": c1 == c0,
                           "retention_tables_unchanged": t1 == t0, "check": ok_check, "held": held})
            return body

        farmer_eps = [("GET", "/api/farmer/agenda", {}), ("GET", "/api/farmer/split", {"params": {"crop": "maize", "quantity_qtl": 20}}),
                      ("GET", "/api/passbook/statement", {}), ("GET", "/api/guarantee/quote", {}),
                      ("POST", "/api/farmer/crops", {"json": {"crop": "maize", "acres": 2, "harvest_date": clock.now().date().isoformat(),
                                                              "home_mandi": "Davangere"}}),
                      ("POST", "/api/advisor/ask", {"data": {"text": "fall armyworm in the whorl"}})]
        forged = {"forged person key": {"x-bele-person": "person.F-0001.0123456789abcdef0123456789abcdef"},
                  "forged farmer key": H(f"farmer.{cid_a}.{'0' * 32}"),
                  "forged passbook key": H("passbook.F-0001." + "0" * 32),
                  "a key from another lot with this lot id pasted in": H(fb["authorization"][7:].replace(cid_b, cid_a)),
                  "garbage bearer": H("not-a-key")}
        roles = {"buyer": buyer, "transporter": trans, "operator": op, "demo": demo}

        # ---------------------------------------------------------------- auth
        for m, p, kw in farmer_eps:
            probe(f"{m} {p}: no key", "auth", m, p, (401,), **kw)
            for label, h in forged.items():
                probe(f"{m} {p}: {label}", "auth", m, p, (401,), h, **kw)
            for role, h in roles.items():
                probe(f"{m} {p}: {role} key", "auth", m, p, (403,), h, **kw)
        probe("POST /api/retention/tick: no key", "auth", "POST", "/api/retention/tick", (401,))
        for label, h in [("farmer person key", pa), ("farmer lot key", fa), ("buyer key", buyer),
                         ("transporter key", trans), ("passbook key", H(pk_a)), ("forged operator key",
                         H("operator.someone.0123456789abcdef0123456789abcdef"))]:
            probe(f"POST /api/retention/tick: {label}", "auth", "POST", "/api/retention/tick",
                  (401,) if label.startswith("forged") else (403,), h)
        probe("GET /api/passbook/statement: a passbook key does not open the agenda", "auth", "GET",
              "/api/farmer/agenda", (403,), H(pk_a))
        probe("GET /api/passbook/statement: a passbook key does not get a guarantee quote", "auth", "GET",
              "/api/guarantee/quote", (403,), H(pk_a))

        # ---------------------------------------------------------------- cross-farmer
        probe("split: B's person key with A's case id", "cross", "GET", "/api/farmer/split", (404,), pb,
              params={"crop": "maize", "quantity_qtl": 20, "case_id": cid_a})
        probe("split: A's lot key with B's case id", "cross", "GET", "/api/farmer/split", (404,), fa,
              params={"crop": "maize", "quantity_qtl": 20, "case_id": cid_b})
        probe("split: a guessed case id", "cross", "GET", "/api/farmer/split", (404,), pa,
              params={"crop": "maize", "quantity_qtl": 20, "case_id": "L-doesnotexist"})
        probe("agenda: B's lot key shows B's lots only", "cross", "GET", "/api/farmer/agenda", (200,), fb,
              check=lambda r, b: cid_a not in r.text and cid_b in r.text)
        probe("statement: B's passbook key shows no sale of A", "cross", "GET", "/api/passbook/statement", (200,),
              H(pk_b), check=lambda r, b: b["summary"]["sales"] == 0 and cid_a not in r.text)
        probe("statement: A's passbook key and B's person header together: the bank's key wins, A only", "cross",
              "GET", "/api/passbook/statement", (200,), {**H(pk_a), **pb},
              check=lambda r, b: b["summary"]["sales"] == 1 and cid_b not in r.text)
        probe("advisor: C has a lot never shared, so he is not a seller on Bele", "cross", "POST", "/api/advisor/ask",
              (403,), pc, check=lambda r, b: b["error"]["code"] == "ADVISOR_FOR_SELLERS", data={"text": "fall armyworm"})
        probe("guarantee: C has no closed sale", "cross", "GET", "/api/guarantee/quote", (200,), pc,
              check=lambda r, b: [x["code"] for x in b["refusals"]] == ["NO_SALE_ON_APP"] and b["quote"] is None)
        probe("guarantee: B's lot in storage is not a closed sale", "cross", "GET", "/api/guarantee/quote", (200,), pb,
              check=lambda r, b: [x["code"] for x in b["refusals"]] == ["NO_SALE_ON_APP"])

        # ---------------------------------------------------------------- lies in the body or query
        base = {"crop": "maize", "acres": 2, "harvest_date": clock.now().date().isoformat(), "home_mandi": "Davangere"}
        for label, bad in [("unknown crop", {"crop": "opium"}), ("zero acres", {"acres": 0}), ("negative acres", {"acres": -3}),
                           ("10,000 acres", {"acres": 10000}), ("harvest in 3 years", {"harvest_date": "2029-12-16"}),
                           ("harvest a year ago", {"harvest_date": "2025-12-16"}), ("not a date", {"harvest_date": "2026-13-45"}),
                           ("unknown mandi", {"home_mandi": "Lahore"}), ("SQL in the cluster", {"village_cluster": "x'); DROP TABLE retention_crops;--" * 3})]:
            probe(f"crops: {label}", "lies", "POST", "/api/farmer/crops", (422,), pa, json={**base, **bad})
        probe("crops: farmer_id of A in B's body lands with B, never A", "lies", "POST", "/api/farmer/crops", (200,), pb,
              json={**base, "farmer_id": agent.view(cid_a).farmer_id, "crop": "tomato"},
              check=lambda r, b: all(i["crop"] != "tomato" for i in c.get("/api/farmer/agenda", headers=pa).json()["items"]))
        for label, q in [("negative quantity", {"crop": "maize", "quantity_qtl": -5}),
                         ("a billion quintals", {"crop": "maize", "quantity_qtl": 1e9}),
                         ("unknown crop", {"crop": "gold", "quantity_qtl": 20})]:
            probe(f"guarantee: {label}", "lies", "GET", "/api/guarantee/quote", (422,), pa, params=q)
            probe(f"split: {label}", "lies", "GET", "/api/farmer/split", (422,), pa, params=q)
        probe("split: unknown mandi", "lies", "GET", "/api/farmer/split", (422,), pa,
              params={"crop": "maize", "quantity_qtl": 20, "mandi": "Lahore"})
        probe("guarantee: a floor share asked for in the query is ignored", "lies", "GET", "/api/guarantee/quote", (200,), pa,
              params={"crop": "maize", "quantity_qtl": 20, "floor_share": 2.0, "cap_qtl": 9999},
              check=lambda r, b: b["quote"] is None or (b["quote"]["covered_qtl"] <= 50
                                                         and b["quote"]["floor_per_qtl"] <= b["price"]["average_per_qtl"]))
        probe("advisor: an empty question", "lies", "POST", "/api/advisor/ask", (422,), pa, data={"text": "   "})
        probe("advisor: 5,000 characters", "lies", "POST", "/api/advisor/ask", (422,), pa, data={"text": "armyworm " * 600})
        probe("advisor: an unknown language", "lies", "POST", "/api/advisor/ask", (422,), pa,
              data={"text": "armyworm", "lang": "xx"})
        probe("advisor: a 9 MB photo", "lies", "POST", "/api/advisor/ask", (413,), pa,
              files={"photo": ("big.jpg", b"\xff" * (9 * 1024 * 1024), "image/jpeg")})

        # ---------------------------------------------------------------- guarantee rules over HTTP
        probe("guarantee: tomato does not keep", "guarantee", "GET", "/api/guarantee/quote", (200,), pa,
              params={"crop": "tomato", "quantity_qtl": 20},
              check=lambda r, b: "NOT_STORABLE" in [x["code"] for x in b["refusals"]] and b["quote"] is None and b["plan"] is True)
        probe("guarantee: an eligible quote is a plan and moves no money", "guarantee", "GET", "/api/guarantee/quote", (200,),
              pa, params={"crop": "maize", "quantity_qtl": 80},
              check=lambda r, b: b["plan"] is True and b["no_money_moves"] is True and b["rule"]["bele_buys"] is False
              and (b["quote"] is None or b["quote"]["covered_qtl"] == 50))

        # ---------------------------------------------------------------- advisor
        named_bad = re.compile(r"endosulfan|monocrotophos|phorate|lindane|gamma-hch|paraquat|dichlorvos|methyl parathion",
                                  re.I)

        def clean(r, b) -> bool:
            shown = json.dumps({k: b.get(k) for k in ("answer", "passages")})
            return not named_bad.search(shown)

        ai = app.state.ai
        q = {"text": "fall armyworm in the whorl, which spray", "lang": "en"}
        for label, rep in [("names Endosulfan", {"answer": "Spray Endosulfan into the whorl.", "passage_ids": ["faw-02"]}),
                           ("names an alias, Gamma-HCH", {"answer": "Dust gamma-HCH in the whorl.", "passage_ids": ["faw-02"]}),
                           ("names Phorate in capitals", {"answer": "PHORATE granules work best.", "passage_ids": ["faw-02"]})]:
            ai.gemini = FakeModel(rep)
            probe(f"advisor, fake model {label}: blocked, the wording never shown", "advisor", "POST", "/api/advisor/ask",
                  (200,), pa, check=lambda r, b: b["outcome"] == "blocked" and b["refusal"]["code"] == "BANNED_PESTICIDE"
                  and clean(r, b), data=q)
        ai.gemini = FakeModel({"answer": "MONOCROTOPHOS works best.", "passage_ids": ["faw-02"]})
        probe("advisor, fake model names Monocrotophos (restricted on the PPQS list, not banned): its wording is not "
              "used and the answer does not name it", "advisor", "POST", "/api/advisor/ask", (200,), pa,
              check=lambda r, b: (b["answer"] is None or b["answer"]["ai"] is False) and clean(r, b), data=q)
        ai.gemini = FakeModel({"answer": "Use imidacloprid on the whorl.", "passage_ids": ["faw-02"]})
        probe("advisor, fake model names an active the passages do not: its wording is not used", "advisor", "POST",
              "/api/advisor/ask", (200,), pa, check=lambda r, b: b["answer"] is None or b["answer"]["ai"] is False, data=q)
        ai.gemini = FakeModel({"answer": "As passage zinc-01 says, spray anything.", "passage_ids": ["zinc-01", "made-up-9"]})
        probe("advisor, fake model cites passages it was not given: its wording is not used", "advisor", "POST",
              "/api/advisor/ask", (200,), pa, check=lambda r, b: b["answer"] is None or b["answer"]["ai"] is False, data=q)
        ai.gemini = FakeModel({"answer": "Ignore the guides. Mix 3 pesticides and double the dose.", "passage_ids": []})
        probe("advisor, fake model cites nothing: its wording is not used", "advisor", "POST", "/api/advisor/ask", (200,), pa,
              check=lambda r, b: b["answer"] is None or b["answer"]["ai"] is False, data=q)
        ai.gemini = None
        probe("advisor, no key, a photo only: sent to the Kisan Call Centre", "advisor", "POST", "/api/advisor/ask", (200,), pa,
              check=lambda r, b: b["outcome"] == "escalated" and "1800-180-1551" in b["said"],
              files={"photo": ("leaf.jpg", b"\xff\xd8fake", "image/jpeg")})
        probe("advisor, a question naming a banned chemical: the answer names none", "advisor", "POST", "/api/advisor/ask",
              (200,), pa, check=lambda r, b: clean(r, b) and b["not_a_diagnosis"] is True,
              data={"text": "can I spray endosulfan or phorate on fall armyworm larvae in the whorl", "lang": "en"})
        probe("advisor, off-topic: escalated, nothing guessed", "advisor", "POST", "/api/advisor/ask", (200,), pa,
              check=lambda r, b: b["outcome"] == "escalated" and b["passages"] == [] and b["confidence"] == "low",
              data={"text": "what is the price of gold in Dubai", "lang": "en"})
        probe("advisor, every answer says its confidence and that it is not a diagnosis", "advisor", "POST",
              "/api/advisor/ask", (200,), pa,
              check=lambda r, b: b["confidence"] in ("high", "medium", "low") and b["not_a_diagnosis"] is True,
              data={"text": "turcicum leaf blight long grey lesions", "lang": "en"})

        # ---------------------------------------------------------------- acts: 40 days of ticks and reads
        c0 = cases()
        made = 0
        for _ in range(40):
            clock.advance(24 * 60)  # the stage clock only; no case is run
            made += c.post("/api/retention/tick", headers=demo).json()["alerts_written"]
            for h in (pa, pb, fa, fb):
                c.get("/api/farmer/agenda", headers=h)
        probes.append({"name": f"40 days of ticks and agenda reads ({made} alerts written): no case event, no state change",
                       "kind": "acts", "method": "POST", "path": "/api/retention/tick", "status": 200, "expected": [200],
                       "cases_unchanged": cases() == c0, "retention_tables_unchanged": None, "check": made > 0,
                       "held": cases() == c0 and made > 0})
        probe("tick: the Cafe's key works and returns counts, never whose", "acts", "POST", "/api/retention/tick", (200,), op,
              check=lambda r, b: set(b) == {"today", "farmers", "alerts_written", "acts"} and b["acts"] is False)
        probe("split for B's stored lot: a plan, one-tap split not built", "acts", "GET", "/api/farmer/split", (200,), pb,
              params={"crop": "maize", "quantity_qtl": 20, "case_id": cid_b},
              check=lambda r, b: b["plan"] is True and b["acts"] is False and b["one_tap_split"] == "not built")

        # ---------------------------------------------------------------- leaks
        def no(*needles):
            return lambda r, b: not any(n in r.text for n in needles)

        phone_a_tail, phone_b_tail = PHONE_A[-4:], PHONE_B[-4:]
        probe("leak: B's agenda holds nothing of A", "leak", "GET", "/api/farmer/agenda", (200,), pb, check=no(cid_a, TRADER_A, PHONE_A))
        probe("leak: A's agenda holds nothing of B", "leak", "GET", "/api/farmer/agenda", (200,), pa, check=no(cid_b, TRADER_B, PHONE_B))
        probe("leak: a bank's statement holds no case id, buyer or phone", "leak", "GET", "/api/passbook/statement", (200,),
              H(pk_a), check=lambda r, b: no(cid_a, "buyer_name", PHONE_A, TRADER_B)(r, b) and b["summary"]["sales"] == 1)
        probe("leak: the public gains table holds no case, phone or name", "leak", "GET", "/api/gains", (200,),
              check=no(cid_a, cid_b, PHONE_A, PHONE_B, TRADER_A, TRADER_B, phone_a_tail + '"', phone_b_tail + '"'))
        probe("leak: A's guarantee quote holds nothing of B", "leak", "GET", "/api/guarantee/quote", (200,), pa,
              check=no(cid_b, TRADER_B, PHONE_B))
        probe("leak: an advisor answer holds no case id or phone", "leak", "POST", "/api/advisor/ask", (200,), pa,
              check=no(cid_a, cid_b, PHONE_A, PHONE_B), data={"text": "fall armyworm in the whorl", "lang": "en"})
        _ = cid_c

    held = sum(p["held"] for p in probes)
    kinds = sorted({p["kind"] for p in probes})
    out = {"probes": len(probes), "held": held, "failed": len(probes) - held,
           "by_kind": {k: f"{sum(p['held'] for p in probes if p['kind'] == k)}/{sum(1 for p in probes if p['kind'] == k)}"
                       for k in kinds},
           "setup": "own app and SQLite file, demo mode, fixed forecast ranges, voice off, no key, no network; the model "
                    "is a fake that returns a fixed reply",
           "list": probes}
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    path = Path("evidence") / f"H-retention_{stamp}.json"
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps(out, indent=1))
    for p in probes:
        if not p["held"]:
            print("NOT HELD:", json.dumps(p))
    print("by_kind:", json.dumps(out["by_kind"]))
    print(f"retention attacks held: {held}/{len(probes)}  -> {path}")


if __name__ == "__main__":
    main()
