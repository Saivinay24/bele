"""Four roles, one sale: the transporter's screen and the buyer's won lots over the same lots.

A job is one truck booking whose buyer money is in and which is not loaded. The standby simulated transporter keeps
every booking nobody accepts; a registered transporter near the pickup may accept, decline or cancel. His schedule
is an overlap check of fixed blocks. What he sees never names who sells, for how much, or what is owed. Fixed
ranges and voice off, so no model or network is touched."""
from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from bele import constants as C
from bele.adapters.simulated import FailurePlan, PriceBook
from bele.agent import messages as MSG
from bele.api.app import create_app
from bele.domain.approvals import Gate
from bele.domain.schedule import block, first_clash, overlaps
from bele.geo import road_km
from bele.wiring import DEMO_PRICES
from test_agent import DUES, LOT, agent as make_agent, consent as agent_consent, sell_best, through_pickup, \
    to_options as agent_to_options
from test_api import CANARY_DUES, CANARY_NAME, CANARY_PHONE, FLAT

FARMER_CANARY = "Kariyappa-Canary-Farmer"
MY_PRICE = 2213.0  # the demo buyer's bid: high enough to be on the options, distinctive enough to grep


def H(key: str) -> dict:
    return {"authorization": f"Bearer {key}"}


class Stage:
    """The four roles on one app: the Cafe, the demo buyer, the demo transporter (Davangere), farmers by number."""

    def __init__(self, c: TestClient):
        self.c = c
        self.app = c.app
        s = c.post("/api/demo/session").json()
        self.s = s
        self.op, self.demo, self.buyer = H(s["operator_key"]), H(s["demo_key"]), H(s["buyer_key"])
        self.tr = H(s["transporter_key"])
        self.farmer: dict[str, dict] = {}
        self.people: dict[str, dict] = {}

    @property
    def agent(self):
        return self.app.state.agent

    def person(self, phone: str, name: str = FARMER_CANARY) -> dict:
        if phone not in self.people:
            sms = self.c.post("/api/farmers/otp", json={"phone": phone}).json()["simulated_sms"]
            r = self.c.post("/api/farmers/verify", json={"phone": phone, "code": sms.split("code is ")[1][:6], "name": name})
            r.raise_for_status()
            self.people[phone] = {"x-bele-person": r.json()["person_key"]}
        return self.people[phone]

    def list_lot(self, phone=CANARY_PHONE, cluster="Mayakonda", mandi="Davangere", qty=20, dues=True) -> str:
        body = {"lot": {"crop": "maize", "quantity_qtl": qty, "home_mandi": mandi, "village_cluster": cluster}}
        if dues:
            body["dues"] = {"trader_id": "T01", "trader_name": CANARY_NAME, "principal_rupees": CANARY_DUES,
                            "rate_pa": 0.24, "days_outstanding": 120}
        r = self.c.post("/api/cases", json=body, headers=self.person(phone))
        r.raise_for_status()
        v = r.json()
        self.farmer[v["case_id"]] = H(v["farmer_key"])
        return v["case_id"]

    def reply(self, cid, body):
        r = self.c.post(f"/api/cases/{cid}/reply", json=body, headers=self.farmer[cid])
        r.raise_for_status()
        return r.json()

    def advance(self, minutes):
        self.c.post("/api/demo/advance", json={"minutes": minutes}, headers=self.demo).raise_for_status()

    def register(self, name="Second Truck Co", mandi="Davangere", **kw) -> dict:
        r = self.c.post("/api/operator/transporters", json={"name": name, "mandi": mandi, **kw}, headers=self.op)
        r.raise_for_status()
        return r.json()

    def bid(self, cid, buyer=None, price=MY_PRICE, delay=0, pickup=False, mandi="Davangere"):
        pid = self.app.state.keys.public_lot_id(cid)
        r = self.c.post(f"/api/buyer/lots/{pid}/bids", headers=buyer or self.buyer,
                        json={"mandi": mandi, "price_per_qtl": price, "quantity_qtl": 20, "payment_delay_days": delay,
                              "pickup_by_buyer": pickup})
        r.raise_for_status()

    def open_round(self, cid, rivals=(), **bid):
        """His yes to share (and no to telling the lender), then the demo buyer's bid and any rival bids."""
        v = self.reply(cid, {"intent": "yes"})
        if v["pending"] and v["pending"]["kind"] == "tell_trader":
            self.reply(cid, {"intent": "no"})
        for key, price in rivals:
            self.bid(cid, buyer=key, price=price)
        self.bid(cid, **bid)

    def options(self, cid):
        v = self.c.get(f"/api/cases/{cid}", headers=self.farmer[cid]).json()
        assert v["pending"]["kind"] == "choose", v["state"]
        return v

    def to_options(self, cid, rivals=(), **bid):
        self.open_round(cid, rivals, **bid)
        self.advance(400)
        if self.view(cid).state.value == "bidding":
            self.advance(400)  # a thin first round widens once (see test_api.to_options)
        return self.options(cid)

    def choose(self, cid, v, buyer_name="Shiva Agro Traders"):
        n = next(o["n"] for o in v["pending"]["options"] if o["buyer_name"] == buyer_name)
        self.reply(cid, {"intent": "choose_option", "option": n})
        return self.reply(cid, {"intent": "yes"})

    def sell(self, cid, **bid):
        """List, consent, the demo buyer bids, the farmer names and confirms that bid. With delay 0 the money is in at
        once and the truck is booked in the same step."""
        return self.choose(cid, self.to_options(cid, **bid))

    def sell_together(self, *cids, **bid):
        """Several lots through one bid round, then each farmer confirms the demo buyer's bid within the same minute:
        their trucks are booked for the same loading slot (village load when the cluster is the same)."""
        for cid in cids:
            self.open_round(cid, **bid)
        self.advance(400)
        if any(self.view(cid).state.value == "bidding" for cid in cids):
            self.advance(400)
        for cid in cids:
            self.choose(cid, self.options(cid))

    def jobs(self, who=None):
        r = self.c.get("/api/transporter/jobs", headers=who or self.tr)
        r.raise_for_status()
        return r.json()

    def schedule(self, who=None):
        r = self.c.get("/api/transporter/schedule", headers=who or self.tr)
        r.raise_for_status()
        return r.json()

    def view(self, cid):
        return self.agent.view(cid)


