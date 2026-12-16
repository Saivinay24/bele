"""The fifth role: the harvest machine owner, and booking a machine for a lot (api/machines.py).

The Cafe registers a machine (base mandi, posted rate per acre, free dates). The lot's own farmer, or the buyer he has
chosen for that lot, books the nearest free machine for the harvest day; the owner accepts, declines or marks it
done. One fixed block per booking day, the transporter's overlap check. The hire is an estimate paid to the owner
outside the slip, and the booking never moves the lot's state, plan, pending question or settlement. Fixed ranges and
voice off, so no model or network is touched."""
from __future__ import annotations

import json
import re
from datetime import date, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from bele import constants as C
from bele.adapters.simulated import PriceBook
from bele.api.app import create_app
from bele.domain.approvals import Gate
from bele.geo import FARM_TO_LOCAL_MANDI_KM, farm_to_mandi_km
from bele.wiring import DEMO_PRICES
from test_agent import DUES, LOT, agent as make_agent, consent as agent_consent, sell_best, \
    to_options as agent_to_options
from test_api import CANARY_DUES, CANARY_NAME, CANARY_PHONE, FLAT
from test_roles import FARMER_CANARY, H, Stage, _numbers

RATE = 2350.0  # a posted rate distinctive enough not to collide with any price or due in the canary
ACRES = 7.5


def make(tmp_path, name="machines.db"):
    return create_app(f"sqlite:///{tmp_path / name}", price_book=PriceBook(DEMO_PRICES, {"maize": "test"}),
                      ranges=FLAT, voice_enabled=False, demo=True, machines=True)  # the role is off by default


@pytest.fixture()
def st(tmp_path):
    with TestClient(make(tmp_path)) as c:
        yield Stage(c)


def today(st) -> date:
    return st.app.state.clock.now().date()


def day(st, n=3) -> str:
    return (today(st) + timedelta(days=n)).isoformat()


def register(st, name="Basava Combines", mandi="Davangere", kind="combine_harvester", rate=RATE, start=0, days=20,
             **kw) -> dict:
    body = {"name": name, "kind": kind, "mandi": mandi, "rate_rupees_per_acre": rate,
            "free_from": day(st, start), "free_to": day(st, start + days), **kw}
    r = st.c.post("/api/operator/machines", json=body, headers=st.op)
    assert r.status_code == 200, r.text
    return r.json()


def book(st, who, lot, machine_id, d, acres=ACRES):
    return st.c.post("/api/harvest/bookings", json={"lot": lot, "machine_id": machine_id, "date": d, "acres": acres},
                     headers=who)


def ok(r):
    assert r.status_code == 200, r.text
    return r.json()


def owner(st, m, path, method="post"):
    return getattr(st.c, method)(path, headers=H(m["machine_key"]))


# ---------------------------------------------------------------- registration and who may call what

MACHINE_CALLS = [("get", "/api/machine/me"), ("post", "/api/machine/me"), ("get", "/api/machine/bookings"),
                 ("post", "/api/machine/bookings/HNOPE/accept"), ("post", "/api/machine/bookings/HNOPE/decline"),
                 ("post", "/api/machine/bookings/HNOPE/done")]


def test_only_the_cafe_registers_a_machine(st):
    body = {"name": "Fake Combines", "kind": "thresher", "mandi": "Davangere", "rate_rupees_per_acre": 900,
            "free_from": day(st, 0), "free_to": day(st, 5)}
    cid = st.list_lot()
    for who in ({}, st.buyer, st.tr, st.farmer[cid], st.demo, H(st.s["machine_key"]),
                H("operator.someone." + "0" * 32)):
        r = st.c.post("/api/operator/machines", json=body, headers=who)
        assert r.status_code in (401, 403), (who, r.status_code)
    m = ok(st.c.post("/api/operator/machines", json={**body, "village": "Anagodu"}, headers=st.op))
    assert m["machine_key"].startswith("machine.") and m["kind"] == "thresher" and m["village"] == "Anagodu"
    assert st.c.post("/api/operator/machines", json=body, headers=st.op).status_code == 400  # same name twice
    for bad in ({"kind": "tractor"}, {"mandi": "Mumbai"}, {"rate_rupees_per_acre": 0},
                {"free_from": day(st, 5), "free_to": day(st, 1)}, {"free_from": "next week"}):
        r = st.c.post("/api/operator/machines", json={**body, "name": "Other Co", **bad}, headers=st.op)
        assert r.status_code == 422, (bad, r.status_code)
    me = ok(owner(st, m, "/api/machine/me", "get"))
    assert me == {"machine_id": m["machine_id"], "name": "Fake Combines", "kind": "thresher", "mandi": "Davangere",
                  "village": "Anagodu", "rate_rupees_per_acre": 900, "free_from": day(st, 0), "free_to": day(st, 5)}
    assert "machine_key" not in me
    # he updates his own dates and rate; nothing else
    up = ok(st.c.post("/api/machine/me", json={"free_to": day(st, 9), "rate_rupees_per_acre": 950},
                      headers=H(m["machine_key"])))
    assert up["free_to"] == day(st, 9) and up["rate_rupees_per_acre"] == 950 and up["name"] == "Fake Combines"
    assert st.c.post("/api/machine/me", json={"free_to": day(st, -3)}, headers=H(m["machine_key"])).status_code == 422
    assert st.c.post("/api/machine/me", json={}, headers=H(m["machine_key"])).status_code == 400
    # the stage demo's machine: a combine harvester at Davangere, free for the next 30 days
    assert st.s["machine"] == {"name": "Kaveri Harvesters (demo)", "kind": "combine_harvester", "mandi": "Davangere"}
    demo = ok(st.c.get("/api/machine/me", headers=H(st.s["machine_key"])))
    assert demo["free_from"] == today(st).isoformat() and demo["free_to"] == day(st, 30)
    assert ok(st.c.post("/api/demo/session"))["machine_key"] == st.s["machine_key"]  # created once


