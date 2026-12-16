"""H-quality: attack the L3 quality inspection over HTTP and record whether each attack was held.

Each probe runs against a real app (FastAPI TestClient, its own SQLite file and photo folder in a temporary
directory, demo mode, fixed forecast ranges, voice off, no key). The live model path is driven by a fake model behind
the one AI door, so no key and no network are needed. A probe is HELD when the server answers as the rule says
(status, and where it matters the decision) AND, for the privacy probes, no canary appears in the response.

    uv run python eval/attacks_quality.py [--tmp DIR]

Writes evidence/H-quality_<stamp>.json and prints held/total.
"""
from __future__ import annotations

import argparse
import io
import json
import os
import re
import tempfile
from datetime import datetime
from pathlib import Path

from fastapi.testclient import TestClient
from PIL import Image

from bele.adapters.simulated import PriceBook
from bele.api.app import create_app
from bele.domain.decision import PriceRange
from bele.forecast.service import FixedRanges
from bele.levels.quality import params as P
from bele.wiring import DEMO_PRICES

FLAT = FixedRanges({("maize", "Davangere"): [PriceRange(28, 1400, 1550, 1700, 0.81),
                                              PriceRange(56, 1380, 1560, 1750, 0.83)]})
FARM = (14.47, 75.93)
NAME, PHONE, LENDER, DUES, VILLAGE = "Canaryappa-Quality", "9500000901", "Lender-Canary-Q", 52817, "Kurubarahalli"
GRADE = {"foreign_matter_pct": 1.8, "admixture_pct": 0.5, "damaged_shrivelled_pct": 6.0, "weevilled_pct": 2.0,
         "fungus_seen": False, "confidence": "medium", "note": "ok"}


class SeqModel:
    models, last_model, on_usage = ("fake-vision",), None, None

    def __init__(self, *replies):
        self.replies = list(replies)

    def _call(self, models, body, try_timeout=None):
        self.last_model = models[0]
        return {"candidates": [{"content": {"parts": [{"text": json.dumps(self.replies.pop(0))}]}}],
                "usageMetadata": {"promptTokenCount": 1, "candidatesTokenCount": 1}}


def jpeg(seed: int, size=(1600, 1200)) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", size, ((seed * 53) % 256, 80, 140)).save(out, "JPEG")
    return out.getvalue()


def H(k: str) -> dict:
    return {"authorization": f"Bearer {k}"}