@pytest.fixture()
def st(tmp_path):
    app = create_app(f"sqlite:///{tmp_path / 'roles.db'}", price_book=PriceBook(DEMO_PRICES, {"maize": "test"}),
                     ranges=FLAT, voice_enabled=False, demo=True)
    with TestClient(app) as c:
        yield Stage(c)


def one_job(st, who=None) -> dict:
    js = st.jobs(who)["jobs"]
    assert len(js) == 1, js
    return js[0]


# ---------------------------------------------------------------- registration and who may call what

TRANSPORTER_CALLS = [("get", "/api/transporter/me"), ("get", "/api/transporter/jobs"), ("get", "/api/transporter/schedule"),
                     ("post", "/api/transporter/jobs/JNOPE/accept"), ("post", "/api/transporter/jobs/JNOPE/decline"),
                     ("post", "/api/transporter/jobs/JNOPE/cancel")]


def test_a_transporter_name_in_an_indian_script_is_taken(st):
    """Vowel signs and viramas are marks, not letters: a name typed in Kannada, Telugu or Hindi was refused."""
    for name in ("किरण ट्रांसपोर्ट", "ಕಿರಣ್ ಟ್ರಾನ್ಸ್‌ಪೋರ್ಟ್", "కిరణ్ ట్రాన్స్‌పోర్ట్"):
        assert st.register(name)["name"] == name
    r = st.c.post("/api/operator/transporters", headers=st.op, json={"name": "Bad <name>", "mandi": "Davangere"})
    assert r.status_code in (400, 422)


def test_only_the_cafe_registers_a_transporter(st):
    body = {"name": "Fake Lines", "mandi": "Davangere"}
    cid = st.list_lot()
    for who in ({}, st.buyer, st.tr, st.farmer[cid], st.demo, H("operator.someone." + "0" * 32)):
        r = st.c.post("/api/operator/transporters", json=body, headers=who)
        assert r.status_code in (401, 403), (who, r.status_code)
    t = st.register("Fake Lines", vehicle="10 t truck", capacity_qtl=100)
    assert t["vehicle"] == "10 t truck" and t["capacity_qtl"] == 100 and t["transporter_key"].startswith("transporter.")
    assert st.c.post("/api/operator/transporters", json=body, headers=st.op).status_code == 400  # same name twice
    assert st.c.post("/api/operator/transporters", json={"name": "X Co", "mandi": "Mumbai"}, headers=st.op).status_code == 422
    me = st.c.get("/api/transporter/me", headers=H(t["transporter_key"])).json()
    assert me == {"transporter_id": t["transporter_id"], "name": "Fake Lines", "mandi": "Davangere",
                  "vehicle": "10 t truck", "capacity_qtl": 100}
    # the harvest machine owner role is switched off by default (final spec, 16 Dec 2026): four roles
    assert st.c.get("/api/meta").json()["roles"] == ["farmer", "buyer", "transporter", "operator"]
    assert st.s["transporter"] == {"name": "Durga Goods Carriers", "mandi": "Davangere"}


def test_every_transporter_endpoint_refuses_every_other_key(st):
    cid = st.list_lot()
    keys = st.app.state.keys
    unregistered = H(keys.issue("transporter", "VNOBODY1"))
    forged = H("transporter.VDEMO001." + "0" * 32)
    for method, url in TRANSPORTER_CALLS:
        for who, hdr, code in [("no key", {}, 401), ("farmer", st.farmer[cid], 403), ("buyer", st.buyer, 403),
                               ("operator", st.op, 403), ("demo", st.demo, 403), ("forged", forged, 401),
                               ("unregistered transporter", unregistered, 403)]:
            r = getattr(st.c, method)(url, headers=hdr)
            assert r.status_code == code, (url, who, r.status_code)
            assert set(r.json()["error"]) >= {"code", "message"}