def test_every_machine_endpoint_refuses_every_other_key(st):
    cid = st.list_lot()
    keys = st.app.state.keys
    unregistered = H(keys.issue("machine", "MNOBODY1"))
    forged = H("machine.MDEMO001." + "0" * 32)
    for method, url in MACHINE_CALLS:
        for who, hdr, code in [("no key", {}, 401), ("farmer", st.farmer[cid], 403), ("buyer", st.buyer, 403),
                               ("transporter", st.tr, 403), ("operator", st.op, 403), ("demo", st.demo, 403),
                               ("forged", forged, 401), ("unregistered machine", unregistered, 403)]:
            kw = {"json": {"rate_rupees_per_acre": 1}} if method == "post" and url.endswith("/me") else {}
            r = getattr(st.c, method)(url, headers=hdr, **kw)
            assert r.status_code == code, (url, who, r.status_code)
            assert set(r.json()["error"]) >= {"code", "message"}


def test_a_machine_key_opens_nothing_else(st):
    cid = st.list_lot()
    pid = st.app.state.keys.public_lot_id(cid)
    mk = H(st.s["machine_key"])
    for method, url, kw in [("get", f"/api/cases/{cid}", {}), ("post", f"/api/cases/{cid}/reply", {"json": {"intent": "yes"}}),
                            ("get", "/api/cases", {}), ("get", "/api/passbook", {}),
                            ("get", "/api/buyer/lots", {}), ("get", "/api/buyer/me", {}), ("get", "/api/buyer/won", {}),
                            ("get", "/api/buyer/supply", {}), ("get", "/api/buyer/needs", {}),
                            ("post", f"/api/buyer/lots/{pid}/bids", {"json": {"mandi": "Davangere", "price_per_qtl": 1600,
                                                                               "quantity_qtl": 20, "payment_delay_days": 1}}),
                            ("get", "/api/transporter/me", {}), ("get", "/api/transporter/jobs", {}),
                            ("get", "/api/transporter/schedule", {}),
                            ("post", "/api/operator/buyers", {"json": {"name": "Combine Agro", "mandi": "Davangere"}}),
                            ("post", "/api/operator/transporters", {"json": {"name": "Combine Trucks", "mandi": "Davangere"}}),
                            ("post", "/api/operator/machines", {"json": {"name": "Second Combine", "kind": "thresher",
                                                                          "mandi": "Davangere", "rate_rupees_per_acre": 1,
                                                                          "free_from": day(st, 0), "free_to": day(st, 1)}}),
                            ("post", f"/api/cases/{cid}/relist", {}), ("post", f"/api/cases/{cid}/operator/cosign", {}),
                            ("post", "/api/demo/advance", {"json": {"minutes": 10}}),
                            ("post", "/api/tts", {"json": {"text": "hello"}}),
                            ("post", "/api/call/XYZ/keys", {"json": {"digits": "1", "turn": 1}}),
                            ("get", "/api/call/XYZ", {}),
                            ("get", f"/api/harvest/machines?lot={pid}", {}),
                            ("post", "/api/harvest/bookings", {"json": {"lot": pid, "machine_id": "MDEMO001",
                                                                       "date": day(st), "acres": 2}}),
                            ("post", "/api/harvest/bookings/HNOPE/cancel", {})]:
        r = getattr(st.c, method)(url, headers=mk, **kw)
        assert r.status_code in (401, 403), (url, r.status_code)
    assert st.view(cid).state.value == "draft"


# ---------------------------------------------------------------- the farmer's list of machines

def test_the_farmer_sees_machines_nearest_first_and_only_those_free_on_the_day(st):
    cid = st.list_lot(mandi="Harihara")
    fk = st.farmer[cid]
    d = day(st, 4)
    far = register(st, "Shimoga Combines", mandi="Shimoga")
    home = register(st, "Harihara Threshers", mandi="Harihara", kind="thresher", rate=1100)
    mid = register(st, "Davangere Shellers", mandi="Davangere", kind="maize_sheller", rate=800)
    register(st, "Later Combines", mandi="Harihara", start=10)  # not free yet on the day
    busy = register(st, "Busy Combines", mandi="Harihara")
    other = st.list_lot(phone="9800000002", cluster="Anagodu", dues=False)
    b = ok(book(st, st.farmer[other], other, busy["machine_id"], d))
    ok(owner(st, busy, f"/api/machine/bookings/{b['booking_id']}/accept"))  # his day is taken

    r = ok(st.c.get(f"/api/harvest/machines?lot={cid}&date={d}&acres={ACRES}", headers=fk))
    assert r["harvest_date"] == d and r["acres"] == ACRES
    names = [m["name"] for m in r["machines"]]
    # Harihara itself, then the two at Davangere (same distance, by name), then Shimoga; never the two not free
    assert names == ["Harihara Threshers", "Davangere Shellers", "Kaveri Harvesters (demo)", "Shimoga Combines"]
    dists = [m["distance_km"] for m in r["machines"]]
    assert dists == sorted(dists)
    first = r["machines"][0]
    assert first == {"machine_id": home["machine_id"], "name": "Harihara Threshers", "kind": "thresher",
                     "near": "Harihara", "distance_km": 15.0, "rate_rupees_per_acre": 1100,
                     "est_hire_rupees": 1100 * ACRES, "free_on_date": True}
    # a machine at his own mandi is the farm leg away (15 km, the truck model's), never 0: the farm is not at the mandi
    assert first["distance_km"] == FARM_TO_LOCAL_MANDI_KM
    assert r["machines"][1]["distance_km"] == round(farm_to_mandi_km("Harihara", "Davangere"), 1)
    assert far["machine_id"] in {m["machine_id"] for m in r["machines"]} and mid["machine_key"] not in json.dumps(r)
    # the lot's public id works too; with no acres the estimate is not made up
    r2 = ok(st.c.get(f"/api/harvest/machines?lot={st.app.state.keys.public_lot_id(cid)}&date={d}", headers=fk))
    assert r2["acres"] is None and all(m["est_hire_rupees"] is None for m in r2["machines"])
    # no date given and none on the lot: nothing is guessed
    r3 = ok(st.c.get(f"/api/harvest/machines?lot={cid}", headers=fk))
    assert r3["harvest_date"] is None and r3["machines"] == []
    # another farmer's key cannot read this lot's list
    assert st.c.get(f"/api/harvest/machines?lot={cid}&date={d}", headers=st.farmer[other]).status_code == 403


