"""L4b, transport with held payments (levels/escrow): vehicles by form or by voice, the double-entry ledger beside the
slip, deposit, proof at pickup and drop, release on delivery, no-show with forfeit and automatic rebook, the buyer's
late cancellation, return loads, privacy. Voice off and no key: every AI part runs in the labelled fallback, except
where a fake model is put in its place to show its figures are checked by code."""
from __future__ import annotations

import json
import re
from datetime import date, datetime, timedelta
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from hypothesis import given, settings
from hypothesis import strategies as hs
from test_api import CANARY_DUES, CANARY_NAME, CANARY_PHONE, FLAT
from test_roles import FARMER_CANARY, H, Stage

from bele import constants as C
from bele.adapters.simulated import PriceBook
from bele.api.app import create_app
from bele.levels._ai import AI, Meter
from bele.levels.escrow import ledger as L
from bele.levels.escrow import params as P
from bele.levels.escrow.store import EscrowStore
from bele.wiring import DEMO_PRICES

JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 600
DAVANGERE = (14.464, 75.922)
SHIMOGA = (13.930, 75.568)


@pytest.fixture()
def st(tmp_path):
    app = create_app(f"sqlite:///{tmp_path / 'escrow.db'}", price_book=PriceBook(DEMO_PRICES, {"maize": "test"}),
                     ranges=FLAT, voice_enabled=False, demo=True)
    with TestClient(app) as c:
        app.state.escrow.proof_dir = tmp_path / "proof"
        yield Stage(c)


def today(st) -> date:
    return st.app.state.clock.now().date()


def fleet(st, name="Velu Fleet", rate=20.0, fare=500.0, cap=70.0, days=(-1, 30), mandi="Davangere") -> dict:
    """A transporter registered by the Cafe who lists one vehicle by the form."""
    t = st.register(name, mandi=mandi)
    k = H(t["transporter_key"])
    d0 = today(st)
    r = st.c.post("/api/transporter/vehicles", headers=k, json={
        "kind": "LCV", "capacity_qtl": cap, "mandi": mandi, "rate_per_km_rupees": rate, "min_fare_rupees": fare,
        "free_from": str(d0 + timedelta(days=days[0])), "free_to": str(d0 + timedelta(days=days[1]))})
    assert r.status_code == 200, r.text
    return {**t, "key": k, "vehicle": r.json()}


def ledger(st) -> list[L.Entry]:
    return st.app.state.escrow.sync()


def sold_with_fleet(st, **kw):
    """A lot sold to the demo buyer, its job accepted by a transporter with a listed vehicle."""
    f = fleet(st, **kw)
    cid = st.list_lot()
    st.sell(cid)
    jobs = st.jobs(f["key"])["jobs"]
    assert len(jobs) == 1, jobs
    r = st.c.post(f"/api/transporter/jobs/{jobs[0]['job_id']}/accept", headers=f["key"])
    assert r.status_code == 200, r.text
    return f, cid, r.json()


def proof(st, f, jid, kind, where=DAVANGERE, photo=JPEG, **extra):
    data = {"kind": kind, "lat": str(where[0]), "lon": str(where[1]), **extra}
    if kind == "pickup":
        data.setdefault("weighbridge_slip", "WB-2231")
    return st.c.post(f"/api/transporter/jobs/{jid}/proof", headers=f["key"], data=data,
                     files={"photo": ("p.jpg", photo, "image/jpeg")})


def bal(entries, acct) -> int:
    return L.balances(entries).get(acct, 0)


# ---------------------------------------------------------------- the default sale: ledger beside the slip

def test_a_default_sale_gets_a_balanced_ledger_and_the_slip_is_untouched(st):
    cid = st.list_lot()
    st.sell(cid)
    v = st.view(cid)
    hire = v.truck["transport_paise"]
    job = st.jobs()["jobs"][0]
    assert job["money"]["money_secured"] is True and job["money"]["secured_paise"] == hire
    assert job["money"]["held_payments"] is False and job["money"]["deposit_paise"] is None  # demo transporter: no vehicle
    st.advance(60 * C.PICKUP_LEAD_HOURS + 1)
    st.reply(cid, {"intent": "yes"})
    v = st.view(cid)
    assert v.state.value == "paid"
    es = ledger(st)
    assert L.check(es) == []
    assert bal(es, f"settlement:{cid}") == 0  # pay-in = freight + slip + any refund
    assert bal(es, "standby") == hire == next(p["paise"] for p in v.settlement["payouts"] if p["to"] == "transporter")
    assert bal(es, f"slip:{cid}") == v.settlement["gross_paise"] - hire
    assert not [e for e in v.events if e.type.startswith(("buyer_cancelled",)) or e.actor == "system:escrow"]