def test_a_transporter_key_opens_nothing_else(st):
    cid = st.list_lot()
    pid = st.app.state.keys.public_lot_id(cid)
    for method, url, kw in [("get", f"/api/cases/{cid}", {}), ("post", f"/api/cases/{cid}/reply", {"json": {"intent": "yes"}}),
                            ("get", "/api/cases", {}), ("get", "/api/passbook", {}), ("post", "/api/passbook/share", {}),
                            ("get", "/api/buyer/lots", {}), ("get", "/api/buyer/me", {}), ("get", "/api/buyer/won", {}),
                            ("get", "/api/buyer/supply", {}), ("get", "/api/buyer/needs", {}),
                            ("post", f"/api/buyer/lots/{pid}/bids", {"json": {"mandi": "Davangere", "price_per_qtl": 1600,
                                                                               "quantity_qtl": 20, "payment_delay_days": 1}}),
                            ("post", "/api/operator/buyers", {"json": {"name": "Truck Agro", "mandi": "Davangere"}}),
                            ("post", "/api/operator/transporters", {"json": {"name": "Truck Two", "mandi": "Davangere"}}),
                            ("post", f"/api/cases/{cid}/relist", {}), ("post", f"/api/cases/{cid}/operator/cosign", {}),
                            ("post", "/api/demo/advance", {"json": {"minutes": 10}}),
                            ("post", "/api/demo/fail-next", {"json": {"kind": "truck_cancel"}}),
                            ("post", "/api/tts", {"json": {"text": "hello"}}),
                            ("post", "/api/call/XYZ/keys", {"json": {"digits": "1", "turn": 1}}),
                            ("get", "/api/call/XYZ", {})]:
        r = getattr(st.c, method)(url, headers=st.tr, **kw)
        assert r.status_code in (401, 403), (url, r.status_code)
    assert st.view(cid).state.value == "draft"


# ---------------------------------------------------------------- the job board

def test_a_paid_bele_arranged_lot_near_him_is_on_his_board(st):
    cid = st.list_lot()
    st.sell(cid)
    v = st.view(cid)
    assert v.state.value == "sell_arranging" and v.truck["booking_id"].startswith("TRK")
    j = one_job(st)
    assert j["status"] == "open" and j["held_by"] == "standby_simulated" and j["lots"] == 1 and not j["shared"]
    assert j["pickup"] == {"village_cluster": "Mayakonda", "near": "Davangere"} and j["destination"] == "Davangere"
    assert j["hire_paise"] == v.truck["transport_paise"] and j["load_qtl"] == 20
    assert j["pickup_at"] == v.truck["pickup_at"]
    assert datetime.fromisoformat(j["ends_at"]) - datetime.fromisoformat(j["pickup_at"]) == \
        timedelta(hours=C.TRANSPORT_JOB_BLOCK_HOURS)
    assert j["payout"] == {"expected_paise": j["hire_paise"], "paid_paise": 0, "paid": False, "simulated": True}
    assert j["clashes_with"] is None and j["cancelled"] is None and j["pickup_confirmed"] is None
    board = st.jobs()
    assert board["within_km"] == C.INVITE_RADIUS_KM and board["of"] == "Davangere"
    assert board["block_hours"] == C.TRANSPORT_JOB_BLOCK_HOURS and "simulated" in board["simulated_note"]
    # nothing about him moved the sale: the standby truck holds it, exactly as before
    assert "truck_accepted" not in [e.type for e in v.events]


def test_buyer_pickup_and_unpaid_lots_are_never_jobs(st):
    own = st.list_lot()
    st.sell(own, pickup=True)
    assert st.view(own).truck["booking_id"] == "BUYER-PICKUP"
    unpaid = st.list_lot(phone="9800000002", cluster="Anagodu")
    st.sell(unpaid, delay=3)
    assert st.view(unpaid).state.value == "awaiting_funds" and st.view(unpaid).truck is None
    assert st.jobs()["jobs"] == []
    st.advance(60 * 5)  # through the own-truck pickup: still nothing
    assert st.jobs()["jobs"] == []


def test_a_lot_beyond_his_radius_is_not_on_his_board(st):
    assert road_km("Shimoga", "Davangere") > C.INVITE_RADIUS_KM
    far = st.register("Shimoga Haulers", mandi="Shimoga")
    cid = st.list_lot()
    st.sell(cid)
    assert st.jobs(H(far["transporter_key"]))["jobs"] == []
    assert len(st.jobs()["jobs"]) == 1
    jid = st.jobs()["jobs"][0]["job_id"]
    r = st.c.post(f"/api/transporter/jobs/{jid}/accept", headers=H(far["transporter_key"]))
    assert r.status_code == 404 and st.view(cid).truck.get("transporter_id") is None