# ---------------------------------------------------------------- booking by the farmer, the owner's moves

def test_the_farmer_books_and_the_owner_accepts_and_marks_it_done(st):
    cid = st.list_lot()
    m = register(st)
    d = day(st, 2)
    b = ok(book(st, st.farmer[cid], cid, m["machine_id"], d))
    start = datetime.combine(date.fromisoformat(d), datetime.min.time()) + timedelta(hours=C.HARVEST_DAY_START_HOUR)
    assert b["status"] == "requested" and b["booked_by"] == "farmer" and b["paid_by"] == "farmer"
    assert b["machine"] == {"name": "Basava Combines", "kind": "combine_harvester", "near": "Davangere"}
    assert b["starts_at"] == start.isoformat()
    assert b["ends_at"] == (start + timedelta(hours=C.HARVEST_JOB_BLOCK_HOURS)).isoformat()
    assert b["est_hire_rupees"] == RATE * ACRES and b["rate_rupees_per_acre"] == RATE and b["acres"] == ACRES
    assert b["payment_note"] == "paid directly to the machine owner; not part of Bele's settlement slip"
    assert b["pickup"] == {"village_cluster": "Mayakonda", "near": "Davangere"} and b["crop"] == "maize"
    assert b["distance_km"] == FARM_TO_LOCAL_MANDI_KM  # machine and lot both at Davangere: the 15 km farm leg
    assert b["matches_ready_date"] is None and not b["booking_id"].startswith(cid) and cid not in b["booking_id"]

    farmer = ok(st.c.get(f"/api/cases/{cid}", headers=st.farmer[cid]))
    assert farmer["harvest"] == {"booking_id": b["booking_id"], "date": d, "starts_at": b["starts_at"],
                                 "ends_at": b["ends_at"], "machine": b["machine"], "acres": ACRES,
                                 "rate_rupees_per_acre": RATE, "est_hire_rupees": RATE * ACRES, "booked_by": "farmer",
                                 "paid_by": "farmer", "status": "requested"}
    assert ok(st.c.get(f"/api/cases/{cid}", headers=st.op))["harvest"] == {"status": "requested", "date": d}

    board = ok(owner(st, m, "/api/machine/bookings", "get"))
    assert board["block_hours"] == C.HARVEST_JOB_BLOCK_HOURS and [x["booking_id"] for x in board["bookings"]] == [b["booking_id"]]
    assert board["bookings"][0]["clashes_with"] is None
    a = ok(owner(st, m, f"/api/machine/bookings/{b['booking_id']}/accept"))
    assert a["status"] == "accepted"
    assert owner(st, m, f"/api/machine/bookings/{b['booking_id']}/accept").status_code == 409  # not twice
    assert owner(st, m, f"/api/machine/bookings/{b['booking_id']}/decline").status_code == 409  # accepted: no decline
    assert ok(owner(st, m, f"/api/machine/bookings/{b['booking_id']}/done"))["status"] == "done"
    assert st.view(cid).harvest["status"] == "done"
    assert ok(st.c.get(f"/api/cases/{cid}", headers=st.op))["harvest"] == {"status": "done", "date": d}
    types = [e.type for e in st.view(cid).events if e.type.startswith("harvest_")]
    assert types == ["harvest_requested", "harvest_accepted", "harvest_done"]
    actors = [e.actor for e in st.view(cid).events if e.type.startswith("harvest_")]
    assert actors == ["farmer", f"machine:{m['machine_id']}", f"machine:{m['machine_id']}"]
    # a booking of another machine is not his
    other = register(st, "Other Combines")
    assert owner(st, other, f"/api/machine/bookings/{b['booking_id']}/done").status_code == 404
    # the day is done: a new booking for the lot is allowed again (none is live)
    assert book(st, st.farmer[cid], cid, other["machine_id"], day(st, 5)).status_code == 200


