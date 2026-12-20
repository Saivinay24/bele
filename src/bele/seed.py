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

from bele.geo import MANDIS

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
    # two more from every sign-up mandi, loading later in the judging window, so several transporters who sign up
    # the same day each find a load near them instead of racing for one
    ("9845011208", "Siddappa", "maize", 45, "Davangere", "Kurki", 5, 1, 2125),
    ("9845011209", "Nagamma", "maize", 60, "Davangere", "Kurki", 10, 0, 2135),
    ("9845011210", "Prakash", "maize", 55, "Harihara", "Belludi", 6, 0, 2115),
    ("9845011211", "Savitha", "maize", 40, "Harihara", "Belludi", 11, 1, 2120),
    ("9845011212", "Eshwarappa", "maize", 50, "Honnali", "Sasvehalli", 7, 2, 2095),
    ("9845011213", "Kamalamma", "maize", 65, "Honnali", "Sasvehalli", 12, 0, 2105),
    ("9845011214", "Lokesh", "maize", 45, "Shimoga", "Ayanur", 8, 4, 2100),
    ("9845011215", "Rathnamma", "maize", 55, "Shimoga", "Ayanur", 13, 1, 2110),
    ("9845011216", "Basavanagouda", "maize", 60, "Shikaripura", "Shiralakoppa", 9, 4, 2095),
    ("9845011217", "Jayamma", "maize", 50, "Shikaripura", "Shiralakoppa", 14, 0, 2100),
    ("9845011218", "Mahesh", "maize", 65, "H.B. Halli", "Hampasagara", 10, 1, 2125),
    ("9845011219", "Gowramma", "maize", 45, "H.B. Halli", "Hampasagara", 14, 0, 2130),
    ("9845011220", "Shankrappa", "maize", 55, "Harappana Halli", "Telagi", 11, 0, 2110),
    ("9845011221", "Yashodamma", "maize", 60, "Harappana Halli", "Telagi", 13, 1, 2100),
)
MARKET_ROUND_MINUTES = 21 * 24 * 60
"""[ours] The seeded farmers' open lots keep their sealed round open for three weeks, so a buyer who signs up any day of
the judging, the finale included, finds lots he can still visit and bid on. A lot a person lists himself closes after
BELE_BID_ROUND_MINUTES (one minute in the prototype)."""
SEED_MAIZE_LEVEL = 2100.0
"""[ours] The maize figures typed below were written around Rs 2,100 a quintal. With live prices on, each is kept at
the same ratio to today's highest reference price in the cluster (2,150 becomes reference x 2150/2100), so a seeded bid sits
beside the simulated buyers' bids and the prices screen instead of far under them."""
MUST_WIN = 1.05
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

    def price(self, crop: str, mandi: str, typed: float, must_win: bool = False) -> float:
        """A seeded price: as typed, or for maize with live prices on, the same ratio to today's reference. `must_win`
        (the finished sales and the waiting loads, whose story needs this buyer chosen): never under reference x
        MUST_WIN, since a simulated buyer can bid a few per cent over his mandi's price."""
        from bele.forecast import live

        book = self.app.state.agent.sys.network.prices
        # the highest cluster reference: the simulated buyers bid around their own mandi's price, and the seeded
        # buyers' figures were typed to sit a little above all of them
        ref = max((book.reference(crop, m) or 0.0 for m in MANDIS), default=0.0) if crop == "maize" and live.enabled() else None
        if not ref:
            return typed
        return float(round(ref * max(typed / SEED_MAIZE_LEVEL, MUST_WIN if must_win else 0.0) / 5) * 5)

    def round_minutes(self, minutes: float | None) -> None:
        a = self.app.state.agent
        a.bid_round_minutes = minutes
        if minutes is None:  # the stepped sales also keep the simulated buyers' own pay-in days and the 6 hour lead
            a.sim_payin_seconds = None
            a.pickup_lead_minutes = None
            a.payin_grace_minutes = None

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
            self.buyers.append({"key": H(b["buyer_key"]), "name": name, "mandi": mandi, "id": b.get("buyer_id")})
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
                self.binding_bid(cid, pid, fk, buyer["key"], self.price(crop, buyer["mandi"], price, must_win=True), qty, buyer["mandi"])
                for _ in range(3):
                    v = self.c.get(f"/api/cases/{cid}", headers=fk).json()
                    if (v.get("pending") or {}).get("kind") == "choose":
                        break
                    self.advance(400)
                n = next(o["n"] for o in v["pending"]["options"] if o["buyer_name"] == buyer["name"])
                self.post(f"/api/cases/{cid}/reply", headers=fk, intent="choose_option", option=n)
                self.post(f"/api/cases/{cid}/reply", headers=fk, intent="yes")
                self.weigh(cid, pid, fk, buyer["key"])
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

    def weigh(self, cid: str, pid: str, fk: dict, bk: dict) -> None:
        """Weigh first (BELE_WEIGH_FIRST=1): a past sale goes through harvest day like a live one. The buyer and the
        farmer tap here, and both type the net weight on the simulated slip. Nothing happens with the switch off."""
        v = self.c.get(f"/api/cases/{cid}", headers=fk).json()
        if (v.get("pending") or {}).get("kind") != "weigh":
            return
        self.post(f"/api/buyer/lots/{pid}/weigh/here", headers=bk)
        self.post(f"/api/cases/{cid}/reply", headers=fk, intent="here")
        net = self.c.get(f"/api/cases/{cid}", headers=fk).json()["pending"]["slip"]["net_qtl"]
        self.post(f"/api/cases/{cid}/reply", headers=fk, intent="weight", net_qtl=net)
        self.post(f"/api/buyer/lots/{pid}/weigh/weight", headers=bk, net_qtl=net)

    def loads(self) -> None:
        """Sales that are sold and paid for, waiting for a truck: the open jobs a transporter sees. Each is listed one
        bidding window ago, so the window closes exactly at now; its loading slot is booked for the lot's harvest day
        (an advance booking), so the load stays open for days, not for the six hours of a same-day pickup."""
        from bele import constants as C

        clock, lead = self.app.state.clock, C.PICKUP_LEAD_HOURS
        # these are lorries booked ahead for a harvest day. Weigh first books its lorry only after the weighbridge (the
        # booking at harvest scheduling is not built yet: docs/GAPS), so the open jobs a transporter sees are seeded
        # on the pay-first path and say so on their case file
        agent = self.app.state.agent
        wf, agent.weigh_first = getattr(agent, "weigh_first", False), False
        try:
            self._loads(clock, lead)
        finally:
            agent.weigh_first = wf

    def _loads(self, clock, lead) -> None:
        from bele import constants as C

        for phone, name, crop, qty, mandi, village, days, bi, price in LOADS:
            clock.advance(-(clock.offset.total_seconds() / 60) - BID_WINDOW_MINUTES)
            try:
                buyer = self.buyers[bi]
                cid, pid, fk = self.lot(phone, name, crop, qty, mandi, village, days, round(qty / 12, 1))
                self.binding_bid(cid, pid, fk, buyer["key"], self.price(crop, buyer["mandi"], price, must_win=True), qty, buyer["mandi"])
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
                crop = FARMERS[fi][2]
                self.binding_bid(cid, pid, fk, self.buyers[bi]["key"], self.price(crop, self.buyers[bi]["mandi"], price),
                                 qty, self.buyers[bi]["mandi"])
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
        app.state.agent.seeding = True  # the sample buyers' bids must not move a round's close as a person's would
        s.parties()
        s.round_minutes(None)  # the finished sales and the waiting loads are stepped with the engine's own 4 hour round
        s.history()
        s.loads()
        s.round_minutes(MARKET_ROUND_MINUTES)
        s.market()
    # the sample farmers, by id: in the prototype a field visit asked of one of them is allowed by the prototype itself
    # (levels/deal ask_visit), since nobody holds that farmer's phone
    import json

    from bele.repos.store import ServerStore

    st = ServerStore(app.state.agent.store.engine)
    st.put("seed_farmers", json.dumps(sorted({f for _cid, f, _at in app.state.agent.store.list_cases()})))
    st.put("seed_buyers", json.dumps(sorted(b["id"] for b in s.buyers if b.get("id"))))
    return True