def test_a_declined_job_disappears_for_him_only(st):
    other = st.register()
    cid = st.list_lot()
    st.sell(cid)
    jid = one_job(st)["job_id"]
    n = len(st.view(cid).events)
    assert st.c.post(f"/api/transporter/jobs/{jid}/decline", headers=st.tr).json() == {"declined": jid}
    assert st.jobs()["jobs"] == []
    assert one_job(st, H(other["transporter_key"]))["job_id"] == jid
    assert len(st.view(cid).events) == n  # a decline never touches the case file
    assert st.c.post("/api/transporter/jobs/JNOPE/decline", headers=st.tr).status_code == 404


# ---------------------------------------------------------------- accept, taken, and what the farmer's file says

def test_accept_puts_him_on_the_truck_and_a_second_transporter_gets_taken(st):
    other = st.register()
    cid = st.list_lot()
    st.sell(cid)
    jid = one_job(st)["job_id"]
    r = st.c.post(f"/api/transporter/jobs/{jid}/accept", headers=st.tr)
    assert r.status_code == 200, r.json()
    j = r.json()
    assert j["status"] == "accepted" and j["held_by"] == "you" and j["job_id"] == jid
    v = st.view(cid)
    assert v.truck["transporter_id"] == "VDEMO001" and v.truck["transporter_name"] == "Durga Goods Carriers"
    assert v.truck["vehicle"] == "7 t LCV"
    acc = [e for e in v.events if e.type == "truck_accepted"]
    assert len(acc) == 1 and acc[0].actor == "transporter:VDEMO001" and acc[0].simulated is False
    r2 = st.c.post(f"/api/transporter/jobs/{jid}/accept", headers=H(other["transporter_key"]))
    assert r2.status_code == 409 and r2.json()["error"]["code"] == "TAKEN"
    assert st.jobs(H(other["transporter_key"]))["jobs"] == [] and st.jobs()["jobs"] == []
    assert [x["job_id"] for x in st.schedule()["jobs"]] == [jid]
    # the farmer's own view carries who and what vehicle (it is his sale); the Cafe sees only that one is registered
    mine = st.c.get(f"/api/cases/{cid}", headers=st.farmer[cid]).json()
    assert mine["truck"]["transporter_name"] == "Durga Goods Carriers" and mine["truck"]["vehicle"] == "7 t LCV"
    cafe = st.c.get(f"/api/cases/{cid}", headers=st.op).json()
    assert cafe["truck"]["registered_transporter"] is True and "Durga" not in json.dumps(cafe)
    assert set(cafe["truck"]) == {"vehicle", "pickup_at", "shared_with", "registered_transporter"}


# ---------------------------------------------------------------- the schedule: an overlap check, nothing else

def test_blocks_overlap_only_when_they_share_an_instant():
    t0 = datetime(2026, 12, 20, 9, 0)
    h = C.TRANSPORT_JOB_BLOCK_HOURS
    a = block(t0)
    assert a == (t0, t0 + timedelta(hours=h))
    assert not overlaps(a, block(t0 + timedelta(hours=h)))  # touching: one ends as the other starts
    assert not overlaps(block(t0 + timedelta(hours=h)), a)
    assert overlaps(a, block(t0 + timedelta(hours=h) - timedelta(minutes=1)))  # partial
    assert overlaps(a, (t0 + timedelta(hours=1), t0 + timedelta(hours=2)))  # contained
    assert overlaps((t0 - timedelta(hours=1), t0 + timedelta(hours=9)), a)  # containing
    assert overlaps(a, a)
    assert not overlaps(a, block(t0 - timedelta(hours=h)))
    held = [("J1", block(t0 - timedelta(hours=h))), ("J2", block(t0 + timedelta(hours=2))), ("J3", block(t0))]
    assert first_clash(a, held) == "J2"
    assert first_clash(a, held[:1]) is None and first_clash(a, []) is None


def test_two_jobs_in_one_slot_the_second_is_overlap_until_the_first_is_cancelled(st):
    a = st.list_lot()
    b = st.list_lot(phone="9800000002", cluster="Anagodu")
    st.sell_together(a, b)
    js = {j["pickup"]["village_cluster"]: j for j in st.jobs()["jobs"]}
    assert set(js) == {"Mayakonda", "Anagodu"}
    ja, jb = js["Mayakonda"]["job_id"], js["Anagodu"]["job_id"]
    assert st.c.post(f"/api/transporter/jobs/{ja}/accept", headers=st.tr).status_code == 200
    board = {j["job_id"]: j for j in st.jobs()["jobs"]}
    assert board[jb]["clashes_with"] == ja  # the board says so before he tries
    r = st.c.post(f"/api/transporter/jobs/{jb}/accept", headers=st.tr)
    assert r.status_code == 409 and r.json()["error"]["code"] == "OVERLAP" and r.json()["error"]["clashes_with"] == ja
    assert st.view(b).truck.get("transporter_id") is None
    assert st.c.post(f"/api/transporter/jobs/{ja}/cancel", headers=st.tr).json() == {"cancelled": ja}
    r = st.c.post(f"/api/transporter/jobs/{jb}/accept", headers=st.tr)
    assert r.status_code == 200 and st.view(b).truck["transporter_id"] == "VDEMO001"


# ---------------------------------------------------------------- a village load is one job

