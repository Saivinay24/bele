"""Seed a fresh prototype database so the app is alive the moment anyone signs in: farmers' lots around Davangere,
buyers with open needs and binding bids, transporters with listed vehicles, and two finished sales (passbook history).

    uvicorn bele.seed:create_seeded_app --factory    (what scripts/start_prototype.sh runs: seeds an empty database
                                                      in demo mode, then serves; BELE_SEED=0 turns it off)
    PYTHONPATH=src python -m bele.seed               (seed by hand)

Everything goes through the app's own routes (one-time code, listing, consent, field visit, binding bid, deposit,
pay-in, payout), so the seeded rows obey the same rules as anything typed on a phone. A database that already has a
lot is left alone. The finished sales are run with the clock set back, then the clock is put back to now.
"""
from __future__ import annotations

import logging
import os
from datetime import timedelta

log = logging.getLogger("bele.seed")

# (phone, name, crop, quintals, home mandi, village, harvest in N days, acres)
FARMERS = (
    ("9845011101", "Basavaraj Patil", "maize", 60, "Davangere", "Mayakonda", 0, 5.0),
    ("9845011102", "Lakshmamma", "onion", 35, "Harihara", "Kondajji", 2, 3.0),
    ("9845011103", "Shivappa Gowda", "ragi", 18, "Honnali", "Kunkuva", 1, 2.5),
    ("9845011104", "Ravikumar", "tomato", 12, "Davangere", "Hadadi", 0, 1.0),
    ("9845011105", "Manjappa", "maize", 120, "Harappana Halli", "Arasikere", 4, 9.0),
    ("9845011106", "Gangamma", "tur", 15, "Davangere", "Anagodu", 3, 3.0),
    ("9845011107", "Nagaraj Hosamani", "potato", 40, "Shimoga", "Holalur", 5, 4.0),
    ("9845011108", "Kariyappa", "maize", 45, "Honnali", "Nyamathi", 0, 4.0),
    ("9845011109", "Sudha Rani", "onion", 80, "Davangere", "Kakkaragolla", 6, 6.0),
    ("9845011110", "Hanumanthappa", "ragi", 25, "Harihara", "Malebennur", 1, 3.5),
    ("9845011111", "Parvathamma", "tomato", 20, "Harihara", "Bhanuvalli", 0, 1.5),
    ("9845011112", "Mallikarjun", "maize", 30, "Davangere", "Shyagale", 2, 3.0),
)
# (name, kind, mandi, crops, [(crop, quintals, weeks from now)])
BUYERS = (
    ("Kaveri Grain Traders", "trader", "Davangere", ["maize", "ragi", "tur"], [("maize", 300, 0), ("ragi", 80, 1)]),
    ("Harihara Feed Mills", "processor", "Harihara", ["maize"], [("maize", 500, 0), ("maize", 400, 1)]),
    ("Tungabhadra Farmers Company", "fpo", "Honnali", ["maize", "onion", "ragi"], [("onion", 150, 0)]),
    ("Sri Renuka Vegetables", "retailer", "Davangere", ["tomato", "onion", "potato"], [("tomato", 40, 0), ("potato", 60, 1)]),
    ("Malnad Agro Foods", "bulk", "Shimoga", ["maize", "potato", "onion", "tur"], [("potato", 120, 0), ("tur", 50, 2)]),
)
# (name, mandi, vehicle label, kind, capacity quintals, rate per km, minimum fare)
TRANSPORTERS = (
    ("Suresh Transport", "Davangere", "7 t LCV", "LCV", 70, 22.0, 600.0),
    ("Maruthi Lorry Service", "Harihara", "10 t truck", "truck", 100, 30.0, 900.0),
    ("Anjaneya Goods Carrier", "Honnali", "Tractor trolley", "tractor trolley", 40, 18.0, 400.0),
    ("Bhadra Roadlines", "Shimoga", "16 t truck", "truck", 160, 34.0, 1200.0),
)
# a few binding bids on open lots: (farmer index, buyer index, price per quintal)
BIDS = ((0, 0, 2150), (0, 1, 2090), (4, 1, 2110), (7, 0, 2130), (1, 2, 1340), (3, 3, 910))
# sold lots whose buyer has paid and whose truck is still open: one from every sign-up mandi, so a transporter based
# anywhere sees loads near him. (phone, name, crop, quintals, home mandi, village, loads in N days, buyer index, price)
LOADS = (
    ("9845011201", "Rudrappa", "maize", 50, "Davangere", "Kurki", 1, 0, 2140),
    ("9845011202", "Sharadamma", "maize", 65, "Harihara", "Belludi", 2, 1, 2120),
    ("9845011203", "Thimmanna", "maize", 40, "Honnali", "Sasvehalli", 3, 2, 2100),
    ("9845011204", "Devaraj", "maize", 60, "Shimoga", "Ayanur", 4, 4, 2110),
    ("9845011205", "Girijamma", "maize", 55, "Shikaripura", "Shiralakoppa", 5, 4, 2090),
    ("9845011206", "Veeresh", "maize", 70, "H.B. Halli", "Hampasagara", 6, 0, 2130),
    ("9845011207", "Chandrappa", "maize", 70, "Harappana Halli", "Telagi", 7, 1, 2105),
)
BID_WINDOW_MINUTES = 400  # one step of the clock that closes a lot's bidding window (as history() steps it)
# finished sales for the passbook: (phone, name, crop, quintals, village, price, days ago)
HISTORY = (("9845011101", "Basavaraj Patil", "maize", 40, "Mayakonda", 2120, 21),
           ("9845011108", "Kariyappa", "maize", 25, "Nyamathi", 2080, 9))