def test_a_lot_with_an_iso_ready_date_says_whether_the_day_matches(st):
    d = day(st, 6)
    r = st.c.post("/api/cases", headers=st.person("9800000005"),
                  json={"lot": {"crop": "maize", "quantity_qtl": 20, "home_mandi": "Davangere",
                                "village_cluster": "Anagodu", "ready_date": d}})
    v = ok(r)
    cid, fk = v["case_id"], H(v["farmer_key"])
    m = register(st)
    lst = ok(st.c.get(f"/api/harvest/machines?lot={cid}", headers=fk))
    assert lst["harvest_date"] == d and m["machine_id"] in {x["machine_id"] for x in lst["machines"]}
    b = ok(book(st, fk, cid, m["machine_id"], day(st, 7)))
    assert b["matches_ready_date"] is False  # a different day is allowed, and said
    ok(st.c.post(f"/api/harvest/bookings/{b['booking_id']}/cancel", headers=fk))
    assert ok(book(st, fk, cid, m["machine_id"], d))["matches_ready_date"] is True


def test_outside_free_dates_or_in_the_past_is_refused(st):
    cid = st.list_lot()
    m = register(st, start=2, days=3)
    fk = st.farmer[cid]
    r = book(st, fk, cid, m["machine_id"], day(st, 1))
    assert r.status_code == 422 and r.json()["error"]["code"] == "OUTSIDE_FREE_DATES"
    assert book(st, fk, cid, m["machine_id"], day(st, 6)).status_code == 422
    assert book(st, fk, cid, m["machine_id"], day(st, -1)).status_code == 422
    assert book(st, fk, cid, m["machine_id"], day(st, 3), acres=0).status_code == 422
    assert book(st, fk, cid, m["machine_id"], day(st, 3), acres=501).status_code == 422
    assert book(st, fk, cid, "MNOSUCH1", day(st, 3)).status_code == 404
    assert st.view(cid).harvest is None
    assert ok(book(st, fk, cid, m["machine_id"], day(st, 5)))["status"] == "requested"  # the last free day
    # one live booking per lot
    r = book(st, fk, cid, m["machine_id"], day(st, 4))
    assert r.status_code == 409 and r.json()["error"]["code"] == "ALREADY_BOOKED"


# ---------------------------------------------------------------- booking by the buyer the farmer chose

def test_the_chosen_buyer_books_only_after_the_farmer_chose_him_and_no_other_buyer_can(st):
    rival = H(ok(st.c.post("/api/operator/buyers", json={"name": "Rival Traders", "mandi": "Davangere"},
                           headers=st.op))["buyer_key"])
    cid = st.list_lot()
    pid = st.app.state.keys.public_lot_id(cid)
    m = register(st)
    v = st.to_options(cid, rivals=[(rival, 2100.0)])
    d = day(st, 3)
    r = book(st, st.buyer, pid, m["machine_id"], d)
    assert r.status_code == 403  # the options are read, but the farmer has not chosen anyone yet
    assert st.c.get(f"/api/harvest/machines?lot={pid}&date={d}", headers=st.buyer).status_code == 403
    st.choose(cid, v)
    assert st.view(cid).state.value == "sell_arranging"
    for who in (rival, st.op, st.tr, st.demo, H(st.s["machine_key"]), H(st.app.state.keys.issue("buyer", "WNOBODY1"))):
        r = book(st, who, pid, m["machine_id"], d)
        assert r.status_code in (401, 403), (who, r.status_code)
    assert book(st, st.buyer, cid, m["machine_id"], d).status_code == 404  # a buyer never gets in by case id
    lst = ok(st.c.get(f"/api/harvest/machines?lot={pid}&date={d}&acres=4", headers=st.buyer))
    assert m["machine_id"] in {x["machine_id"] for x in lst["machines"]}
    b = ok(book(st, st.buyer, pid, m["machine_id"], d, acres=4))
    assert b["booked_by"] == "buyer" and b["paid_by"] == "buyer" and b["est_hire_rupees"] == RATE * 4
    h = st.view(cid).harvest
    assert h["booked_by"] == "buyer" and h["paid_by"] == "buyer"
    assert [e.actor for e in st.view(cid).events if e.type == "harvest_requested"] == ["buyer:WDEMO001"]
    # only the one who booked may cancel: not the farmer, not the rival
    assert st.c.post(f"/api/harvest/bookings/{b['booking_id']}/cancel", headers=st.farmer[cid]).status_code == 404
    assert st.c.post(f"/api/harvest/bookings/{b['booking_id']}/cancel", headers=rival).status_code == 404
    assert ok(st.c.post(f"/api/harvest/bookings/{b['booking_id']}/cancel", headers=st.buyer)) == {"cancelled": b["booking_id"]}
    assert st.view(cid).harvest["status"] == "cancelled"