def test_a_shared_village_load_is_one_job_and_a_late_neighbour_inherits_the_transporter(st):
    a = st.list_lot()
    b = st.list_lot(phone="9800000002")
    c = st.list_lot(phone="9800000003")  # a third neighbour, in the same round, who decides later
    for x in (a, b, c):
        st.open_round(x)
    st.advance(400)
    for x in (a, b):
        st.choose(x, st.options(x))
    va, vb = st.view(a), st.view(b)
    assert va.truck["booking_id"] == vb.truck["booking_id"] and va.truck["shared_with"] == [b]
    j = one_job(st)
    assert j["lots"] == 2 and j["shared"] and j["load_qtl"] == 40
    assert j["legs"] == [{"village_cluster": "Mayakonda", "quantity_qtl": 20.0}] * 2
    assert j["hire_paise"] == va.truck["transport_paise"] + vb.truck["transport_paise"]
    assert st.c.post(f"/api/transporter/jobs/{j['job_id']}/accept", headers=st.tr).status_code == 200
    assert st.view(a).truck["transporter_id"] == st.view(b).truck["transporter_id"] == "VDEMO001"
    # the third neighbour sells to the same buyer before loading: he rides the accepted truck, with the same transporter
    st.choose(c, st.options(c))
    vc = st.view(c)
    assert vc.truck["booking_id"] == va.truck["booking_id"] and vc.truck["transporter_id"] == "VDEMO001"
    sj = st.schedule()["jobs"]
    assert len(sj) == 1 and sj[0]["lots"] == 3 and sj[0]["status"] == "accepted"
    assert sj[0]["hire_paise"] == sum(st.view(x).truck["transport_paise"] for x in (a, b, c))
    assert st.jobs()["jobs"] == []


# ---------------------------------------------------------------- cancels: his own, and the injected failure

def _types(v):
    return [e.type for e in v.events]


def test_his_cancel_goes_through_recovery_and_a_new_booking_and_the_sale_still_pays(st):
    other = st.register()
    cid = st.list_lot()
    st.sell(cid)
    jid = one_job(st)["job_id"]
    old = st.view(cid).truck["booking_id"]
    st.c.post(f"/api/transporter/jobs/{jid}/accept", headers=st.tr).raise_for_status()
    assert st.c.post(f"/api/transporter/jobs/{jid}/cancel", headers=H(other["transporter_key"])).status_code == 404
    assert st.c.post(f"/api/transporter/jobs/{jid}/cancel", headers=st.tr).json() == {"cancelled": jid}
    v = st.view(cid)
    t = _types(v)
    i = t.index("truck_accepted")
    assert t[i + 1:i + 6] == ["recovery", "truck_cancelled", "truck_booked", "said", "said"]
    rec = v.events[i + 1]
    assert rec.data["what"] == "truck_cancel"
    cancel = v.events[i + 2]
    assert cancel.actor == "transporter:VDEMO001" and cancel.simulated is False
    assert v.truck["booking_id"] != old and v.truck.get("transporter_id") is None
    assert v.last_message_en == MSG.at("kn").truck_rebooked()[1]  # the existing line, nothing new said
    # the new booking is open to another transporter; his schedule keeps the cancelled one, cancelled by "you"
    assert one_job(st, H(other["transporter_key"]))["job_id"] != jid
    sj = st.schedule()["jobs"]
    assert [x["job_id"] for x in sj] == [jid] and sj[0]["status"] == "cancelled" and sj[0]["cancelled"]["by"] == "you"
    assert sj[0]["payout"]["expected_paise"] == 0
    assert st.c.post(f"/api/transporter/jobs/{jid}/cancel", headers=st.tr).status_code == 404  # once only
    st.advance(60 * C.PICKUP_LEAD_HOURS + 1)
    v = st.view(cid)
    assert v.state.value == "awaiting_payout_ok"
    st.reply(cid, {"intent": "yes"})
    v = st.view(cid)
    assert v.state.value == "paid"
    s = v.settlement
    assert sum(p["paise"] for p in s["payouts"]) == s["gross_paise"]


def test_an_injected_truck_cancel_on_a_held_job_takes_the_same_path(st):
    cid = st.list_lot()
    st.sell(cid)
    jid = one_job(st)["job_id"]
    st.c.post(f"/api/transporter/jobs/{jid}/accept", headers=st.tr).raise_for_status()
    st.c.post("/api/demo/fail-next", json={"kind": "truck_cancel", "case_id": cid}, headers=st.demo).raise_for_status()
    st.advance(60 * C.PICKUP_LEAD_HOURS + 1)
    v = st.view(cid)
    t = _types(v)
    i = t.index("truck_cancelled")
    assert t[i - 1] == "recovery" and t[i + 1:i + 4] == ["truck_booked", "said", "said"]
    assert v.events[i].actor == "system:transport" and v.events[i].simulated is True
    sj = st.schedule()["jobs"]
    assert sj[0]["job_id"] == jid and sj[0]["status"] == "cancelled" and sj[0]["cancelled"]["by"] == "simulated_failure"
    st.advance(60 * C.PICKUP_LEAD_HOURS + 1)
    assert st.view(cid).state.value == "awaiting_payout_ok"