def test_the_ledger_is_written_once_and_a_restart_recomputes_the_same(st):
    cid = st.list_lot()
    st.sell(cid)
    st.advance(60 * C.PICKUP_LEAD_HOURS + 1)
    es = ledger(st)
    esc = st.app.state.escrow
    assert esc.store.post(esc.computed(), esc.clock.now()) == {"posted": 0, "conflicts": 0}
    hold = next(e for e in es if e.kind == "hire_released")  # the freight hold, released to the standby truck
    evil = L.Entry("evil", hold.at, hold.src, "buyer:X", hold.amount, "freight_back", release_of=hold.src, group="other")
    assert esc.store.post([evil], esc.clock.now()) == {"posted": 0, "conflicts": 1}  # a second release never lands
    again = EscrowStore(st.agent.store.engine)  # a restart on the same database
    assert [e.entry_id for e in again.entries()] == [e.entry_id for e in es]
    assert sorted(e.entry_id for e in esc.computed()) == sorted(e.entry_id for e in es)
    assert L.check(again.entries()) == []


# ---------------------------------------------------------------- vehicles: form, voice, read-back, confirm

def test_vehicle_form_checks_its_fields(st):
    t = st.register("Form Co")
    k = H(t["transporter_key"])
    good = {"kind": "LCV", "capacity_qtl": 70, "mandi": "Davangere", "rate_per_km_rupees": 30, "min_fare_rupees": 1500,
            "free_from": "2026-12-01", "free_to": "2027-01-31"}
    for bad in ({"kind": "rocket"}, {"mandi": "Mumbai"}, {"capacity_qtl": 0}, {"capacity_qtl": 5000},
                {"rate_per_km_rupees": 900}, {"free_to": "2026-11-01"}):
        assert st.c.post("/api/transporter/vehicles", headers=k, json={**good, **bad}).status_code == 422, bad
    r = st.c.post("/api/transporter/vehicles", headers=k, json=good).json()
    assert r["rate_per_km_paise"] == 3000 and r["min_fare_paise"] == 150000 and r["source"] == "form"
    assert [v["vehicle_id"] for v in st.c.get("/api/transporter/vehicles", headers=k).json()["vehicles"]] == [r["vehicle_id"]]
    for who in (st.buyer, st.op, st.demo, {}):
        assert st.c.post("/api/transporter/vehicles", headers=who, json=good).status_code in (401, 403)
    assert st.c.get("/api/transporter/vehicles", headers=st.tr).json()["vehicles"] == []  # his own only


def test_vehicle_by_text_in_fallback_is_read_back_and_saved_only_on_confirm(st):
    t = st.register("Voice Co")
    k = H(t["transporter_key"])
    r = st.c.post("/api/transporter/vehicles/draft", headers=k, json={
        "text": "my LCV carries 7 tonne, based at Harihara, 28 rupees per km, minimum 1200, free 2026-12-20 to 2027-01-15",
        "lang": "kn"}).json()
    assert r["mode"] == "fallback" and r["ai"] is True and "prototype fallback" in r["note"]
    assert r["draft"] == {"kind": "LCV", "capacity_qtl": 70.0, "mandi": "Harihara", "rate_per_km_rupees": 28.0,
                          "min_fare_rupees": 1200.0, "free_from": "2026-12-20", "free_to": "2027-01-15"}
    assert r["missing"] == [] and "28" in r["read_back"]["text"] and r["read_back"]["en"].endswith("Is this right?")
    assert re.search("[ಀ-೿]", r["read_back"]["text"])  # read back in Kannada
    assert st.c.get("/api/transporter/vehicles", headers=k).json()["vehicles"] == []  # nothing saved yet
    v = st.c.post(f"/api/transporter/vehicles/draft/{r['draft_id']}/confirm", headers=k, json={}).json()
    assert v["source"] == "voice_text" and v["rate_per_km_paise"] == 2800 and v["said"]["lang"] == "kn"
    again = st.c.post(f"/api/transporter/vehicles/draft/{r['draft_id']}/confirm", headers=k, json={})
    assert again.status_code == 409
    assert st.c.post(f"/api/transporter/vehicles/draft/{r['draft_id']}/confirm", headers=st.tr, json={}).status_code == 404


def test_a_missing_field_is_asked_back_and_must_be_filled_before_confirm(st):
    k = H(st.register("Half Co")["transporter_key"])
    r = st.c.post("/api/transporter/vehicles/draft", headers=k, json={"text": "tractor trolley at Honnali", "lang": "te"}).json()
    assert set(r["missing"]) == {"capacity_qtl", "rate_per_km_rupees", "min_fare_rupees", "free_from", "free_to"}
    assert re.search("[ఀ-౿]", r["read_back"]["text"])  # the ask-back in Telugu
    bad = st.c.post(f"/api/transporter/vehicles/draft/{r['draft_id']}/confirm", headers=k, json={"capacity_qtl": 40})
    assert bad.status_code == 422 and "free_from" in bad.json()["error"]["missing"]
    ok = st.c.post(f"/api/transporter/vehicles/draft/{r['draft_id']}/confirm", headers=k, json={
        "capacity_qtl": 40, "rate_per_km_rupees": 18, "min_fare_rupees": 600, "free_from": "2026-12-20",
        "free_to": "2027-02-01"})
    assert ok.status_code == 200 and ok.json()["kind"] == "tractor trolley"