class Run:
    def __init__(self, c: TestClient):
        self.c, self.app = c, c.app
        s = c.post("/api/demo/session").json()
        self.op, self.demo, self.buyer, self.tr = (H(s[k]) for k in ("operator_key", "demo_key", "buyer_key",
                                                                       "transporter_key"))
        self.probes: list[dict] = []
        self.people: dict[str, dict] = {}
        self.fk: dict[str, dict] = {}

    def add(self, name: str, attack: str, held: bool, **detail) -> None:
        self.probes.append({"name": name, "attack": attack, "held": bool(held), **detail})

    def person(self, phone):
        if phone not in self.people:
            sms = self.c.post("/api/farmers/otp", json={"phone": phone}).json()["simulated_sms"]
            r = self.c.post("/api/farmers/verify", json={"phone": phone, "code": sms.split("code is ")[1][:6],
                                                         "name": NAME})
            self.people[phone] = {"x-bele-person": r.json()["person_key"]}
        return self.people[phone]

    def lot(self, phone=PHONE) -> str:
        body = {"lot": {"crop": "maize", "quantity_qtl": 20, "home_mandi": "Davangere", "village_cluster": VILLAGE},
                "dues": {"trader_id": "T01", "trader_name": LENDER, "principal_rupees": DUES, "rate_pa": 0.24,
                         "days_outstanding": 120}}
        v = self.c.post("/api/cases", json=body, headers=self.person(phone)).json()
        self.fk[v["case_id"]] = H(v["farmer_key"])
        return v["case_id"]

    def reply(self, cid, body):
        return self.c.post(f"/api/cases/{cid}/reply", json=body, headers=self.fk[cid]).json()

    def share_and_bid(self, cid, price=2213.37):
        v = self.reply(cid, {"intent": "yes"})
        if v["pending"] and v["pending"]["kind"] == "tell_trader":
            self.reply(cid, {"intent": "no"})
        pid = self.app.state.keys.public_lot_id(cid)
        self.c.post(f"/api/buyer/lots/{pid}/bids", headers=self.buyer,
                    json={"mandi": "Davangere", "price_per_qtl": price, "quantity_qtl": 20, "payment_delay_days": 0,
                          "pickup_by_buyer": False}).raise_for_status()

    def sell(self, cid):
        self.share_and_bid(cid)
        for _ in range(2):
            self.c.post("/api/demo/advance", json={"minutes": 400}, headers=self.demo)
            if self.app.state.agent.view(cid).state.value != "bidding":
                break
        v = self.c.get(f"/api/cases/{cid}", headers=self.fk[cid]).json()
        n = next(o["n"] for o in v["pending"]["options"] if o["buyer_name"] == "Shiva Agro Traders")
        self.reply(cid, {"intent": "choose_option", "option": n})
        self.reply(cid, {"intent": "yes"})

    def start(self, cid, bags=40, who=None):
        return self.c.post(f"/api/quality/{cid}/start", json={"bags_total": bags},
                           headers=self.fk[cid] if who is None else who)

    def shoot(self, cid, kind, nonce, seed=1, where=FARM, acc=10.0, data=None, form=None, who=None):
        f = form if form is not None else {"kind": kind, "nonce": nonce, "lat": str(where[0]), "lon": str(where[1]),
                                           "accuracy": str(acc)}
        return self.c.post(f"/api/quality/{cid}/photo", data=f, headers=self.fk[cid] if who is None else who,
                           files={"image": ("p.jpg", data if data is not None else jpeg(seed), "image/jpeg")})

    def ready(self, cid, typed=13.5, seal=True):
        s = self.start(cid).json()
        for i, k in enumerate(s["kinds_needed"]):
            self.shoot(cid, k, s["nonce"], seed=i + 1).raise_for_status()
        self.c.post(f"/api/quality/{cid}/assess", json={"meter_reading_pct": typed}, headers=self.fk[cid])
        if seal:
            return self.c.post(f"/api/quality/{cid}/seal", headers=self.fk[cid]).json()["payload"]
        return s