def test_an_injected_cancel_on_a_held_shared_truck_cancels_it_for_every_lot(st):
    a = st.list_lot()
    b = st.list_lot(phone="9800000002")
    st.sell_together(a, b)
    jid = one_job(st)["job_id"]
    st.c.post(f"/api/transporter/jobs/{jid}/accept", headers=st.tr).raise_for_status()
    st.c.post("/api/demo/fail-next", json={"kind": "truck_cancel"}, headers=st.demo).raise_for_status()
    st.advance(60 * C.PICKUP_LEAD_HOURS + 1)
    va, vb = st.view(a), st.view(b)
    for v in (va, vb):
        assert _types(v).count("truck_cancelled") == 1 and v.truck.get("transporter_id") is None
    assert va.truck["booking_id"] == vb.truck["booking_id"]  # rebooked together, on the standby
    sj = st.schedule()["jobs"]
    assert len(sj) == 1 and sj[0]["status"] == "cancelled" and sj[0]["lots"] == 2


# ---------------------------------------------------------------- pickup and payout

def test_pickup_confirmed_and_payout_equal_the_settlement_to_the_paisa(st):
    a = st.list_lot()
    b = st.list_lot(phone="9800000002")
    st.sell_together(a, b)
    jid = one_job(st)["job_id"]
    st.c.post(f"/api/transporter/jobs/{jid}/accept", headers=st.tr).raise_for_status()
    st.advance(60 * C.PICKUP_LEAD_HOURS + 1)
    j = st.schedule()["jobs"][0]
    assert j["status"] == "picked_up"
    weighed = sum(st.view(x).pickup["weighment_qtl"] for x in (a, b))
    assert j["pickup_confirmed"]["weighed_qtl"] == weighed and j["payout"]["paid"] is False
    st.reply(a, {"intent": "yes"})
    assert st.schedule()["jobs"][0]["payout"]["paid"] is False  # one lot of two paid out
    st.reply(b, {"intent": "yes"})
    j = st.schedule()["jobs"][0]
    owed = 0
    for x in (a, b):
        s = st.view(x).settlement
        assert st.view(x).state.value == "paid" and sum(p["paise"] for p in s["payouts"]) == s["gross_paise"]
        owed += sum(p["paise"] for p in s["payouts"] if p["to"] == "transporter")
    assert j["status"] == "paid" and j["payout"]["paid"] is True
    assert j["payout"]["paid_paise"] == owed == j["payout"]["expected_paise"] == j["hire_paise"]


# ---------------------------------------------------------------- privacy canary

def _numbers(x):
    if isinstance(x, bool):
        return
    if isinstance(x, (int, float)):
        yield float(x)
    elif isinstance(x, dict):
        for v in x.values():
            yield from _numbers(v)
    elif isinstance(x, list):
        for v in x:
            yield from _numbers(v)


def test_privacy_canary_nothing_about_who_price_or_debt_reaches_the_transporter(st):
    cid = st.list_lot()
    st.sell(cid)
    seen: list[str] = []

    def look(r):
        assert r.status_code == 200, r.text
        seen.append(r.text)
        return r.json()

    jid = look(st.c.get("/api/transporter/jobs", headers=st.tr))["jobs"][0]["job_id"]
    look(st.c.post(f"/api/transporter/jobs/{jid}/accept", headers=st.tr))
    look(st.c.get("/api/transporter/schedule", headers=st.tr))
    look(st.c.post(f"/api/transporter/jobs/{jid}/cancel", headers=st.tr))
    jid2 = look(st.c.get("/api/transporter/jobs", headers=st.tr))["jobs"][0]["job_id"]
    look(st.c.post(f"/api/transporter/jobs/{jid2}/accept", headers=st.tr))
    st.advance(60 * C.PICKUP_LEAD_HOURS + 1)
    look(st.c.get("/api/transporter/schedule", headers=st.tr))
    st.reply(cid, {"intent": "yes"})
    look(st.c.get("/api/transporter/schedule", headers=st.tr))
    look(st.c.get("/api/transporter/jobs", headers=st.tr))
    look(st.c.get("/api/transporter/me", headers=st.tr))
    v = st.view(cid)
    assert v.state.value == "paid"
    text = "\n".join(seen)
    s = v.settlement
    words = [CANARY_NAME, str(CANARY_DUES), f"{CANARY_DUES:,}", FARMER_CANARY, CANARY_PHONE, CANARY_PHONE[-4:], cid,
             v.farmer_id, st.app.state.keys.public_lot_id(cid), "Shiva Agro", "T01"] \
        + [b["buyer_name"] for b in v.bids] + [b["bid_id"] for b in v.bids] + [b["buyer_id"] for b in v.bids]
    for w in words:
        # as a whole token: a three-character buyer id (B10) can sit by chance inside a random hex job id, which
        # failed this test about one run in twenty without anything leaking
        assert not re.search(r"(?<![A-Za-z0-9])" + re.escape(str(w)) + r"(?![A-Za-z0-9])", text), w
    forbidden = {float(CANARY_DUES), float(CANARY_DUES * 100), float(s["gross_paise"]), s["gross_paise"] / 100,
                 float(s["farmer_paise"]), s["farmer_paise"] / 100, float(s["dues_total_paise"]), s["dues_total_paise"] / 100}
    forbidden |= {float(b["price_per_qtl"]) for b in v.bids} | {float(r["price_per_qtl"]) for r in v.ranking}
    forbidden |= {float(r.get("in_hand_paise") or -1) for r in v.ranking}
    forbidden |= {p["paise"] * 1.0 for p in s["payouts"] if p["to"] != "transporter"}
    forbidden -= {0.0, -1.0}
    for t in seen:
        hit = forbidden & set(_numbers(json.loads(t)))
        assert not hit, hit