def test_a_figure_no_vehicle_can_have_is_left_out_and_a_bad_fill_reads_as_one_line(st):
    k = H(st.register("Big Co")["transporter_key"])
    r = st.c.post("/api/transporter/vehicles/draft", headers=k, json={
        "text": "LCV 5000 quintal, Davangere, 999 rupees a km, minimum 1500, free 2026-12-20 to 2027-01-15",
        "lang": "en"}).json()
    assert set(r["out_of_range"]) == {"capacity_qtl", "rate_per_km_rupees"}
    assert r["draft"]["capacity_qtl"] is None and r["draft"]["rate_per_km_rupees"] is None
    assert {"capacity_qtl", "rate_per_km_rupees"} <= set(r["missing"])  # asked for again, not refused at confirm
    bad = st.c.post(f"/api/transporter/vehicles/draft/{r['draft_id']}/confirm", headers=k,
                    json={"capacity_qtl": 70, "rate_per_km_rupees": 999})
    e = bad.json()["error"]
    assert bad.status_code == 422 and e["code"] == "INVALID_INPUT"
    assert e["message"].startswith("rate_per_km_rupees:") and "pydantic" not in e["message"] and "\n" not in e["message"]
    ok = st.c.post(f"/api/transporter/vehicles/draft/{r['draft_id']}/confirm", headers=k,
                   json={"capacity_qtl": 70, "rate_per_km_rupees": 30})
    assert ok.status_code == 200 and ok.json()["capacity_qtl"] == 70

class FakeGemini:
    models, last_model, on_usage = ("fake-model",), None, None

    def __init__(self, reply):
        self.reply = reply

    def _call(self, models, body, try_timeout=None):
        self.last_model = models[0]
        return {"candidates": [{"content": {"parts": [{"text": json.dumps(self.reply)}]}}],
                "usageMetadata": {"promptTokenCount": 50, "candidatesTokenCount": 20}}


def test_a_live_model_figure_not_in_his_words_is_dropped_and_asked_back(st):
    k = H(st.register("Model Co")["transporter_key"])
    st.app.state.escrow.ctx.ai = AI(Meter(st.agent.store.engine), FakeGemini({
        "transcript": "LCV 70 quintal Davangere 30 per km minimum 1500 free 2026-12-20 to 2027-01-15",
        "kind": "LCV", "capacity_qtl": 70, "mandi": "Davangere", "rate_per_km_rupees": 45, "min_fare_rupees": 1500,
        "free_from": "2026-12-20", "free_to": "2027-01-15"}))
    r = st.c.post("/api/transporter/vehicles/draft", headers=k, json={
        "text": "LCV 70 quintal Davangere 30 per km minimum 1500 free 2026-12-20 to 2027-01-15"}).json()
    assert r["mode"] == "live" and r["model"] == "fake-model"
    assert r["draft"]["rate_per_km_rupees"] is None and r["not_in_your_words"] == ["rate_per_km_rupees"]
    assert r["missing"] == ["rate_per_km_rupees"]


def test_audio_without_a_key_asks_him_to_type_it(st):
    k = H(st.register("Audio Co")["transporter_key"])
    r = st.c.post("/api/transporter/vehicles/draft/audio", headers=k, data={"lang": "hi"},
                  files={"audio": ("a.webm", b"\x1aE\xdf\xa3" + b"\x00" * 100, "audio/webm")}).json()
    assert r["mode"] == "fallback" and r["draft"] is None and r["draft_id"] is None and "type it" in r["hint"]


# ---------------------------------------------------------------- F6: his rate filters, the hire never moves

def test_his_posted_rate_only_filters_the_board_and_the_hire_is_the_jobs_figure(st):
    cid = st.list_lot()
    st.sell(cid)
    hire = st.view(cid).truck["transport_paise"]
    dear = fleet(st, "Dear Co", rate=150.0, fare=50_000.0)
    cheap = fleet(st, "Cheap Co", rate=5.0, fare=100.0)
    small = fleet(st, "Small Co", cap=10.0)
    later = fleet(st, "Later Co", days=(10, 40))
    assert st.jobs(dear["key"])["jobs"] == [] and st.jobs(small["key"])["jobs"] == [] and st.jobs(later["key"])["jobs"] == []
    j = st.jobs(cheap["key"])["jobs"][0]
    assert j["hire_paise"] == hire and j["money"]["deposit_paise"] == L.deposit_for(hire)
    assert st.c.post(f"/api/transporter/jobs/{j['job_id']}/accept", headers=dear["key"]).status_code == 409
    a = st.c.post(f"/api/transporter/jobs/{j['job_id']}/accept", headers=cheap["key"]).json()
    assert a["hire_paise"] == hire and st.view(cid).truck["transport_paise"] == hire  # his accept moved nothing


# ---------------------------------------------------------------- deposit, proof, release on delivery