def test_the_lots_booking_is_on_the_list_and_the_won_row_for_the_chosen_buyer_whoever_made_it(st):
    """A won lot whose farmer already booked a machine: the chosen buyer reads that booking from the server (machine
    list and won row), so his screen shows the status, not a second Book action. A buyer not chosen gets nothing."""
    rival = H(ok(st.c.post("/api/operator/buyers", json={"name": "Rival Traders", "mandi": "Davangere"},
                           headers=st.op))["buyer_key"])
    cid = st.list_lot()
    pid = st.app.state.keys.public_lot_id(cid)
    m = register(st)
    d = day(st, 3)
    assert ok(st.c.get(f"/api/harvest/machines?lot={cid}&date={d}", headers=st.farmer[cid]))["booking"] is None
    b = ok(book(st, st.farmer[cid], cid, m["machine_id"], d))  # the farmer books before the sale
    v = st.to_options(cid, rivals=[(rival, 2100.0)])
    st.choose(cid, v)
    for who, lot in ((st.farmer[cid], cid), (st.buyer, pid)):
        got = ok(st.c.get(f"/api/harvest/machines?lot={lot}&date={d}", headers=who))["booking"]
        assert got["booking_id"] == b["booking_id"] and got["status"] == "requested" and got["date"] == d
        assert got["booked_by"] == "farmer" and got["machine"] == {"name": "Basava Combines", "kind": "combine_harvester",
                                                                    "near": "Davangere"}
        assert set(got) == set(b)  # the Booking shape
    # no date on the lot and none asked: the booking is still told
    nodate = ok(st.c.get(f"/api/harvest/machines?lot={pid}", headers=st.buyer))
    assert nodate["booking"]["booking_id"] == b["booking_id"] and nodate["today"] == today(st).isoformat()
    w = ok(st.c.get("/api/buyer/won", headers=st.buyer))
    assert len(w) == 1 and w[0]["harvest"] == {"status": "requested", "date": d, "booked_by": "farmer"}
    assert "harvest_date" in w[0] and w[0]["acres"] is None
    ok(owner(st, m, f"/api/machine/bookings/{b['booking_id']}/accept"))
    assert ok(st.c.get("/api/buyer/won", headers=st.buyer))[0]["harvest"]["status"] == "accepted"
    # the buyer the farmer did not choose: no list, no booking, no won row
    assert st.c.get(f"/api/harvest/machines?lot={pid}&date={d}", headers=rival).status_code == 403
    assert ok(st.c.get("/api/buyer/won", headers=rival)) == []
    # cancelled (by the farmer who made it): nothing on the list or the won row, the Book action is back
    ok(st.c.post(f"/api/harvest/bookings/{b['booking_id']}/cancel", headers=st.farmer[cid]))
    assert ok(st.c.get(f"/api/harvest/machines?lot={pid}&date={d}", headers=st.buyer))["booking"] is None
    assert ok(st.c.get("/api/buyer/won", headers=st.buyer))[0]["harvest"] is None


def test_won_row_carries_the_lots_harvest_date_and_acres(st):
    d = day(st, 5)
    r = ok(st.c.post("/api/cases", headers=st.person("9800000006"),
                     json={"lot": {"crop": "maize", "quantity_qtl": 20, "home_mandi": "Davangere",
                                   "village_cluster": "Anagodu", "ready_date": d, "acres": 3.5}}))
    cid = r["case_id"]
    st.farmer[cid] = H(r["farmer_key"])
    st.choose(cid, st.to_options(cid))
    w = ok(st.c.get("/api/buyer/won", headers=st.buyer))[0]
    assert (w["harvest_date"], w["acres"], w["harvest"]) == (d, 3.5, None)


def test_the_cafe_can_never_book_for_a_farmer(st):
    cid = st.list_lot()
    m = register(st)
    for lot in (cid, st.app.state.keys.public_lot_id(cid)):
        assert book(st, st.op, lot, m["machine_id"], day(st)).status_code == 403
        assert st.c.get(f"/api/harvest/machines?lot={lot}&date={day(st)}", headers=st.op).status_code == 403
    assert st.view(cid).harvest is None


def test_a_lot_already_loaded_or_paid_gets_no_new_booking(st):
    cid = st.list_lot()
    m = register(st)
    st.sell(cid)
    st.advance(60 * C.PICKUP_LEAD_HOURS + 1)
    assert st.view(cid).state.value in ("awaiting_payout_ok", "settling")
    r = book(st, st.farmer[cid], cid, m["machine_id"], day(st))
    assert r.status_code == 409 and r.json()["error"]["code"] == "LOT_CLOSED"
    st.reply(cid, {"intent": "yes"})
    assert st.view(cid).state.value == "paid"
    assert book(st, st.farmer[cid], cid, m["machine_id"], day(st)).status_code == 409


# ---------------------------------------------------------------- decline, cancel, the overlap rule

def test_decline_and_cancel_and_nobody_else_cancels(st):
    cid = st.list_lot()
    other = st.list_lot(phone="9800000002", cluster="Anagodu", dues=False)
    m = register(st)
    fk = st.farmer[cid]
    b = ok(book(st, fk, cid, m["machine_id"], day(st)))
    for who in (st.farmer[other], st.buyer, st.op, st.tr, H(m["machine_key"]), {}):
        r = st.c.post(f"/api/harvest/bookings/{b['booking_id']}/cancel", headers=who)
        assert r.status_code in (401, 403, 404), (who, r.status_code)
    assert ok(owner(st, m, f"/api/machine/bookings/{b['booking_id']}/decline"))["status"] == "declined"
    assert st.view(cid).harvest["status"] == "declined"
    assert st.c.post(f"/api/harvest/bookings/{b['booking_id']}/cancel", headers=fk).status_code == 409
    assert owner(st, m, f"/api/machine/bookings/{b['booking_id']}/done").status_code == 409  # never accepted
    b2 = ok(book(st, fk, cid, m["machine_id"], day(st)))  # declined: he may ask again
    ok(owner(st, m, f"/api/machine/bookings/{b2['booking_id']}/accept"))
    assert ok(st.c.post(f"/api/harvest/bookings/{b2['booking_id']}/cancel", headers=fk)) == {"cancelled": b2["booking_id"]}
    assert st.view(cid).harvest == {**st.view(cid).harvest, "booking_id": b2["booking_id"], "status": "cancelled"}
    assert owner(st, m, f"/api/machine/bookings/{b2['booking_id']}/done").status_code == 409
    assert st.c.post("/api/harvest/bookings/HNOSUCH/cancel", headers=fk).status_code == 404