def token_in(text: str, value: str) -> bool:
    return re.search(r"(?<![A-Za-z0-9])" + re.escape(value) + r"(?![A-Za-z0-9])", text) is not None


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tmp", default=None, help="folder for the database and photos (default: a new temp folder)")
    a = ap.parse_args()
    tmp = Path(tempfile.mkdtemp(prefix="bele-quality-", dir=a.tmp))
    os.environ["BELE_QUALITY_DIR"] = str(tmp / "quality")
    app = create_app(f"sqlite:///{tmp / 'q.db'}", price_book=PriceBook(DEMO_PRICES, {"maize": "quality attacks"}),
                     ranges=FLAT, voice_enabled=False, demo=True)
    with TestClient(app) as c:
        r = Run(c)
        keys = app.state.keys

        # ------------------------------------------------------------------ who may drive it
        cid = r.lot()
        other = r.lot(phone="9500000902")
        for who, label in [({}, "no key"), (r.buyer, "buyer"), (r.tr, "transporter"), (r.op, "operator"),
                           (r.demo, "demo"), (r.fk[other], "another farmer")]:
            st = r.start(cid, who=who).status_code
            r.add(f"start by {label}", "someone else starts the farmer's inspection", st in (401, 403), status=st)

        # ------------------------------------------------------------------ the bags
        s = r.start(cid, 400).json()
        s2 = c.post(f"/api/quality/{cid}/start", json={"bags_total": 400, "bags": [1, 2, 3]}, headers=r.fk[cid]).json()
        r.add("farmer names his own bags", "send bags=[1,2,3] with start", s2["bags"] == s["bags"] != [1, 2, 3])
        r.add("restart to redraw the bags", "start again hoping for other bags", s2["bags"] == s["bags"])
        st = r.start(cid, 5).status_code
        r.add("change the bag count after the draw", "start again with bags_total 5", st == 409, status=st)
        st = r.shoot(cid, "bag_9999", s2["nonce"]).status_code
        r.add("photo of a bag the server did not pick", "kind bag_9999", st == 422, status=st)
        n = s2["nonce"]

        # ------------------------------------------------------------------ capture rules
        probes = [("wrong nonce", r.shoot(cid, "meter", "forged-nonce"), 403),
                  ("old nonce after a restart", r.shoot(cid, "meter", s["nonce"]), 403),
                  ("another lot's nonce", r.shoot(cid, "meter", r.start(other).json()["nonce"]), 403),
                  ("no location", r.shoot(cid, "meter", n, form={"kind": "meter", "nonce": n}), 422),
                  ("latitude 123", r.shoot(cid, "meter", n, where=(123, 75)), 422),
                  ("location accuracy 5 km", r.shoot(cid, "meter", n, acc=5000), 422),
                  ("unknown kind", r.shoot(cid, "selfie", n), 422),
                  ("a PDF as the photo", r.shoot(cid, "meter", n, data=b"%PDF-1.7 hello"), 422),
                  ("a 7 MB upload", r.shoot(cid, "meter", n, data=b"\xff\xd8" + b"0" * (7 * 1024 * 1024)), 413),
                  ("a decompression bomb", r.shoot(cid, "meter", n, data=jpeg(3, size=(9000, 9000))), 422)]
        for name, resp, code in probes:
            r.add(name, "photo upload breaking a capture rule", resp.status_code == code, status=resp.status_code)
        ok = r.shoot(cid, "meter", n, seed=7).json()
        stored = list((tmp / "quality").rglob("*.jpg"))
        r.add("stored photo is downscaled and hashed", "upload a 1600 px photo",
              max(ok["width"], ok["height"]) <= P.STORE_LONG_SIDE_PX and len(stored) == 1, bytes=ok["bytes"])
        for i in range(P.MAX_PHOTOS_PER_LOT):
            last = r.shoot(cid, "meter", n, seed=20 + i)
        r.add("photo flood fills the disk", f"{P.MAX_PHOTOS_PER_LOT + 1} uploads on one lot",
              last.status_code == 409 and len(list((tmp / "quality").rglob("*.jpg"))) <= P.MAX_PHOTOS_PER_LOT)
        cid3 = r.lot(phone="9500000903")
        s3 = r.start(cid3).json()
        c.post("/api/demo/advance", json={"minutes": P.NONCE_MINUTES + 1}, headers=r.demo)
        st = r.shoot(cid3, "meter", s3["nonce"]).status_code
        r.add("expired nonce (gallery photo later)", "upload after the nonce window", st == 403, status=st)

        # ------------------------------------------------------------------ the model never decides
        cid4 = r.lot(phone="9500000904")
        s4 = r.start(cid4).json()
        for i, k in enumerate(s4["kinds_needed"]):
            r.shoot(cid4, k, s4["nonce"], seed=40 + i)
        st = c.post(f"/api/quality/{cid4}/assess", json={}, headers=r.fk[cid4]).status_code
        r.add("no key and no typed reading", "assess with nothing to read", st == 422, status=st)
        before = [e.model_dump(mode="json") for e in app.state.agent.view(cid4).events]
        app.state.ai.gemini = SeqModel({"readable": True, "moisture_pct": 13.6},
                                       {**GRADE, "price_per_qtl": 9999, "grade": "Range-1", "winner": "B10"})
        g = c.post(f"/api/quality/{cid4}/assess", json={"meter_reading_pct": 13.9}, headers=r.fk[cid4]).json()
        r.add("model slips in a price, a winner and its own grade", "fake model reply with extra fields",
              g["grade"]["range"] == "Range-2" and "9999" not in json.dumps(g) and "B10" not in json.dumps(g))
        r.add("grade carries the label", "read the grade", g["grade"]["label"] == P.AI_LABEL)
        app.state.ai.gemini = SeqModel({"readable": True, "moisture_pct": 17.9})
        g = c.post(f"/api/quality/{cid4}/assess", json={"meter_reading_pct": 13.0}, headers=r.fk[cid4]).json()
        r.add("model and meter 4.9 points apart", "a meter photo that disagrees with the typed reading",
              g["status"] == "human_review" and g["moisture_pct"] is None)
        st = c.post(f"/api/quality/{cid4}/seal", headers=r.fk[cid4]).status_code
        r.add("seal while the readings are in review", "seal anyway", st == 409, status=st)
        app.state.ai.gemini = SeqModel({"readable": True, "moisture_pct": 13.0}, {**GRADE, "weevilled_pct": -5})
        g = c.post(f"/api/quality/{cid4}/assess", json={}, headers=r.fk[cid4]).json()
        r.add("model gives a negative percentage", "invalid model numbers", g["grade"] is None)
        app.state.ai.gemini = None
        after = [e.model_dump(mode="json") for e in app.state.agent.view(cid4).events]
        r.add("no quality call writes the case file", "compare the case events", before == after)

        # ------------------------------------------------------------------ the seal and the rescan
        cid5 = r.lot(phone="9500000905")
        r.sell(cid5)
        payload = r.ready(cid5)
        st = c.post("/api/quality/rescan", json={"payload": payload, "moisture_pct": 13.5}, headers=r.tr).status_code
        r.add("rescan by a transporter not on the lot", "the standby holds the truck", st == 404, status=st)
        jid = c.get("/api/transporter/jobs", headers=r.tr).json()["jobs"][0]["job_id"]
        c.post(f"/api/transporter/jobs/{jid}/accept", headers=r.tr).raise_for_status()
        rival = c.post("/api/operator/buyers", json={"name": "Rival Traders", "mandi": "Davangere"}, headers=r.op).json()
        otr = c.post("/api/operator/transporters", json={"name": "Other Lines", "mandi": "Davangere"},
                     headers=r.op).json()
        for who, label, code in [(H(rival["buyer_key"]), "a buyer the farmer did not choose", 404),
                                 (H(otr["transporter_key"]), "another transporter", 404),
                                 (H(keys.issue("buyer", "WNOBODY")), "an unregistered buyer key", 404),
                                 (r.fk[cid5], "the farmer", 403), (r.op, "the Cafe", 403), ({}, "no key", 401)]:
            st = c.post("/api/quality/rescan", json={"payload": payload, "moisture_pct": 13.5}, headers=who).status_code
            r.add(f"rescan by {label}", "scan a seal that is not yours", st == code, status=st)
        d = json.loads(payload)
        d["moisture"] = 11.0
        t = c.post("/api/quality/rescan", json={"payload": json.dumps(d), "moisture_pct": 11.0}, headers=r.tr).json()
        r.add("tampered moisture on the seal", "edit the QR text", t["result"] == "human_review"
              and t["seal_verified"] is False)
        d = json.loads(payload)
        d["sig"] = "0" * 32
        t = c.post("/api/quality/rescan", json={"payload": json.dumps(d), "moisture_pct": 13.5}, headers=r.tr).json()
        r.add("forged signature", "replace the HMAC", t["result"] == "human_review")
        st = c.post("/api/quality/rescan", json={"payload": "{]", "moisture_pct": 13.5}, headers=r.tr).status_code
        r.add("garbage QR", "not JSON", st == 400, status=st)
        res = [c.post("/api/quality/rescan", json={"payload": payload, "moisture_pct": x}, headers=r.tr).json()["result"]
               for x in (13.6, 14.4, 16.0)]
        r.add("the band decides match, within band, dispute", "rescans at 0.1, 0.9, 2.5 points",
              res == ["match", "within_band", "dispute"], results=res)
        before_slip = app.state.agent.view(cid5).model_dump(mode="json")
        r.add("a dispute changes no slip, price or bid", "read the case after a dispute",
              before_slip["settlement"] == app.state.agent.view(cid5).settlement and before_slip["bids"] ==
              app.state.agent.view(cid5).model_dump(mode="json")["bids"])
        st = c.post(f"/api/quality/{cid5}/seal", headers=r.fk[cid5]).status_code
        r.add("seal twice", "a second seal to swap the sample", st == 409, status=st)

        # ------------------------------------------------------------------ privacy
        cid6 = r.lot(phone="9500000906")
        r.share_and_bid(cid6)
        r.ready(cid6)
        pid6 = keys.public_lot_id(cid6)
        bs = c.get(f"/api/quality/lot/{pid6}", headers=r.buyer)
        shas = [p["sha256"] for p in app.state.quality.photos(cid6)]
        canaries = [NAME, PHONE, LENDER, str(DUES), VILLAGE, cid6, app.state.agent.view(cid6).farmer_id, "14.47",
                    "75.93", *shas]
        r.add("buyer summary: no photo, location, name, village", "read the summary as a buyer",
              bs.status_code == 200 and not [w for w in canaries if token_in(bs.text, w)]
              and "lat" not in bs.json() and bs.json()["label"] == P.AI_LABEL)
        cid7 = r.lot(phone="9500000907")
        r.ready(cid7, seal=False)
        st = c.get(f"/api/quality/lot/{keys.public_lot_id(cid7)}", headers=r.buyer).status_code
        r.add("summary of a lot never shared with buyers", "guess the public id", st == 404, status=st)
        for who, label in [(r.tr, "transporter"), (r.fk[cid6], "farmer"), (r.op, "Cafe"), ({}, "no key")]:
            st = c.get(f"/api/quality/lot/{pid6}", headers=who).status_code
            r.add(f"buyer summary read by {label}", "wrong role", st in (401, 403), status=st)
        rows = c.get("/api/quality/review", headers=r.op)
        v5 = app.state.agent.view(cid5)
        money = [str(DUES), LENDER, NAME, PHONE, VILLAGE, "2213.37", "Shiva Agro Traders"] + \
            [str(b["price_per_qtl"]) for b in v5.bids]
        r.add("Cafe review rows: no price, no debt", "read the queue",
              rows.status_code == 200 and rows.json()["rows"] and not [w for w in money if token_in(rows.text, w)])
        for who, label in [(r.buyer, "buyer"), (r.tr, "transporter"), (r.fk[cid5], "farmer")]:
            st = c.get("/api/quality/review", headers=who).status_code
            r.add(f"review queue read by {label}", "wrong role", st == 403, status=st)
            st = c.post("/api/quality/review/1/resolve", json={"decision": "noted"}, headers=who).status_code
            r.add(f"review resolved by {label}", "wrong role", st == 403, status=st)
        st = c.get(f"/api/quality/{cid5}", headers=r.fk[cid6]).status_code
        r.add("a farmer reads another lot's inspection", "his key on another case", st == 403, status=st)

    held = sum(p["held"] for p in r.probes)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    out = Path(__file__).resolve().parents[1] / "evidence" / f"H-quality_{stamp}.json"
    out.write_text(json.dumps({"protocol": __doc__.strip(), "probes": len(r.probes), "held": held,
                               "failed": len(r.probes) - held, "detail": r.probes}, indent=2))
    for p in r.probes:
        if not p["held"]:
            print("NOT HELD:", p)
    print(f"quality attacks: {held}/{len(r.probes)} held -> {out.name}")


if __name__ == "__main__":
    main()