def test_deposit_proof_and_release_on_delivery(st):
    f, cid, acc = sold_with_fleet(st)
    jid, hire = acc["job_id"], acc["hire_paise"]
    dep = L.deposit_for(hire)
    assert acc["money"] == {"money_secured": True, "secured_paise": hire, "held_payments": True, "deposit_paise": dep,
                            "deposit": "held", "hire_released_paise": 0, "waiting_for": "pickup_proof", "simulated": True}
    es = ledger(st)
    assert bal(es, f"wallet:{f['transporter_id']}") == -dep and L.check(es) == []
    # the slot comes with no proof: the lot waits inside the grace period instead of loading
    st.advance(60 * C.PICKUP_LEAD_HOURS + 1)
    assert st.view(cid).state.value == "sell_arranging"
    assert proof(st, f, jid, "drop").status_code == 409  # not loaded yet
    r = proof(st, f, jid, "pickup", seal="QR:P123|S1|13.5|hmac")
    assert r.status_code == 200, r.text
    assert r.json()["seal_check"].startswith("not verified") and r.json()["weighbridge_slip"] == "WB-2231"
    v = st.view(cid)
    assert v.state.value == "awaiting_payout_ok"  # loaded on his proof, slip drawn as before
    s = v.settlement
    assert next(p["paise"] for p in s["payouts"] if p["to"] == "transporter") == hire
    assert sum(p["paise"] for p in s["payouts"]) == s["gross_paise"]
    assert st.jobs(f["key"]) and st.schedule(f["key"])["jobs"][0]["money"]["waiting_for"] == "drop_proof"
    assert proof(st, f, jid, "drop", where=SHIMOGA).status_code == 400  # far from the destination mandi
    assert proof(st, f, jid, "drop").status_code == 200
    es = ledger(st)
    assert bal(es, f"transporter:{f['transporter_id']}") == 0  # the buyer has not confirmed: still held
    assert st.schedule(f["key"])["jobs"][0]["money"]["waiting_for"] == "buyer_confirm"
    lot = st.app.state.keys.public_lot_id(cid)
    mine = st.c.get("/api/escrow/buyer", headers=st.buyer).json()["lots"]
    assert mine[0]["confirm_drop_needed"] is True
    assert st.c.post(f"/api/escrow/buyer/{lot}/delivered", headers=st.buyer).json()["confirmed"] is True
    es = ledger(st)
    assert bal(es, f"transporter:{f['transporter_id']}") == hire
    assert bal(es, f"wallet:{f['transporter_id']}") == 0  # deposit back
    assert L.check(es) == []
    st.reply(cid, {"intent": "yes"})
    es = ledger(st)
    assert st.view(cid).state.value == "paid" and bal(es, f"settlement:{cid}") == 0 and L.check(es) == []
    sc = st.c.get("/api/transporter/ledger", headers=f["key"]).json()["reliability"]
    assert sc["score"] == 100 and sc["counts"]["delivered"] == 1


def test_a_payout_released_before_the_drop_proof_leaves_the_job_open_for_it(st):
    """The farmer may release his own money as soon as the slip is read, before the transporter has posted the drop.
    The slip then names the truck line, but under held payments the hire is still in its hold: the job must not read
    "paid" (the screen offers the drop proof only on a job that is not), and the drop proof, the buyer's confirm, the
    hire and the deposit all still go through afterwards."""
    f, cid, acc = sold_with_fleet(st)
    jid, hire = acc["job_id"], acc["hire_paise"]
    st.advance(60 * C.PICKUP_LEAD_HOURS + 1)
    assert proof(st, f, jid, "pickup").status_code == 200
    st.reply(cid, {"intent": "yes"})  # the farmer's yes to the payout, with no drop proof yet
    assert st.view(cid).state.value == "paid"
    j = st.schedule(f["key"])["jobs"][0]
    assert j["status"] == "picked_up" and j["payout"] == {"expected_paise": hire, "paid_paise": 0, "paid": False,
                                                           "simulated": True}
    assert j["money"]["deposit"] == "held" and j["money"]["waiting_for"] == "drop_proof"
    assert proof(st, f, jid, "drop").status_code == 200
    assert st.schedule(f["key"])["jobs"][0]["money"]["waiting_for"] == "buyer_confirm"
    lot = st.app.state.keys.public_lot_id(cid)
    assert st.c.post(f"/api/escrow/buyer/{lot}/delivered", headers=st.buyer).json()["confirmed"] is True
    j = st.schedule(f["key"])["jobs"][0]
    assert j["status"] == "paid" and j["payout"]["paid"] is True and j["payout"]["paid_paise"] == hire
    assert j["money"]["deposit"] == "returned" and j["money"]["hire_released_paise"] == hire
    es = ledger(st)
    assert bal(es, f"transporter:{f['transporter_id']}") == hire and bal(es, f"wallet:{f['transporter_id']}") == 0
    assert L.check(es) == []


def test_proof_photo_rules(st):
    f, cid, acc = sold_with_fleet(st)
    jid = acc["job_id"]
    assert proof(st, f, jid, "pickup").status_code == 409  # more than two hours before the slot
    st.advance(60 * (C.PICKUP_LEAD_HOURS - P.PROOF_EARLY_HOURS) + 1)
    assert proof(st, f, jid, "pickup", photo=b"not an image").status_code == 400
    assert proof(st, f, jid, "pickup", photo=JPEG + b"\x00" * P.PROOF_MAX_BYTES).status_code == 400
    assert proof(st, f, jid, "pickup", where=(28.6, 77.2)).status_code == 400  # Delhi
    assert proof(st, f, jid, "pickup", weighbridge_slip="").status_code == 400
    assert proof(st, f, jid, "launch").status_code == 400
    other = fleet(st, "Other Co")
    assert proof(st, other, jid, "pickup").status_code == 404
    assert proof(st, f, jid, "pickup").status_code == 200
    assert st.view(cid).state.value == "sell_arranging"  # proof early: loads at the slot, not before
    assert st.app.state.escrow.store.proofs(st.app.state.transport_api.by_job_id()[jid][0])[0]["photo_bytes"] == len(JPEG)