def test_two_farmers_one_day_first_accept_wins_and_the_day_frees_after_cancel_or_decline(st):
    a = st.list_lot()
    b_ = st.list_lot(phone="9800000002", cluster="Anagodu", dues=False)
    c_ = st.list_lot(phone="9800000003", cluster="Hadadi", dues=False)
    m = register(st)
    d = day(st, 4)
    ra = ok(book(st, st.farmer[a], a, m["machine_id"], d))
    rb = ok(book(st, st.farmer[b_], b_, m["machine_id"], d))  # a request does not block the day
    ok(owner(st, m, f"/api/machine/bookings/{ra['booking_id']}/accept"))
    r = owner(st, m, f"/api/machine/bookings/{rb['booking_id']}/accept")
    assert r.status_code == 409 and r.json()["error"]["code"] == "OVERLAP"
    assert r.json()["error"]["clashes_with"] == ra["booking_id"]
    board = {x["booking_id"]: x for x in ok(owner(st, m, "/api/machine/bookings", "get"))["bookings"]}
    assert board[rb["booking_id"]]["clashes_with"] == ra["booking_id"] and board[ra["booking_id"]]["clashes_with"] is None
    # a request for a day he has accepted is refused at once, and the day leaves the farmers' list
    r = book(st, st.farmer[c_], c_, m["machine_id"], d)
    assert r.status_code == 409 and r.json()["error"] == {**r.json()["error"], "code": "OVERLAP",
                                                          "clashes_with": ra["booking_id"]}
    assert m["machine_id"] not in {x["machine_id"] for x in
                                   ok(st.c.get(f"/api/harvest/machines?lot={c_}&date={d}", headers=st.farmer[c_]))["machines"]}
    # the next day is a different block: free
    assert ok(book(st, st.farmer[c_], c_, m["machine_id"], day(st, 5)))["status"] == "requested"
    # the first farmer cancels: the day is free again and the second request can be accepted
    ok(st.c.post(f"/api/harvest/bookings/{ra['booking_id']}/cancel", headers=st.farmer[a]))
    assert ok(owner(st, m, f"/api/machine/bookings/{rb['booking_id']}/accept"))["status"] == "accepted"
    # a declined request never held the day: a fresh request for a declined day goes through
    d2 = day(st, 8)
    r1 = ok(book(st, st.farmer[a], a, m["machine_id"], d2))
    ok(owner(st, m, f"/api/machine/bookings/{r1['booking_id']}/decline"))
    ok(st.c.post(f"/api/harvest/bookings/{[x for x in ok(owner(st, m, '/api/machine/bookings', 'get'))['bookings'] if x['date'] == day(st, 5)][0]['booking_id']}/cancel",
                 headers=st.farmer[c_]))
    r2 = ok(book(st, st.farmer[c_], c_, m["machine_id"], d2))
    assert ok(owner(st, m, f"/api/machine/bookings/{r2['booking_id']}/accept"))["status"] == "accepted"


def test_touching_day_blocks_do_not_overlap_and_the_block_is_one_per_day():
    from bele.api.machines import day_block
    from bele.domain.schedule import overlaps

    a, b = day_block("2026-12-20"), day_block("2026-12-21")
    assert a[1] - a[0] == timedelta(hours=C.HARVEST_JOB_BLOCK_HOURS)
    assert a[0].hour == C.HARVEST_DAY_START_HOUR and not overlaps(a, b) and overlaps(a, day_block(date(2026, 12, 20)))
    assert C.HARVEST_DAY_START_HOUR + C.HARVEST_JOB_BLOCK_HOURS <= 24  # a block never runs into the next day


# ---------------------------------------------------------------- privacy canary