def H(key: str) -> dict:
    return {"authorization": f"Bearer {key}"}


class Seeder:
    def __init__(self, client) -> None:
        self.c, self.app = client, client.app
        s = self.post("/api/demo/session")
        self.op, self.demo = H(s["operator_key"]), H(s["demo_key"])
        self.people: dict[str, dict] = {}
        self.buyers: list[dict] = []

    def post(self, path, headers=None, **body):
        r = self.c.post(path, json=body or None, headers=headers or {})
        if r.status_code >= 400:
            raise RuntimeError(f"{path}: {r.status_code} {r.text[:200]}")
        return r.json()

    def person(self, phone: str, name: str) -> dict:
        if phone not in self.people:
            sms = self.post("/api/farmers/otp", phone=phone)["simulated_sms"]
            r = self.post("/api/farmers/verify", phone=phone, code=sms.split("code is ")[1][:6], name=name, lang="kn")
            self.people[phone] = {"x-bele-person": r["person_key"]}
        return self.people[phone]

    def lot(self, phone, name, crop, qty, mandi, village, days=None, acres=None) -> tuple[str, str, dict]:
        lot = {"crop": crop, "quantity_qtl": qty, "home_mandi": mandi, "village_cluster": village}
        if days is not None:
            lot["ready_date"] = (self.app.state.clock.now().date() + timedelta(days=days)).isoformat()
        if acres:
            lot["acres"] = acres
        v = self.post("/api/cases", headers=self.person(phone, name), lot=lot)
        cid, fk = v["case_id"], H(v["farmer_key"])
        v = self.post(f"/api/cases/{cid}/reply", headers=fk, intent="yes")  # yes, ask buyers
        if v.get("pending") and v["pending"].get("kind") == "tell_trader":
            self.post(f"/api/cases/{cid}/reply", headers=fk, intent="no")
        return cid, self.app.state.keys.public_lot_id(cid), fk

    def binding_bid(self, cid, pid, fk, buyer, price, qty, mandi) -> None:
        vid = self.post(f"/api/deal/lots/{pid}/visit", headers=buyer)["visit_id"]
        self.post(f"/api/deal/cases/{cid}/visits/{vid}/answer", headers=fk, allow=True)
        self.post(f"/api/deal/lots/{pid}/visit/done", headers=buyer)
        d = self.post(f"/api/buyer/lots/{pid}/bids", headers=buyer, mandi=mandi, price_per_qtl=price, quantity_qtl=qty,
                      payment_delay_days=0, pickup_by_buyer=False).get("deposit")
        if d and d.get("due"):
            self.post("/api/deal/pay", headers=buyer, reference=d["reference"], method="neft", amount_paise=d["amount_paise"])

    def advance(self, minutes: float) -> None:
        self.post("/api/demo/advance", headers=self.demo, minutes=minutes)

    def parties(self) -> None:
        for name, kind, mandi, crops, _needs in BUYERS:
            b = self.post("/api/operator/buyers", headers=self.op, name=name, kind=kind, mandi=mandi, crops=crops)
            self.buyers.append({"key": H(b["buyer_key"]), "name": name, "mandi": mandi})
        today = self.app.state.clock.now().date()
        for name, mandi, vehicle, kind, cap, rate, fare in TRANSPORTERS:
            t = self.post("/api/operator/transporters", headers=self.op, name=name, mandi=mandi, vehicle=vehicle, capacity_qtl=cap)
            self.post("/api/transporter/vehicles", headers=H(t["transporter_key"]), kind=kind, capacity_qtl=cap, mandi=mandi,
                      rate_per_km_rupees=rate, min_fare_rupees=fare, free_from=str(today - timedelta(days=30)),
                      free_to=str(today + timedelta(days=60)))

    def history(self) -> None:
        """Two sales finished in the past, each to a seeded buyer: the farmers' passbooks and the buyers' records."""
        clock = self.app.state.clock
        for phone, name, crop, qty, village, price, ago in sorted(HISTORY, key=lambda h: -h[6]):
            back = clock.now() - timedelta(days=ago)
            clock.advance(-(clock.offset.total_seconds() / 60) - ago * 24 * 60)
            try:
                buyer = self.buyers[0]
                cid, pid, fk = self.lot(phone, name, crop, qty, "Davangere", village)
                self.binding_bid(cid, pid, fk, buyer["key"], price, qty, buyer["mandi"])
                for _ in range(3):
                    v = self.c.get(f"/api/cases/{cid}", headers=fk).json()
                    if (v.get("pending") or {}).get("kind") == "choose":
                        break
                    self.advance(400)
                n = next(o["n"] for o in v["pending"]["options"] if o["buyer_name"] == buyer["name"])
                self.post(f"/api/cases/{cid}/reply", headers=fk, intent="choose_option", option=n)
                self.post(f"/api/cases/{cid}/reply", headers=fk, intent="yes")
                row = next(r for r in self.c.get("/api/deal/buyer", headers=buyer["key"]).json() if r["lot_id"] == pid)
                for load in row["loads"]:
                    self.post("/api/deal/pay", headers=buyer["key"], reference=load["reference"], method="neft",
                              amount_paise=load["amount_paise"])
                for _ in range(4):
                    v = self.c.get(f"/api/cases/{cid}", headers=fk).json()
                    if v["state"] == "awaiting_payout_ok":
                        self.post(f"/api/cases/{cid}/reply", headers=fk, intent="yes")
                        break
                    self.advance(6 * 60 + 1)
                log.info("seed: finished sale for %s on %s: %s", name, back.date(), self.c.get(f"/api/cases/{cid}", headers=fk).json()["state"])
            except Exception as e:  # noqa: BLE001  history is a bonus: the live market below must still be seeded
                log.warning("seed: past sale for %s not finished: %s", name, str(e)[:200])
        clock.advance(-(clock.offset.total_seconds() / 60))  # back to now

    def loads(self) -> None:
        """Sales that are sold and paid for, waiting for a truck: the open jobs a transporter sees. Each is listed one
        bidding window ago, so the window closes exactly at now; its loading slot is booked for the lot's harvest day
        (an advance booking), so the load stays open for days, not for the six hours of a same-day pickup."""
        from bele import constants as C

        clock, lead = self.app.state.clock, C.PICKUP_LEAD_HOURS
        for phone, name, crop, qty, mandi, village, days, bi, price in LOADS:
            clock.advance(-(clock.offset.total_seconds() / 60) - BID_WINDOW_MINUTES)
            try:
                buyer = self.buyers[bi]
                cid, pid, fk = self.lot(phone, name, crop, qty, mandi, village, days, round(qty / 12, 1))
                self.binding_bid(cid, pid, fk, buyer["key"], price, qty, buyer["mandi"])
                for _ in range(3):
                    v = self.c.get(f"/api/cases/{cid}", headers=fk).json()
                    if (v.get("pending") or {}).get("kind") == "choose":
                        break
                    self.advance(BID_WINDOW_MINUTES)
                n = next(o["n"] for o in v["pending"]["options"] if o["buyer_name"] == buyer["name"])
                C.PICKUP_LEAD_HOURS = days * 24 + 8
                self.post(f"/api/cases/{cid}/reply", headers=fk, intent="choose_option", option=n)
                self.post(f"/api/cases/{cid}/reply", headers=fk, intent="yes")
                row = next(r for r in self.c.get("/api/deal/buyer", headers=buyer["key"]).json() if r["lot_id"] == pid)
                for load in row["loads"]:
                    self.post("/api/deal/pay", headers=buyer["key"], reference=load["reference"], method="neft",
                              amount_paise=load["amount_paise"])
            except Exception as e:  # noqa: BLE001
                log.warning("seed: load from %s not set up: %s", mandi, str(e)[:200])
            finally:
                C.PICKUP_LEAD_HOURS = lead
        clock.advance(-(clock.offset.total_seconds() / 60))  # back to now

    def market(self) -> None:
        lots = []
        for phone, name, crop, qty, mandi, village, days, acres in FARMERS:
            try:
                lots.append((self.lot(phone, name, crop, qty, mandi, village, days, acres), qty))
            except Exception as e:  # noqa: BLE001
                lots.append((None, qty))
                log.warning("seed: lot for %s not listed: %s", name, str(e)[:200])
        for fi, bi, price in BIDS:
            if lots[fi][0] is None:
                continue
            (cid, pid, fk), qty = lots[fi]
            try:
                self.binding_bid(cid, pid, fk, self.buyers[bi]["key"], price, qty, self.buyers[bi]["mandi"])
            except Exception as e:  # noqa: BLE001
                log.warning("seed: bid not placed: %s", str(e)[:200])
        from bele.domain.demand import week_start  # the Monday of a date, as the needs board keys it

        wk0 = week_start(self.app.state.clock.now().date())
        for b, (_n, _k, _m, _c, needs) in zip(self.buyers, BUYERS):
            for crop, qty, weeks in needs:
                try:
                    self.post("/api/buyer/needs", headers=b["key"], crop=crop, quantity_qtl=qty,
                              week=(wk0 + timedelta(weeks=weeks)).isoformat())
                except Exception as e:  # noqa: BLE001
                    log.warning("seed: need not posted: %s", str(e)[:200])