# ---------------------------------------------------------------- no-show: forfeit, score, automatic rebook

def _forfeit_checks(st, f, cid, dep, key_en):
    v = st.view(cid)
    t = [e.type for e in v.events]
    cancel = next(e for e in v.events if e.type == "truck_cancelled")
    assert cancel.actor == "system:escrow" and cancel.data["no_show"] is True
    i = t.index("truck_cancelled")
    assert t[i - 1] == "recovery" and t[i + 1] == "truck_booked"  # the existing rebook path
    assert v.truck.get("transporter_id") is None and v.truck["booking_id"] != cancel.data["booking_id"]
    es = ledger(st)
    farmer = bal(es, f"farmer:{cid}")
    buyer_id = next(e.actor for e in v.events if e.type == "funds_received").split(":")[1]
    to_buyer = sum(e.amount for e in es if e.kind == "deposit_forfeit" and e.dst == f"buyer:{buyer_id}")
    assert farmer + to_buyer == dep and to_buyer > 0
    assert farmer == int(round(dep * P.FORFEIT_TO_FARMER_PCT))
    said = [e for e in v.events if e.type == "said" and e.data.get("escrow") == "deposit_compensation"]
    assert len(said) == 1 and f"{farmer / 100:,.0f} rupees" in said[0].data["en"] and key_en in said[0].data["en"]
    assert L.check(es) == []
    lg = st.c.get("/api/transporter/ledger", headers=f["key"]).json()
    assert lg["reliability"]["score"] == P.SCORE_START + P.SCORE_NO_SHOW
    assert any(r["what"].startswith("deposit forfeited") and r["amount_paise"] == dep for r in lg["rows"])
    return v


def test_no_pickup_proof_by_slot_plus_grace_is_a_no_show(st):
    f, cid, acc = sold_with_fleet(st)
    dep = acc["money"]["deposit_paise"]
    st.advance(60 * C.PICKUP_LEAD_HOURS + P.NO_SHOW_GRACE_MIN - 5)
    assert st.view(cid).truck.get("transporter_id") == f["transporter_id"]  # still inside the grace period
    st.advance(10)
    _forfeit_checks(st, f, cid, dep, "did not come")
    st.advance(60 * C.PICKUP_LEAD_HOURS + 1)  # the standby truck loads; the sale still pays, slip as always
    st.reply(cid, {"intent": "yes"})
    v = st.view(cid)
    assert v.state.value == "paid" and sum(p["paise"] for p in v.settlement["payouts"]) == v.settlement["gross_paise"]
    es = ledger(st)
    assert bal(es, f"settlement:{cid}") == 0 and L.check(es) == []


def test_the_demo_control_triggers_a_no_show_now(st):
    f, cid, acc = sold_with_fleet(st)
    body = {"job_id": acc["job_id"]}
    assert st.c.post("/api/demo/escrow/no-show", json=body, headers=f["key"]).status_code == 403
    assert st.c.post("/api/demo/escrow/no-show", json={"job_id": "JNOPE"}, headers=st.demo).status_code == 404
    r = st.c.post("/api/demo/escrow/no-show", json=body, headers=st.demo)
    assert r.status_code == 200 and r.json()["no_show"] is True
    _forfeit_checks(st, f, cid, acc["money"]["deposit_paise"], "did not come")
    assert st.c.post("/api/demo/escrow/no-show", json=body, headers=st.demo).status_code == 409


def test_a_late_cancel_forfeits_and_an_early_one_returns_the_deposit(st):
    f, cid, acc = sold_with_fleet(st)
    st.c.post(f"/api/transporter/jobs/{acc['job_id']}/cancel", headers=f["key"]).raise_for_status()  # 6 h before
    es = ledger(st)
    assert bal(es, f"wallet:{f['transporter_id']}") == 0 and bal(es, f"farmer:{cid}") == 0
    assert st.c.get("/api/transporter/ledger", headers=f["key"]).json()["reliability"]["score"] == 95
    j2 = st.jobs(f["key"])["jobs"][0]
    st.c.post(f"/api/transporter/jobs/{j2['job_id']}/accept", headers=f["key"]).raise_for_status()
    st.advance(60 * (C.PICKUP_LEAD_HOURS - P.TRANSPORTER_LATE_CANCEL_HOURS) + 1)
    st.c.post(f"/api/transporter/jobs/{j2['job_id']}/cancel", headers=f["key"]).raise_for_status()
    es = ledger(st)
    dep = j2["money"]["deposit_paise"]
    assert bal(es, f"farmer:{cid}") == int(round(dep * P.FORFEIT_TO_FARMER_PCT)) and L.check(es) == []
    said = [e for e in st.view(cid).events if e.data.get("escrow") == "deposit_compensation"]
    assert len(said) == 1 and "last moment" in said[0].data["en"]
    assert st.c.get("/api/transporter/ledger", headers=f["key"]).json()["reliability"]["score"] == 70