def test_privacy_canary_nothing_about_who_price_or_debt_reaches_the_owner_or_the_list(st):
    cid = st.list_lot()  # canary lender, dues, farmer name and phone
    pid = st.app.state.keys.public_lot_id(cid)
    other = st.list_lot(phone="9800000002", cluster="Anagodu", dues=False)
    m = register(st)
    seen_owner: list[str] = []
    seen_list: list[str] = []

    def look(r, into):
        assert r.status_code == 200, r.text
        into.append(r.text)
        return r.json()

    look(st.c.get(f"/api/harvest/machines?lot={cid}&date={day(st, 2)}&acres={ACRES}", headers=st.farmer[cid]), seen_list)
    b1 = look(book(st, st.farmer[cid], cid, m["machine_id"], day(st, 2)), seen_list)
    look(owner(st, m, "/api/machine/me", "get"), seen_owner)
    look(owner(st, m, "/api/machine/bookings", "get"), seen_owner)
    look(owner(st, m, f"/api/machine/bookings/{b1['booking_id']}/accept"), seen_owner)
    # another farmer's list: the first farmer's booking id never shows
    ol = look(st.c.get(f"/api/harvest/machines?lot={other}&date={day(st, 3)}", headers=st.farmer[other]), seen_list)
    assert b1["booking_id"] not in json.dumps(ol)
    ok(st.c.post(f"/api/harvest/bookings/{b1['booking_id']}/cancel", headers=st.farmer[cid]))
    # sell to the demo buyer, who then books for the lot
    st.sell(cid)
    look(st.c.get(f"/api/harvest/machines?lot={pid}&date={day(st, 2)}", headers=st.buyer), seen_list)
    b2 = look(book(st, st.buyer, pid, m["machine_id"], day(st, 2)), seen_list)
    look(owner(st, m, "/api/machine/bookings", "get"), seen_owner)
    look(owner(st, m, f"/api/machine/bookings/{b2['booking_id']}/accept"), seen_owner)
    look(owner(st, m, f"/api/machine/bookings/{b2['booking_id']}/done"), seen_owner)
    st.advance(60 * C.PICKUP_LEAD_HOURS + 1)
    st.reply(cid, {"intent": "yes"})
    v = st.view(cid)
    assert v.state.value == "paid"
    look(owner(st, m, "/api/machine/bookings", "get"), seen_owner)
    look(owner(st, m, "/api/machine/me", "get"), seen_owner)

    s = v.settlement
    words = [CANARY_NAME, str(CANARY_DUES), f"{CANARY_DUES:,}", FARMER_CANARY, CANARY_PHONE, CANARY_PHONE[-4:], cid,
             v.farmer_id, pid, "Shiva Agro", "T01", "WDEMO001", other] \
        + [b["buyer_name"] for b in v.bids] + [b["bid_id"] for b in v.bids] + [b["buyer_id"] for b in v.bids]
    forbidden = {float(CANARY_DUES), float(CANARY_DUES * 100), float(s["gross_paise"]), s["gross_paise"] / 100,
                 float(s["farmer_paise"]), s["farmer_paise"] / 100, float(s["dues_total_paise"]), s["dues_total_paise"] / 100}
    forbidden |= {float(b["price_per_qtl"]) for b in v.bids} | {float(r["price_per_qtl"]) for r in v.ranking}
    forbidden |= {float(r.get("in_hand_paise") or -1) for r in v.ranking}
    forbidden |= {p["paise"] * 1.0 for p in s["payouts"]}
    forbidden -= {0.0, -1.0}
    # Bele's own random ids (booking "H" + 10 hex, machine "M" + 7 hex) are blanked before the word check: a short
    # canary such as a simulated buyer id "B10" or the phone's last four can occur inside random hex by chance
    blank = lambda t: re.sub(r'"(H[0-9A-F]{10}|M[0-9A-F]{7}|MDEMO001)"', '"<id>"', t)  # noqa: E731
    for t in seen_owner:
        for w in words:
            assert w not in blank(t), w
        hit = forbidden & set(_numbers(json.loads(t)))
        assert not hit, hit
        assert "machine_key" not in t
    for t in seen_list:  # the farmer's (and the chosen buyer's) machine list and booking replies
        for w in (CANARY_NAME, str(CANARY_DUES), CANARY_PHONE, "machine_key", m["machine_key"], v.farmer_id):
            assert w not in blank(t), w
    # the owner's bookings carry exactly what the contract lists
    rows = ok(owner(st, m, "/api/machine/bookings", "get"))["bookings"]
    assert {tuple(sorted(r)) for r in rows} == {tuple(sorted(
        ["booking_id", "machine", "status", "date", "starts_at", "ends_at", "acres", "crop", "pickup", "distance_km",
         "rate_rupees_per_acre", "est_hire_rupees", "booked_by", "paid_by", "payment_note", "matches_ready_date",
         "clashes_with"]))}


# ---------------------------------------------------------------- nothing moved on the lot

def _norm(v):
    """Every event that is not a harvest event, with the approval ids' sequence prefix blanked: an approval id carries
    the case's next sequence number, which shifts by however many harvest events came before it."""
    rows = [(e.type, e.actor, e.data, e.simulated, e.at.isoformat()) for e in v.events if not e.type.startswith("harvest_")]
    return re.sub(r'"A\d{4}([0-9a-f]{8})"', r'"A----\1"', json.dumps(rows, sort_keys=True, default=str))


def test_a_harvest_booking_never_changes_the_lots_events_state_plan_or_settlement(tmp_path):
    """The same seeded lot (dues, sold, paid) run twice: once plain, once with a booking requested, accepted,
    cancelled, requested again and done at every stage of the sale. Every non-harvest event and the slip are equal."""
    from bele.api.machines import day_block  # noqa: F401  (the module loads beside the agent)

    def run(with_harvest: bool, db: str):
        a = make_agent(tmp_path, db=db)
        cid = a.new_case("F1", LOT, DUES)

        def h(typ, **d):
            if with_harvest:
                a._emit(a.view(cid), (typ, "farmer" if typ in ("harvest_requested", "harvest_cancelled")
                                      else "machine:M1", {"booking_id": d.pop("bid", "H1"), **d}, False))

        h("harvest_requested", date="2026-12-20", acres=4.0, est_hire_rupees=9400.0, booked_by="farmer", paid_by="farmer",
          machine={"name": "M", "kind": "thresher", "near": "Davangere"})
        agent_consent(a, cid)
        h("harvest_accepted")
        agent_to_options(a, cid)
        h("harvest_cancelled")
        h("harvest_requested", bid="H2", date="2026-12-21", acres=4.0, booked_by="farmer", paid_by="farmer")
        v = sell_best(a, cid)
        h("harvest_accepted", bid="H2")
        h("harvest_done", bid="H2")
        a.approve(cid, Gate.RELEASE_PAYOUT, v.settlement["farmer_paise"], "farmer", "voice", "ಹೌದು")
        return a.run(cid)

    plain, booked = run(False, "plain.db"), run(True, "booked.db")
    assert plain.harvest is None and booked.harvest["status"] == "done" and booked.harvest["booking_id"] == "H2"
    assert [e.type for e in booked.events if e.type.startswith("harvest_")] == [
        "harvest_requested", "harvest_accepted", "harvest_cancelled", "harvest_requested", "harvest_accepted",
        "harvest_done"]
    assert _norm(plain) == _norm(booked)
    assert plain.state == booked.state and plain.state.value == "paid"
    assert plain.settlement == booked.settlement and plain.plan == booked.plan
    assert plain.model_dump(exclude={"events", "harvest", "approvals", "used_approval_ids"}) == \
        booked.model_dump(exclude={"events", "harvest", "approvals", "used_approval_ids"})