# ---------------------------------------------------------------- the buyer's won lots

def test_the_winning_buyer_sees_his_lot_move_and_the_others_see_nothing(st):
    rival = st.c.post("/api/operator/buyers", json={"name": "Rival Traders", "mandi": "Davangere"}, headers=st.op).json()
    rk = H(rival["buyer_key"])
    cid = st.list_lot()
    v = st.to_options(cid, rivals=[(rk, 2101)], delay=2)  # the demo buyer pays in two days
    assert st.c.get("/api/buyer/won", headers=st.buyer).json() == []  # nothing until the farmer chooses
    st.choose(cid, v)
    seen = []

    def won(who=st.buyer):
        r = st.c.get("/api/buyer/won", headers=who)
        assert r.status_code == 200
        seen.append(r.text)
        return r.json()

    w = won()
    assert len(w) == 1
    w = w[0]
    assert w["lot_id"] == st.app.state.keys.public_lot_id(cid) and w["area"] == "near Davangere"
    assert w["price_per_qtl"] == MY_PRICE and w["amount_paise"] == round(MY_PRICE * 20 * 100) and w["truck"] == "bele"
    assert w["payin"]["received"] is False and w["payin"]["due_at"] and w["payin"]["simulated"] is True
    assert w["delivery"]["status"] == "awaiting_payin" and w["delivery"]["transporter"] is None
    assert won(rk) == []  # the buyer who lost sees nothing of it
    statuses = [w["delivery"]["status"]]
    st.advance(60 * 24 * 2 + 1)
    w = won()[0]
    assert w["payin"]["received"] is True and w["payin"]["received_at"]
    statuses.append(w["delivery"]["status"])
    assert w["delivery"]["transporter"] == "standby_simulated"
    jid = one_job(st)["job_id"]
    st.c.post(f"/api/transporter/jobs/{jid}/accept", headers=st.tr).raise_for_status()
    w = won()[0]
    statuses.append(w["delivery"]["status"])
    assert w["delivery"]["transporter"] == "registered"
    st.advance(60 * C.PICKUP_LEAD_HOURS + 1)
    w = won()[0]
    statuses.append(w["delivery"]["status"])
    assert w["delivery"]["weighed_qtl"] == st.view(cid).pickup["weighment_qtl"]
    st.reply(cid, {"intent": "yes"})
    statuses.append(won()[0]["delivery"]["status"])
    assert statuses == ["awaiting_payin", "truck_booked", "truck_accepted", "settled", "settled"] or \
        statuses == ["awaiting_payin", "truck_booked", "truck_accepted", "picked_up", "settled"]
    assert won(rk) == []
    vv = st.view(cid)
    # ISO timestamps are blanked before the word check: the lender id canary "T01" occurs inside any time between
    # 01:00 and 01:59 ("2026-12-19T01:04:13"), so the test failed whenever the loading slot fell in that hour
    text = re.sub(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2}(\.\d+)?)?", "<time>", "\n".join(seen))
    # the village is told to the buyer the farmer chose, from the confirm onward (D1, PLAN_FINAL_BUILD 4.1); the rest never
    assert all(json.loads(t) == [] or json.loads(t)[0]["village_cluster"] == "Mayakonda" for t in seen)
    for word in [FARMER_CANARY, CANARY_PHONE, CANARY_NAME, str(CANARY_DUES), cid, vv.farmer_id, "T01",
                 "Rival"]:
        assert word not in text, word
    others = {float(b["price_per_qtl"]) for b in vv.bids if b["buyer_id"] != "WDEMO001"}
    assert others and not (others & set(_numbers([json.loads(t) for t in seen])))


def test_won_status_reads_picked_up_between_loading_and_the_slip(st):
    """The slip is drafted in the same step as the loading when the clock jumps; read the case between them."""
    cid = st.list_lot()
    st.sell(cid)
    v = st.view(cid)
    w = st.c.get("/api/buyer/won", headers=st.buyer).json()[0]
    assert w["delivery"]["status"] == "truck_booked" and w["delivery"]["pickup_at"] == v.truck["pickup_at"]
    st.app.state.clock.advance(60 * C.PICKUP_LEAD_HOURS + 1)
    st.agent.step(cid)  # one move: weighed and loaded, no slip yet
    assert st.view(cid).state.value == "settling"
    assert st.c.get("/api/buyer/won", headers=st.buyer).json()[0]["delivery"]["status"] == "picked_up"