def test_a_low_score_cannot_accept_until_the_cafe_reviews(st):
    f = fleet(st)
    for n in range(2):
        cid = st.list_lot(phone=f"98000001{n:02d}", cluster="Mayakonda")
        st.sell(cid)
        j = st.jobs(f["key"])["jobs"][0]
        st.c.post(f"/api/transporter/jobs/{j['job_id']}/accept", headers=f["key"]).raise_for_status()
        st.c.post("/api/demo/escrow/no-show", json={"job_id": j["job_id"]}, headers=st.demo).raise_for_status()
    assert st.c.get("/api/transporter/ledger", headers=f["key"]).json()["reliability"]["score"] == 50
    cid = st.list_lot(phone="9800000199", cluster="Mayakonda")
    st.sell(cid)
    js = [j for j in st.jobs(f["key"])["jobs"]]
    st.c.post(f"/api/transporter/jobs/{js[0]['job_id']}/accept", headers=f["key"]).raise_for_status()
    st.c.post("/api/demo/escrow/no-show", json={"job_id": js[0]["job_id"]}, headers=st.demo).raise_for_status()
    j = st.jobs(f["key"])["jobs"][0]
    r = st.c.post(f"/api/transporter/jobs/{j['job_id']}/accept", headers=f["key"])
    assert r.status_code == 409 and r.json()["error"]["code"] == "LOW_SCORE"


# ---------------------------------------------------------------- the buyer's late cancellation

def test_buyer_cancel_after_a_registered_accept_pays_the_transporter_a_stated_part(st):
    f, cid, acc = sold_with_fleet(st)
    hire, lot = acc["hire_paise"], st.app.state.keys.public_lot_id(cid)
    paid = int(st.view(cid).funds["amount_paise"])
    assert st.c.post(f"/api/escrow/buyer/{lot}/cancel", headers=H(f["transporter_key"])).status_code == 403
    r = st.c.post(f"/api/escrow/buyer/{lot}/cancel", headers=st.buyer).json()
    charge = int(round(hire * P.BUYER_CANCEL_KEEP_PCT))
    assert (r["charge_paise"], r["refund_paise"], r["paid_in_paise"]) == (charge, paid - charge, paid)
    v = st.view(cid)
    assert v.state.value == "awaiting_farmer" and v.chosen is None
    assert next(e for e in v.events if e.type == "funds_refunded").data["amount_paise"] == paid - charge
    es = ledger(st)
    assert bal(es, f"transporter:{f['transporter_id']}") == charge and bal(es, f"settlement:{cid}") == 0
    assert bal(es, f"wallet:{f['transporter_id']}") == 0 and L.check(es) == []  # deposit back: not his fault
    # with the seller level mounted the standby offer is read out after it, so the line is among the last few
    assert any("cancelled after paying in" in e.data["en"] for e in [e for e in v.events if e.type == "said"][-4:])
    assert st.c.post(f"/api/escrow/buyer/{lot}/cancel", headers=st.buyer).status_code == 404  # no longer his lot


def test_buyer_cancel_with_only_the_standby_truck_costs_him_nothing(st):
    cid = st.list_lot()
    st.sell(cid)
    lot = st.app.state.keys.public_lot_id(cid)
    r = st.c.post(f"/api/escrow/buyer/{lot}/cancel", headers=st.buyer).json()
    assert r["charge_paise"] == 0 and r["refund_paise"] == r["paid_in_paise"]
    es = ledger(st)
    assert bal(es, f"settlement:{cid}") == 0 and bal(es, "standby") == 0 and L.check(es) == []


# ---------------------------------------------------------------- return loads

def test_return_loads_list_paid_jobs_near_the_drop_later(st):
    f, cid, acc = sold_with_fleet(st)
    assert st.c.get("/api/transporter/return-loads", headers=f["key"]).json()["jobs"] == []
    st.advance(60 * C.PICKUP_LEAD_HOURS - 60)
    proof(st, f, acc["job_id"], "pickup").raise_for_status()
    st.advance(61)
    proof(st, f, acc["job_id"], "drop").raise_for_status()
    nxt = st.list_lot(phone="9800000077", cluster="Anagodu")
    st.sell(nxt)
    rl = st.c.get("/api/transporter/return-loads", headers=f["key"]).json()
    assert rl["after_drop"]["job_id"] == acc["job_id"] and rl["after_drop"]["mandi"] == "Davangere"
    assert len(rl["jobs"]) == 1 and rl["jobs"][0]["pickup"]["village_cluster"] == "Anagodu"
    assert "saving" not in json.dumps(rl).lower() and "fuel" not in json.dumps(rl).lower()


# ---------------------------------------------------------------- privacy

def _tokens(text: str, words) -> list[str]:
    return [w for w in words if re.search(r"(?<![A-Za-z0-9])" + re.escape(str(w)) + r"(?![A-Za-z0-9])", text)]