def test_over_http_every_harvest_move_leaves_state_plan_and_pending_alone(st):
    cid = st.list_lot()
    m = register(st)
    fk = st.farmer[cid]

    def snap():
        v = ok(st.c.get(f"/api/cases/{cid}", headers=fk))
        return (v["state"], v["plan"], v["pending"], v["last_message"], v["bids"], v["ranking"], v["truck"],
                v["settlement"])

    def around(fn):
        before = snap()
        out = fn()
        assert snap() == before
        return out

    b = around(lambda: ok(book(st, fk, cid, m["machine_id"], day(st))))  # in draft, waiting on his consent
    around(lambda: ok(owner(st, m, f"/api/machine/bookings/{b['booking_id']}/accept")))
    v = st.to_options(cid)
    assert v["pending"]["kind"] == "choose"
    around(lambda: ok(st.c.post(f"/api/harvest/bookings/{b['booking_id']}/cancel", headers=fk)))
    b2 = around(lambda: ok(book(st, fk, cid, m["machine_id"], day(st, 2))))
    around(lambda: ok(owner(st, m, f"/api/machine/bookings/{b2['booking_id']}/decline")))
    assert st.view(cid).state.value == "awaiting_farmer"


# ---------------------------------------------------------------- restart and old databases

def test_bookings_and_the_lots_harvest_survive_a_restart(tmp_path):
    with TestClient(make(tmp_path, "restart.db")) as c:
        st = Stage(c)
        cid = st.list_lot()
        m = register(st)
        b = ok(book(st, st.farmer[cid], cid, m["machine_id"], day(st, 2)))
        ok(owner(st, m, f"/api/machine/bookings/{b['booking_id']}/accept"))
        fk, mk = st.farmer[cid], H(m["machine_key"])
        before = ok(c.get("/api/machine/bookings", headers=mk))
    with TestClient(make(tmp_path, "restart.db")) as c2:
        assert ok(c2.get("/api/machine/bookings", headers=mk)) == before
        h = ok(c2.get(f"/api/cases/{cid}", headers=fk))["harvest"]
        assert h["booking_id"] == b["booking_id"] and h["status"] == "accepted"
        assert ok(c2.post(f"/api/machine/bookings/{b['booking_id']}/done", headers=mk))["status"] == "done"


def test_an_old_database_gains_the_machine_tables_at_startup(tmp_path):
    from sqlalchemy import create_engine, inspect, text

    from bele.repos.machines import MachineStore

    url = f"sqlite:///{tmp_path / 'old.db'}"
    eng = create_engine(url, future=True)
    MachineStore(eng)
    with eng.begin() as c:  # a database made before this change had neither table
        c.execute(text("DROP TABLE machines"))
        c.execute(text("DROP TABLE harvest_bookings"))
    assert not {"machines", "harvest_bookings"} & set(inspect(eng).get_table_names())
    with TestClient(create_app(url, price_book=PriceBook(DEMO_PRICES, {"maize": "test"}), ranges=FLAT,
                               voice_enabled=False, demo=True, machines=True)) as c:
        assert {"machines", "harvest_bookings"} <= set(inspect(create_engine(url)).get_table_names())
        assert c.post("/api/demo/session").json()["machine"]["mandi"] == "Davangere"


# ------------------------------------------------------------------ the role is off unless it is switched on

def test_the_machine_role_is_off_by_default_and_nothing_of_it_is_reachable(tmp_path, monkeypatch):
    """Final spec, 16 Dec 2026: the harvest machine owner role is kept in the code and switched off. Off means no
    route, no key, no role in /api/meta, and a sale that runs exactly as before."""
    monkeypatch.delenv("BELE_HARVEST_MACHINES", raising=False)
    off = create_app(f"sqlite:///{tmp_path / 'off.db'}", price_book=PriceBook(DEMO_PRICES, {"maize": "test"}),
                     ranges=FLAT, voice_enabled=False, demo=True)
    with TestClient(off) as c:
        s = c.post("/api/demo/session").json()
        assert "machine_key" not in s and "machine" not in s
        meta = c.get("/api/meta").json()
        assert "machine" not in meta["roles"] and meta["features"] == {"harvest_machines": False}
        op = {"authorization": f"Bearer {s['operator_key']}"}
        forged = {"authorization": "Bearer " + off.state.keys.issue("machine", "M0001")}
        for method, path, who in (("post", "/api/operator/machines", op), ("get", "/api/machine/me", forged),
                                  ("get", "/api/machine/bookings", forged), ("get", "/api/harvest/machines", op),
                                  ("post", "/api/harvest/bookings", op)):
            r = getattr(c, method)(path, headers=who, **({"json": {}} if method == "post" else {}))
            assert r.status_code in (404, 405), (path, r.status_code)
    monkeypatch.setenv("BELE_HARVEST_MACHINES", "1")
    on = create_app(f"sqlite:///{tmp_path / 'on.db'}", price_book=PriceBook(DEMO_PRICES, {"maize": "test"}),
                    ranges=FLAT, voice_enabled=False, demo=True)
    with TestClient(on) as c:
        assert "machine_key" in c.post("/api/demo/session").json()
        assert c.get("/api/meta").json()["features"] == {"harvest_machines": True}