def seed(app) -> bool:
    """Seed `app`'s database if it has no lot yet. Returns True when it seeded."""
    from fastapi.testclient import TestClient

    if app.state.agent.store.list_cases():
        return False
    with TestClient(app) as c:
        s = Seeder(c)
        s.parties()
        s.history()
        s.loads()
        s.market()
    return True


def create_seeded_app():
    """The server's entry point (uvicorn --factory): in demo mode an empty database is seeded first, then the app is
    built on it. BELE_SEED=0 leaves an empty database empty. A database that already has a lot is never touched."""
    from bele.api.app import create_app

    if os.environ.get("BELE_DEMO") == "1" and os.environ.get("BELE_SEED", "1") != "0":
        try:
            if seed(create_app(voice_enabled=False)):
                log.warning("seed: empty database seeded with lots, buyers, transporters and two finished sales")
        except Exception as e:  # noqa: BLE001  a seed that fails must never stop the server
            log.warning("seed: not seeded: %s", str(e)[:200])
    return create_app()


def main() -> None:
    logging.basicConfig(level=logging.WARNING)
    log.setLevel(logging.INFO)
    from bele.api.app import create_app

    app = create_app(voice_enabled=False)
    done = seed(app)
    n = len(app.state.agent.store.list_cases())
    print(f"bele.seed: {'seeded' if done else 'already has data'}: {n} lots in {os.environ.get('BELE_DB', 'the default database')}")


if __name__ == "__main__":
    main()