def create_seeded_app():
    """The server's entry point (uvicorn --factory): in demo mode an empty database is seeded first, then the app is
    built on it. BELE_SEED=0 leaves an empty database empty. A database that already has a lot is never touched."""
    from bele.api.app import DATA, ROOT, create_app, load_dotenv
    from bele.forecast import live

    load_dotenv(ROOT / ".env")  # before the first price call, so a key kept in .env is the one used

    if os.environ.get("BELE_DEMO") == "1":
        # the prototype's defaults; each can be set otherwise in the environment (0 turns live prices off)
        # round 5: a first-time visitor's own sale runs listing to money in about two minutes. The sealed round
        # is 30 seconds (the first simulated bid shows after about 5), a simulated buyer pays 15 seconds after the
        # farmer's yes, the truck loads 30 seconds after it is booked
        os.environ.setdefault("BELE_BID_ROUND_MINUTES", "0.5")
        os.environ.setdefault("BELE_SIM_PAYIN_SECONDS", "15")
        os.environ.setdefault("BELE_PICKUP_LEAD_MINUTES", "0.5")
        os.environ.setdefault("BELE_PAYIN_GRACE_MINUTES", "15")
        # weigh first (20 Dec 2026): the buyer bids a rate; the total is fixed on the weighbridge weight both type.
        # A buyer has 15 minutes to be at the field in the prototype (24 hours in real use)
        os.environ.setdefault("BELE_WEIGH_FIRST", "1")
        os.environ.setdefault("BELE_HARVEST_ARRIVE_MINUTES", "15")
        os.environ.setdefault("BELE_STAND_IN", "1")
        os.environ.setdefault("BELE_LIVE_PRICES", "1")
    try:
        live.bring_up(DATA)  # ask data.gov.in once, build this week's snapshot; never raises, falls back by itself
        live.start_background(DATA)
    except Exception as e:  # noqa: BLE001  prices must never stop the server
        log.warning("live prices: not started: %s", str(e)[:200])
    if os.environ.get("BELE_DEMO") == "1" and os.environ.get("BELE_SEED", "1") != "0":
        try:
            os.environ["BELE_STAND_IN_THREAD"] = "0"  # the throwaway app that seeds must not leave a ticking thread
            try:
                seeding_app = create_app(voice_enabled=False)
            finally:
                os.environ["BELE_STAND_IN_THREAD"] = "1"
            if seed(seeding_app):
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