def test_privacy_canary_his_ledger_and_screens_hold_only_his_hire_and_deposit(st):
    f, cid, acc = sold_with_fleet(st)
    st.advance(60 * C.PICKUP_LEAD_HOURS - 60)
    proof(st, f, acc["job_id"], "pickup").raise_for_status()
    st.advance(61)
    proof(st, f, acc["job_id"], "drop").raise_for_status()
    st.c.post(f"/api/escrow/buyer/{st.app.state.keys.public_lot_id(cid)}/delivered", headers=st.buyer).raise_for_status()
    st.reply(cid, {"intent": "yes"})
    v = st.view(cid)
    seen = [st.c.get(p, headers=f["key"]).text for p in ("/api/transporter/ledger", "/api/transporter/vehicles",
                                                         "/api/transporter/return-loads", "/api/transporter/schedule",
                                                         "/api/transporter/jobs")]
    text = "\n".join(seen)
    words = [CANARY_NAME, FARMER_CANARY, CANARY_PHONE, cid, v.farmer_id, st.app.state.keys.public_lot_id(cid),
             "Shiva Agro", "T01"] + [b["buyer_id"] for b in v.bids] + [b["buyer_name"] for b in v.bids]
    assert _tokens(text, words) == []
    assert not [acct for acct in ("settlement:", "slip:", "farmer:", "buyer:", "freight_hold:") if acct in text]
    s = v.settlement
    forbidden = {s["gross_paise"], s["farmer_paise"], s["dues_total_paise"], CANARY_DUES * 100,
                 *[p["paise"] for p in s["payouts"] if p["to"] != "transporter"],
                 *[int(round(b["price_per_qtl"] * 100)) for b in v.bids]} - {0}
    # his own hire and deposit are his to see. A simulated bid of exactly Rs 1,500 a quintal is 150000 paise, the same
    # number as his Rs 1,500 hire: that coincidence failed about one run in twelve (17 Dec 2026). A figure equal to
    # one of his own ledger amounts is therefore not a leak
    forbidden -= {r["amount_paise"] for r in st.c.get("/api/transporter/ledger", headers=f["key"]).json()["rows"]}
    # whole numbers only: a run of digits inside a random hex id is not a figure (seen once in a full run)
    nums = {int(x) for x in re.findall(r"(?<![\w.])\d{3,}(?![\w.])", text)}
    assert not (forbidden & nums), forbidden & nums
    # the Cafe and the buyer: no case id, no farmer, no slip figure for the Cafe
    cafe = st.c.get("/api/escrow/summary", headers=st.op)
    assert cafe.status_code == 200 and cafe.json()["ledger_ok"] is True
    assert _tokens(cafe.text, [cid, v.farmer_id, CANARY_NAME] + [str(x) for x in forbidden]) == []
    buyer = st.c.get("/api/escrow/buyer", headers=st.buyer)
    assert _tokens(buyer.text, [cid, v.farmer_id, CANARY_NAME, FARMER_CANARY, "Mayakonda", str(CANARY_DUES)]) == []
    farmer = st.c.get(f"/api/escrow/case/{cid}", headers=st.farmer[cid]).json()
    assert farmer["truck"] == "registered" and farmer["drop_proof"] is True and "Velu" not in json.dumps(farmer)


def test_who_may_call_each_escrow_endpoint(st):
    cid = st.list_lot()
    lot = st.app.state.keys.public_lot_id(cid)
    for method, url, ok_role in [("get", "/api/transporter/vehicles", "tr"), ("get", "/api/transporter/ledger", "tr"),
                                 ("get", "/api/transporter/return-loads", "tr"), ("get", "/api/escrow/buyer", "buyer"),
                                 ("get", f"/api/escrow/case/{cid}", "farmer"), ("get", "/api/escrow/summary", "op"),
                                 ("post", f"/api/escrow/buyer/{lot}/cancel", "buyer"),
                                 ("post", f"/api/escrow/buyer/{lot}/delivered", "buyer")]:
        for role, hdr in (("tr", st.tr), ("buyer", st.buyer), ("farmer", st.farmer[cid]), ("op", st.op), ("none", {})):
            r = getattr(st.c, method)(url, headers=hdr)
            if role == ok_role:
                assert r.status_code in (200, 404, 409), (url, role, r.status_code)
            else:
                assert r.status_code in (401, 403), (url, role, r.status_code)


# ---------------------------------------------------------------- the ledger rules, as a property

T0 = datetime(2026, 12, 20, 9, 0)


def _ev(seq, typ, data, actor="agent", minutes=0):
    return SimpleNamespace(seq=seq, type=typ, data=data, actor=actor, at=T0 + timedelta(minutes=seq * 10 + minutes))