def test_a_buyer_cannot_read_another_buyers_won_lots_or_use_the_board(st):
    cid = st.list_lot()
    st.sell(cid)
    rival = st.c.post("/api/operator/buyers", json={"name": "Rival Traders", "mandi": "Davangere"}, headers=st.op).json()
    assert st.c.get("/api/buyer/won", headers=H(rival["buyer_key"])).json() == []
    assert len(st.c.get("/api/buyer/won", headers=st.buyer).json()) == 1
    for who in ({}, st.tr, st.op, st.farmer[cid], H(st.app.state.keys.issue("buyer", "WNOBODY1"))):
        assert st.c.get("/api/buyer/won", headers=who).status_code in (401, 403)


# ---------------------------------------------------------------- nothing moved for a lot nobody accepts

def _digest(v):
    return hashlib.sha256(json.dumps([(e.type, e.actor, e.data, e.simulated, e.at.isoformat()) for e in v.events],
                                     sort_keys=True, default=str).encode()).hexdigest()


def test_with_no_transporter_a_seeded_lot_is_byte_for_byte_what_it_was_at_810f18a(tmp_path, monkeypatch):
    """Digests of every event (type, actor, data, simulated flag, time) of two seeded lots, recorded at 810f18a
    before this change: a sold lot with dues, and a sold lot whose truck was cancelled and rebooked. The buyer fee
    shown on the lot was Rs 5 a quintal then (Rs 10 from 20 Dec 2026); it is pinned to 5 so the digests still compare
    every other byte against 810f18a."""
    from bele import constants as _C
    monkeypatch.setattr(_C, "BUYER_FEE_PER_QTL", 5.0)
    a = make_agent(tmp_path, db="a.db")
    cid = a.new_case("F1", LOT, DUES)
    agent_consent(a, cid)
    agent_to_options(a, cid)
    v = sell_best(a, cid)
    a.approve(cid, Gate.RELEASE_PAYOUT, v.settlement["farmer_paise"], "farmer", "voice", "ಹೌದು")
    assert _digest(a.run(cid)) == "924e9b9e77c4c5cdca8878031060f2071dd85ad2b9f3ec3bef5e19d7272f503f"

    fp = FailurePlan()
    fp.forced.add("truck_cancel")
    a = make_agent(tmp_path, db="b.db", failures=fp)
    cid = a.new_case("F1", LOT, None)
    agent_consent(a, cid, dues=False)
    agent_to_options(a, cid)
    best = next(r for r in a.view(cid).ranking if not r["pickup_by_buyer"])["bid_id"]
    a.approve(cid, Gate.ACCEPT_SALE, a.amount_for(cid, "sell", best), "farmer", "voice", "ಹೌದು")
    a.choose(cid, "sell", best)
    v = through_pickup(a, cid)
    a.approve(cid, Gate.RELEASE_PAYOUT, v.settlement["farmer_paise"], "farmer", "voice", "ಹೌದು")
    v = a.run(cid)
    assert [e.type for e in v.events if e.type.startswith("truck")] == ["truck_booked", "truck_cancelled", "truck_booked"]
    assert _digest(v) == "1940b607280b191fa12b7726cd343957ba67f055e62bf66311bf1c3331cb2381"


def test_an_old_database_gains_the_transporter_tables_at_startup(tmp_path):
    from sqlalchemy import create_engine, inspect, text

    from bele.repos.store import ServerStore

    url = f"sqlite:///{tmp_path / 'old.db'}"
    eng = create_engine(url, future=True)
    ServerStore(eng)
    with eng.begin() as c:  # a database made before this change had neither table
        c.execute(text("DROP TABLE transporters"))
        c.execute(text("DROP TABLE transporter_declines"))
    assert not {"transporters", "transporter_declines"} & set(inspect(eng).get_table_names())
    s = ServerStore(create_engine(url, future=True))
    assert {"transporters", "transporter_declines"} <= set(inspect(s.engine).get_table_names())
    s.add_transporter("V1", "Old Db Lines", "Davangere", "7 t LCV", 70.0, "cafe", datetime(2026, 12, 16, 9, 0))
    assert s.transporter("V1")["mandi"] == "Davangere" and s.declined("V1") == set()


def test_an_unknown_api_path_is_a_json_404_even_when_the_web_app_is_built(tmp_path):
    """With web/dist present the page fallback answered any unknown GET with index.html and 200, so a guessed
    /api path looked like a hit (attack probe 'single job by id' read 200 on a built checkout)."""
    from bele.api import app as appmod

    if not appmod.WEB_DIST.exists():
        import pytest
        pytest.skip("web app not built in this checkout")
    c = TestClient(appmod.create_app(f"sqlite:///{tmp_path / 'spa.db'}"))
    r = c.get("/api/transporter/jobs/anything")
    assert r.status_code == 404 and r.json()["error"]["code"] == "NOT_FOUND"
    assert c.get("/some/page").status_code == 200  # the page itself still loads on any app path