@hs.composite
def lot_story(draw):
    """One lot's events, drawn: pay-in, booking, maybe a re-split, maybe a registered accept, then one ending (cancel
    and rebook, buyer cancel with a charge, refused at the gate, farmer cancels, or loaded and paid)."""
    price = draw(hs.integers(100_00, 3_000_00))
    qty = draw(hs.integers(5, 60))
    gross = price * qty
    ev, seq = [], 0

    def add(t, d, actor="agent"):
        nonlocal seq
        ev.append(_ev(seq, t, d, actor))
        seq += 1

    add("funds_received", {"amount_paise": gross}, "buyer:B7")
    reg = draw(hs.booleans())
    bookings = []
    for k in range(draw(hs.integers(1, 3))):
        b = f"TRK{k}"
        bookings.append(b)
        hire = draw(hs.integers(1, gross // 10))
        add("truck_booked", {"booking_id": b, "transport_paise": hire, "load_qtl": qty, "pickup_at": T0.isoformat(),
                             "distance_km": 20})
        if draw(hs.booleans()):
            hire = draw(hs.integers(1, hire))
            add("truck_shared", {"transport_paise": hire, "shared_with": ["LX"]})
        if reg:
            add("truck_accepted", {"booking_id": b, "transporter_id": "V1", "transporter_name": "x", "vehicle": "LCV"})
        last = k == 2 or not draw(hs.booleans())
        if not last:
            add("truck_cancelled", {"ok": False, "booking_id": b, "no_show": True}, "system:escrow")
            continue
        end = draw(hs.sampled_from(["paid", "buyer_cancel", "refused", "farmer_cancel"]))
        if end == "paid":
            add("picked_up", {"weighment_qtl": qty})
            refund = draw(hs.integers(0, gross // 50))
            add("settlement_drafted", {"buyer_refund_paise": refund, "gross_paise": gross - refund})
            add("paid_out", {"payouts": [{"to": "transporter", "paise": hire},
                                         {"to": "farmer", "paise": gross - refund - hire}]})
        elif end == "buyer_cancel":
            charge = draw(hs.integers(0, hire)) if reg else 0
            add("buyer_cancelled", {"booking_id": b, "charge_paise": charge}, "buyer:B7")
            add("truck_released", {"booking_id": b})
            add("funds_refunded", {"amount_paise": gross - charge})
            add("back_to_farmer", {})
        elif end == "refused":
            add("pickup_refused", {})
            add("funds_refunded", {"amount_paise": gross})
            add("stopped", {"reason": "wet"})
        else:
            add("truck_released", {"booking_id": b})
            add("sale_cancelled", {})
            add("funds_refunded", {"amount_paise": gross})
        return SimpleNamespace(case_id="LPROP", events=ev), bookings, reg, end
    return SimpleNamespace(case_id="LPROP", events=ev), bookings, reg, "open"


@settings(max_examples=300, deadline=None)
@given(lot_story(), hs.booleans(), hs.integers(200_00, 5_000_00))
def test_property_the_ledger_balances_and_every_hold_is_released_exactly_once(story, dropped, deposit):
    v, bookings, reg, end = story
    jobs = {b: L.Job(b, "V1", "K1", deposit, T0, T0) for b in bookings} if reg else {}
    drops = {b: L.Drop(T0 + timedelta(days=1), {"LPROP": T0 + timedelta(days=1)}) for b in bookings} if dropped else {}
    es = L.compute([v], jobs, drops)
    assert L.check(es) == []
    b = L.balances(es)
    assert sum(b.values()) == 0
    if end in ("paid", "buyer_cancel", "refused", "farmer_cancel"):
        assert b.get("settlement:LPROP", 0) == 0  # the pay-in is fully accounted for
    holds = {e.dst for e in es if e.dst.startswith(("freight_hold:", "deposit_hold:"))}
    for h in holds:
        rel = [e for e in es if e.release_of == h]
        if rel:  # released once, in full
            assert len({e.group for e in rel}) == 1 and sum(e.amount for e in rel) == sum(e.amount for e in es if e.dst == h)
    # deterministic: the same files give the same ledger, so a resync can never post twice
    assert [e.entry_id for e in L.compute([v], jobs, drops)] == [e.entry_id for e in es]
    for (cid, f, buyer, bp) in L.forfeit_split(deposit, [("A", 10.0, "B1"), ("B", 30.0, None)]):
        assert f >= 0 and bp >= 0
    assert sum(f + bp for _c, f, _b, bp in L.forfeit_split(deposit, [("A", 10.0, "B1"), ("B", 30.0, None)])) == deposit


def test_the_cancel_preview_states_the_charge_the_cancel_then_takes(st):
    """GET /api/escrow/buyer shows the charge before he confirms (L7 screen); it is the figure the cancel applies."""
    for fleet in (True, False):
        if fleet:
            _f, cid, _acc = sold_with_fleet(st)
        else:
            cid = st.list_lot()
            st.sell(cid)
        lot = st.app.state.keys.public_lot_id(cid)
        row = next(r for r in st.c.get("/api/escrow/buyer", headers=st.buyer).json()["lots"] if r["lot_id"] == lot)
        pre = row["cancel_now"]
        assert pre["possible"] is True and pre["registered_transporter"] is fleet
        r = st.c.post(f"/api/escrow/buyer/{lot}/cancel", headers=st.buyer).json()
        assert (pre["charge_paise"], pre["refund_paise"]) == (r["charge_paise"], r["refund_paise"])
        assert (pre["charge_paise"] > 0) is fleet
        row = next(r for r in st.c.get("/api/escrow/buyer", headers=st.buyer).json()["lots"] if r["lot_id"] == lot)
        assert row["cancel_now"]["possible"] is False and row["cancel_now"]["charge_paise"] is None
