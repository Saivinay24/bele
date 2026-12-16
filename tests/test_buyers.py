"""L4, the buyer level: accounts by phone and one-time code (F9), one identity per buyer, needs by voice or text with
a read-back and his yes, the buyer agent (it never bids by itself; the proposal is code), and ring-pattern flags for
the Cafe's human review (they never block). Fixed ranges, voice off: no key and no network. The live AI path runs on a
fake model, as in tests/test_levels_ai.py."""
from __future__ import annotations

import json
import math
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from test_api import CANARY_PHONE, FLAT
from test_levels_ai import FakeGemini
from test_roles import H, Stage

from bele import constants as C
from bele.adapters.simulated import PriceBook
from bele.api.app import create_app
from bele.domain.ranking import transport_per_qtl
from bele.geo import farm_to_mandi_km
from bele.levels.buyers import params as P
from bele.levels.buyers import rings as R
from bele.levels.buyers.reputation import own_standing, receipt_inputs
from bele.market import load_snapshot
from bele.wiring import DEMO_PRICES

BANK = "50100423318877"
LICENCE = "APMC/DVG/2024/0917"
CEILING = 1713.37  # his private max landed price: a canary nobody else may ever see
SNAP = {m["market"]: m["modal_price_per_qtl"] for m in load_snapshot("maize")["markets"]}


def make(tmp_path, demo=True, book=None, name="b.db"):
    pb = book or PriceBook(DEMO_PRICES, {"maize": "test"})
    return create_app(f"sqlite:///{tmp_path / name}", price_book=pb, ranges=FLAT, voice_enabled=False, demo=demo)


@pytest.fixture()
def st(tmp_path):
    with TestClient(make(tmp_path)) as c:
        yield Stage(c)


def code_for(c, role, phone):
    r = c.post("/api/accounts/otp", json={"role": role, "phone": phone})
    assert r.status_code == 200, r.text
    return c.app.state.sms.outbox[-1]["text"].split("code is ")[1][:6]


def register(c, role="buyer", phone="9811100001", name="Kotturu Grain Traders", mandi="Davangere", status=200, **kw):
    body = {"role": role, "phone": phone, "code": code_for(c, role, phone), "name": name, "mandi": mandi}
    if role == "buyer":
        body.update({"bank_account": BANK, "licence": LICENCE, "kind": "trader"})
    body.update(kw)
    r = c.post("/api/accounts/verify", json={k: v for k, v in body.items() if v is not None})
    assert r.status_code == status, r.text
    return r.json()


def op_key(app):
    return H(app.state.keys.issue("operator", "cafe-davangere-01"))


def open_lot(st, phone, mandi="Davangere", qty=20, **extra):
    body = {"lot": {"crop": "maize", "quantity_qtl": qty, "home_mandi": mandi, "village_cluster": "Mayakonda", **extra}}
    r = st.c.post("/api/cases", json=body, headers=st.person(phone))
    r.raise_for_status()
    cid = r.json()["case_id"]
    st.farmer[cid] = H(r.json()["farmer_key"])
    st.reply(cid, {"intent": "yes"})
    assert st.agent.view(cid).state.value == "bidding"
    return cid


def post_need(st, who, qty=40, week=None):
    wk = week or date.fromisoformat(st.c.get("/api/health").json()["now"][:10]).isoformat()
    r = st.c.post("/api/buyer/needs", json={"crop": "maize", "quantity_qtl": qty, "week": wk}, headers=who)
    assert r.status_code == 200, r.text
    return r.json()["need_id"]


def db_text(app) -> str:
    eng = app.state.agent.store.engine
    out = []
    with eng.connect() as c:
        for (t,) in c.execute(text("SELECT name FROM sqlite_master WHERE type='table'")):
            out += [json.dumps([str(x) for x in r]) for r in c.execute(text(f'SELECT * FROM "{t}"'))]
    return "\n".join(out)


# ---------------------------------------------------------------- accounts (F9)

def test_demo_a_buyer_self_registers_by_phone_and_code_and_gets_an_ordinary_working_key(st):
    out = register(st.c)
    assert out["status"] == "active" and out["role"] == "buyer" and out["buyer_key"] == out["key"]
    assert out["key"].startswith(f"buyer.{out['account_id']}.")
    assert out["identity"] == {"phone_last4": "0001", "bank_account_last4": "8877", "licence_last4": "0917"}
    assert "No KYC provider is connected" in out["kyc"]
    raw = json.dumps(out)
    assert BANK not in raw and LICENCE not in raw and "9811100001" not in raw
    me = st.c.get("/api/buyer/me", headers=H(out["key"]))
    assert me.status_code == 200 and me.json()["name"] == "Kotturu Grain Traders"
    assert st.c.get("/api/buyer/lots", headers=H(out["key"])).status_code == 200
    # signing in again with the same phone is the same account, no details needed
    again = st.c.post("/api/accounts/verify", json={"role": "buyer", "phone": "9811100001",
                                                    "code": code_for(st.c, "buyer", "9811100001")}).json()
    assert again["account_id"] == out["account_id"] and again["key"] == out["key"]


def test_the_code_is_on_screen_only_in_demo_mode(tmp_path):
    with TestClient(make(tmp_path, demo=True, name="d.db")) as c:
        assert "simulated_sms" in c.post("/api/accounts/otp", json={"role": "buyer", "phone": "9811100001"}).json()
    with TestClient(make(tmp_path, demo=False, name="n.db")) as c:
        r = c.post("/api/accounts/otp", json={"role": "buyer", "phone": "9811100001"}).json()
        assert "simulated_sms" not in r and r["sms_gateway"] == "simulated"
        code = c.app.state.sms.outbox[-1]["text"].split("code is ")[1][:6]
        assert code not in json.dumps(r)


def test_outside_demo_a_buyer_is_pending_and_can_do_nothing_until_the_cafe_approves(tmp_path):
    app = make(tmp_path, demo=False)
    with TestClient(app) as c:
        out = register(c)
        assert out["status"] == "pending" and "JanAI Cafe" in out["message_en"] and out["message"] != out["message_en"]
        assert out["key"] is None and out["buyer_key"] is None  # no signed key while pending
        # even a correctly signed key for the pending account is refused by every route that checks registration
        k = H(app.state.keys.issue("buyer", out["account_id"]))
        wk = date.today().isoformat()
        for method, url, body in (("get", "/api/buyer/me", None),
                                  ("get", "/api/buyer/nearby", None), ("get", "/api/buyer/won", None),
                                  ("get", "/api/buyer/supply", None), ("get", "/api/buyer/needs", None),
                                  ("get", "/api/buyer/agent", None),
                                  ("post", "/api/buyer/needs", {"crop": "maize", "quantity_qtl": 5, "week": wk}),
                                  ("post", "/api/buyer/lots/PABC/bids", {"mandi": "Davangere", "price_per_qtl": 1500,
                                                                         "quantity_qtl": 5, "payment_delay_days": 0})):
            r = getattr(c, method)(url, headers=k, **({"json": body} if body else {}))
            assert r.status_code == 403, (url, r.status_code, r.text)
        assert c.get("/api/accounts/me", headers=k).json()["status"] == "pending"
        pend = c.get("/api/operator/accounts", headers=op_key(app)).json()
        assert [a["account_id"] for a in pend] == [out["account_id"]] and pend[0]["phone_last4"] == "0001"
        assert BANK not in json.dumps(pend) and LICENCE not in json.dumps(pend)
        # only the Cafe approves
        assert c.post(f"/api/operator/accounts/{out['account_id']}/approve", headers=k).status_code == 403
        r = c.post(f"/api/operator/accounts/{out['account_id']}/approve", headers=op_key(app))
        assert r.status_code == 200 and r.json()["status"] == "active"
        assert c.post(f"/api/operator/accounts/{out['account_id']}/approve", headers=op_key(app)).status_code == 409
        assert c.get("/api/buyer/me", headers=k).status_code == 200
        # signing in again now returns the ordinary key, and it works everywhere
        again = c.post("/api/accounts/verify", json={"role": "buyer", "phone": "9811100001",
                                                     "code": code_for(c, "buyer", "9811100001")}).json()
        assert again["status"] == "active" and again["key"] == app.state.keys.issue("buyer", out["account_id"])
        assert c.get("/api/buyer/agent", headers=H(again["key"])).status_code == 200


def test_outside_demo_a_transporter_is_pending_until_approved_then_sees_his_board(tmp_path):
    app = make(tmp_path, demo=False)
    with TestClient(app) as c:
        out = register(c, role="transporter", phone="9822200002", name="Sri Ganesha Lorry Service", vehicle="10 t truck",
                       capacity_qtl=100)
        assert out["status"] == "pending" and "identity" not in out and out["transporter_key"] is None
        k = H(app.state.keys.issue("transporter", out["account_id"]))
        for url in ("/api/transporter/me", "/api/transporter/jobs", "/api/transporter/schedule"):
            assert c.get(url, headers=k).status_code == 403, url
        c.post(f"/api/operator/accounts/{out['account_id']}/approve", headers=op_key(app)).raise_for_status()
        me = c.get("/api/transporter/me", headers=k).json()
        assert (me["vehicle"], me["capacity_qtl"], me["mandi"]) == ("10 t truck", 100, "Davangere")
        assert c.get("/api/transporter/jobs", headers=k).status_code == 200


def test_a_rejected_account_stays_shut_and_frees_its_identity(tmp_path):
    app = make(tmp_path, demo=False)
    with TestClient(app) as c:
        out = register(c)
        c.post(f"/api/operator/accounts/{out['account_id']}/reject", headers=op_key(app)).raise_for_status()
        k = H(app.state.keys.issue("buyer", out["account_id"]))
        assert c.get("/api/buyer/me", headers=k).status_code == 403
        assert c.get("/api/accounts/me", headers=k).json()["status"] == "rejected"
        # the real owner of that bank account can still register
        register(c, phone="9811100009", name="Real Owner Traders")


def test_wrong_codes_lock_and_a_farmer_or_operator_role_is_refused(st):
    code_for(st.c, "buyer", "9811100001")
    for _ in range(C.OTP_MAX_TRIES):
        r = st.c.post("/api/accounts/verify", json={"role": "buyer", "phone": "9811100001", "code": "000000"})
        assert r.status_code == 403
    assert "too many" in st.c.post("/api/accounts/verify", json={"role": "buyer", "phone": "9811100001",
                                                                 "code": "000000"}).json()["error"]["message"]
    for role in ("farmer", "operator", "machine", "demo"):
        assert st.c.post("/api/accounts/otp", json={"role": role, "phone": "9811100001"}).status_code == 422


# ---------------------------------------------------------------- one identity per buyer

def test_a_duplicate_bank_account_or_licence_is_refused_409_naming_the_field_never_whose(st):
    first = register(st.c)
    r = register(st.c, phone="9811100002", name="Second Name Traders", status=409, licence="KA-LIC-77001")
    err = r["error"]
    assert (err["code"], err["field"]) == ("DUPLICATE_IDENTITY", "bank_account")
    assert first["account_id"] not in json.dumps(r) and "Kotturu" not in json.dumps(r) and BANK not in json.dumps(r)
    r = register(st.c, phone="9811100003", name="Third Name Traders", status=409, bank_account="1234 5678 9012")
    assert r["error"]["field"] == "licence"
    # spacing and case do not make a new identity
    r = register(st.c, phone="9811100004", name="Fourth Name Traders", status=409,
                 bank_account="5010 0423 3188 77", licence="kt-0001")
    assert r["error"]["field"] == "bank_account"


def test_a_cafe_registered_buyer_links_his_identity_once_and_a_phone_on_another_buyer_is_refused(st):
    ph = "9811100005"
    body = {"phone": ph, "code": code_for(st.c, "buyer", ph), "bank_account": "998877665544",
            "licence": "KA/TRD/5512"}
    r = st.c.post("/api/buyer/identity", json=body, headers=st.buyer)
    assert r.status_code == 200 and r.json()["identity"]["phone_last4"] == "0005"
    assert st.c.post("/api/buyer/identity", json=body, headers=st.buyer).status_code == 409
    other = H(st.c.post("/api/operator/buyers", json={"name": "Another Trader", "mandi": "Harihara"},
                        headers=st.op).json()["buyer_key"])
    body2 = {"phone": ph, "code": code_for(st.c, "buyer", ph), "bank_account": "111122223333", "licence": "KA/TRD/9"}
    r = st.c.post("/api/buyer/identity", json=body2, headers=other)
    assert r.status_code == 409 and r.json()["error"]["field"] == "phone"
    assert "Shiva" not in r.text and "WDEMO001" not in r.text
    # that phone now signs in as the buyer who proved it
    again = st.c.post("/api/accounts/verify", json={"role": "buyer", "phone": ph, "code": code_for(st.c, "buyer", ph)})
    assert again.json()["account_id"] == "WDEMO001"


def test_formats_are_checked_and_the_value_is_never_echoed(st):
    r = register(st.c, status=422, bank_account="12AB")
    assert "bank_account" in r["error"]["message"] and "12AB" not in r["error"]["message"]
    r = register(st.c, status=422, licence="ABCDEFG")  # no digit
    assert "licence" in r["error"]["message"] and "ABCDEFG" not in r["error"]["message"]
    assert register(st.c, status=422, bank_account=None)["error"]["code"] == "INVALID_INPUT"


def test_no_raw_identity_value_is_stored_anywhere_in_the_database(st):
    register(st.c)
    dump = db_text(st.app)
    assert BANK not in dump and LICENCE not in dump and "9811100001" not in dump
    assert "8877" in dump and "0917" in dump  # the last four characters are kept


def test_the_duplicate_name_is_refused_too(st):
    register(st.c)
    r = register(st.c, phone="9811100006", status=409, bank_account="777766665555", licence="X-123456")
    assert r["error"]["field"] == "name"


# ---------------------------------------------------------------- needs by voice or text

def test_a_typed_need_is_read_back_in_his_language_and_posted_only_on_his_yes(st):
    r = st.c.post("/api/buyer/needs/voice", data={"text": "50 quintal maize next week at 1600 rupees", "lang": "kn"},
                  headers=st.buyer)
    d = r.json()
    assert r.status_code == 200 and d["complete"] and d["mode"] == "rule" and d["ai"] is False
    this = date.fromisoformat(st.c.get("/api/health").json()["now"][:10])
    nxt = (this - timedelta(days=this.weekday()) + timedelta(weeks=1)).isoformat()
    assert d["draft"] == {"crop": "maize", "quantity_qtl": 50.0, "week_start": nxt, "iso_week": d["draft"]["iso_week"]}
    assert "ಮೆಕ್ಕೆಜೋಳ" in d["read_back"] and "50" in d["read_back"] and d["price_taken"] is False
    assert "1600" not in json.dumps(d["draft"])
    assert st.c.get("/api/buyer/needs", headers=st.buyer).json() == []  # nothing posted before his yes
    other = H(st.c.post("/api/operator/buyers", json={"name": "Another Trader", "mandi": "Harihara"},
                        headers=st.op).json()["buyer_key"])
    assert st.c.post(f"/api/buyer/needs/voice/{d['draft_id']}/confirm", json={"yes": True}, headers=other).status_code == 404
    ok = st.c.post(f"/api/buyer/needs/voice/{d['draft_id']}/confirm", json={"yes": True}, headers=st.buyer).json()
    assert ok["posted"] and ok["need"]["quantity_qtl"] == 50.0 and ok["need"]["week_start"] == nxt
    assert [n["need_id"] for n in st.c.get("/api/buyer/needs", headers=st.buyer).json()] == [ok["need"]["need_id"]]
    assert st.c.post(f"/api/buyer/needs/voice/{d['draft_id']}/confirm", json={"yes": True},
                     headers=st.buyer).status_code == 404  # once


def test_a_no_discards_the_draft_and_a_need_in_kannada_words_is_read(st):
    d = st.c.post("/api/buyer/needs/voice", data={"text": "ಈ ವಾರ 30 ಕ್ವಿಂಟಾಲ್ ಮೆಕ್ಕೆಜೋಳ ಬೇಕು", "lang": "kn"},
                  headers=st.buyer).json()
    assert d["complete"] and d["draft"]["quantity_qtl"] == 30.0 and d["draft"]["crop"] == "maize"
    r = st.c.post(f"/api/buyer/needs/voice/{d['draft_id']}/confirm", json={"yes": False}, headers=st.buyer).json()
    assert r == {"posted": False, "draft_id": d["draft_id"]}
    assert st.c.get("/api/buyer/needs", headers=st.buyer).json() == []


def test_unclear_words_or_a_recording_with_no_key_ask_again_and_guess_nothing(st):
    d = st.c.post("/api/buyer/needs/voice", data={"text": "some maize soon", "lang": "en"}, headers=st.buyer).json()
    assert not d["complete"] and d["draft_id"] is None and d["missing"] == ["quantity_qtl"]
    d = st.c.post("/api/buyer/needs/voice", files={"audio": ("n.wav", b"RIFF0000WAVE", "audio/wav")},
                  data={"lang": "te"}, headers=st.buyer).json()
    assert not d["complete"] and d["draft_id"] is None and d["mode"] == "fallback" and d["ai"] is True
    assert d["hint"].startswith("type the need") and "prototype fallback" in d["note"]


def test_the_ordinary_needs_route_still_decides_his_crops(st):
    store = H(st.c.post("/api/operator/buyers", json={"name": "Fresh Shelf Stores", "mandi": "Davangere",
                                                      "kind": "retailer"}, headers=st.op).json()["buyer_key"])
    d = st.c.post("/api/buyer/needs/voice", data={"text": "20 qtl maize", "lang": "en"}, headers=store).json()
    r = st.c.post(f"/api/buyer/needs/voice/{d['draft_id']}/confirm", json={"yes": True}, headers=store)
    assert r.status_code == 403 and "registered to buy" in r.json()["error"]["message"]


def test_live_model_reads_the_need_and_code_keeps_only_what_is_in_the_words(st):
    ai = st.app.state.ai
    ai.gemini = FakeGemini({"crop": "maize", "quantity_qtl": 40, "weeks_from_now": 1, "heard": "40 quintal maize",
                            "price_per_qtl": 1999})
    d = st.c.post("/api/buyer/needs/voice", files={"audio": ("n.wav", b"RIFF", "audio/wav")}, data={"lang": "en"},
                  headers=st.buyer).json()
    assert d["complete"] and d["mode"] == "live" and d["ai"] is True and d["draft"]["quantity_qtl"] == 40.0
    assert "1999" not in json.dumps(d)
    # the model says 400 but the words say 40: the quantity is asked back, not trusted
    ai.gemini = FakeGemini({"crop": "maize", "quantity_qtl": 400, "weeks_from_now": 0, "heard": "40 quintal maize"})
    d = st.c.post("/api/buyer/needs/voice", files={"audio": ("n.wav", b"RIFF", "audio/wav")}, data={"lang": "en"},
                  headers=st.buyer).json()
    assert not d["complete"] and d["missing"] == ["quantity_qtl"]
    # a failing model falls back to the typed reader, labelled
    ai.gemini = FakeGemini(fail=True)
    d = st.c.post("/api/buyer/needs/voice", data={"text": "25 quintal maize", "lang": "en"}, headers=st.buyer).json()
    assert d["complete"] and d["mode"] == "fallback" and d["draft"]["quantity_qtl"] == 25.0
    ai.gemini = None


# ---------------------------------------------------------------- the buyer agent

def test_the_agent_lists_matching_lots_ranked_and_proposes_nothing_without_a_ceiling(st):
    near = open_lot(st, "9500001001")
    far = open_lot(st, "9500001002", mandi="Shikaripura")
    nid = post_need(st, st.buyer)
    out = st.c.get("/api/buyer/agent", headers=st.buyer).json()
    assert out["never_bids_on_its_own"] is True and out["rank_rule"] == P.RANK_RULE
    rows = out["needs"][0]["lots"]
    pids = [r["lot_id"] for r in rows]
    assert st.app.state.keys.public_lot_id(near) == pids[0]
    assert all(r["proposal"] == {"none": "no_ceiling_set"} for r in rows)
    assert out["needs"][0]["your_max_landed_price_per_qtl"] is None and out["explanation"] is None
    assert [r["rank"] for r in rows] == list(range(1, len(rows) + 1))
    assert st.app.state.keys.public_lot_id(far) not in pids or rows[-1]["distance_km"] >= rows[0]["distance_km"]
    assert out["tracking"]["won_lots"] == "GET /api/buyer/won" and nid


def test_the_proposal_is_code_from_his_ceiling_and_the_freight_model_and_needs_his_tap(st):
    cid = open_lot(st, "9500001003")
    nid = post_need(st, st.buyer, qty=40)
    before = len(st.agent.view(cid).events)
    st.c.post("/api/buyer/agent/ceiling", json={"need_id": nid, "max_landed_price_per_qtl": 1550.0},
              headers=st.buyer).raise_for_status()
    out = st.c.get("/api/buyer/agent", headers=st.buyer).json()
    p = out["needs"][0]["lots"][0]["proposal"]
    km = round(farm_to_mandi_km("Davangere", "Davangere"), 1)
    fr = round(transport_per_qtl(km, 20), 2)
    expect = math.floor(min(1550.0 - fr, DEMO_PRICES["maize"]["Davangere"] - fr) / 5) * 5
    assert (p["price_per_qtl"], p["freight_per_qtl"], p["pickup_by_buyer"], p["quantity_qtl"]) == (expect, fr, True, 20)
    assert p["capped_by"] == "your_ceiling" and p["landed_per_qtl"] <= 1550.0 and p["computed_by"] == "code"
    assert out["explanation"]["mode"] == "rule" and f"{expect:,.0f}" in out["explanation"]["text"]
    assert len(st.agent.view(cid).events) == before  # looking never bids
    # his tap: recomputed by code, placed through the ordinary bid route
    pid = st.app.state.keys.public_lot_id(cid)
    r = st.c.post("/api/buyer/agent/place", json={"lot_id": pid, "need_id": nid}, headers=st.buyer)
    assert r.status_code == 200 and r.json()["sealed"] is True, r.text
    mine = [b for b in st.agent.view(cid).bids if b["buyer_id"] == "WDEMO001"]
    assert len(mine) == 1 and mine[0]["price_per_qtl"] == expect and mine[0]["pickup_by_buyer"] is True
    # a price from the client is refused: only the lot and the need are taken
    assert st.c.post("/api/buyer/agent/place", json={"lot_id": pid, "need_id": nid, "price_per_qtl": 9},
                     headers=st.buyer).status_code == 422


def test_a_high_ceiling_is_capped_at_the_market_and_a_far_too_low_one_proposes_nothing(st):
    open_lot(st, "9500001004")
    nid = post_need(st, st.buyer)
    st.c.post("/api/buyer/agent/ceiling", json={"need_id": nid, "max_landed_price_per_qtl": CEILING}, headers=st.buyer)
    p = st.c.get("/api/buyer/agent", headers=st.buyer).json()["needs"][0]["lots"][0]["proposal"]
    assert p["capped_by"] == "market" and p["price_per_qtl"] % 5 == 0 and p["price_per_qtl"] < CEILING
    st.c.post("/api/buyer/agent/ceiling", json={"need_id": nid, "max_landed_price_per_qtl": 500}, headers=st.buyer)
    p = st.c.get("/api/buyer/agent", headers=st.buyer).json()["needs"][0]["lots"][0]["proposal"]
    assert p == {"none": "ceiling_below_the_price_band"}
    pid = st.c.get("/api/buyer/agent", headers=st.buyer).json()["needs"][0]["lots"][0]["lot_id"]
    assert st.c.post("/api/buyer/agent/place", json={"lot_id": pid, "need_id": nid},
                     headers=st.buyer).status_code == 409
    # a ceiling on someone else's need is refused
    other = H(st.c.post("/api/operator/buyers", json={"name": "Another Trader", "mandi": "Harihara"},
                        headers=st.op).json()["buyer_key"])
    assert st.c.post("/api/buyer/agent/ceiling", json={"need_id": nid, "max_landed_price_per_qtl": 1600},
                     headers=other).status_code == 404


def test_the_private_ceiling_is_shown_to_nobody_else_ever(st):
    cid = open_lot(st, "9500001005")
    nid = post_need(st, st.buyer)
    st.c.post("/api/buyer/agent/ceiling", json={"need_id": nid, "max_landed_price_per_qtl": CEILING},
              headers=st.buyer).raise_for_status()
    assert st.c.get("/api/buyer/agent", headers=st.buyer).json()["needs"][0]["your_max_landed_price_per_qtl"] == CEILING
    pid = st.app.state.keys.public_lot_id(cid)
    st.c.post("/api/buyer/agent/place", json={"lot_id": pid, "need_id": nid}, headers=st.buyer).raise_for_status()
    other = H(st.c.post("/api/operator/buyers", json={"name": "Another Trader", "mandi": "Davangere"},
                        headers=st.op).json()["buyer_key"])
    post_need(st, other)
    st.advance(400)
    if st.agent.view(cid).state.value == "bidding":
        st.advance(400)
    st.c.post("/api/operator/ring-flags/scan", headers=st.op).raise_for_status()
    seen = []
    for who, urls in ((st.farmer[cid], [f"/api/cases/{cid}", "/api/passbook"]),
                      (other, ["/api/buyer/lots", "/api/buyer/nearby", "/api/buyer/agent", "/api/buyer/won",
                               "/api/buyer/needs", "/api/buyer/supply", "/api/accounts/me"]),
                      (st.tr, ["/api/transporter/me", "/api/transporter/jobs", "/api/transporter/schedule",
                               "/api/accounts/me"]),
                      (st.op, ["/api/cases", f"/api/cases/{cid}", "/api/operator/accounts", "/api/operator/ring-flags",
                               "/api/ai/usage"])):
        for u in urls:
            r = st.c.get(u, headers=who)
            seen.append((u, r.status_code, r.text))
    canaries = {"1713.37", "171337", "1,713"}
    hits = [(u, s) for u, s, t in seen for x in canaries if x in t]
    assert hits == [] and all(s in (200, 404) for _u, s, _t in seen), [(u, s) for u, s, _ in seen]
    # nor is it on any case event (the bid carries a price, never the ceiling)
    with st.app.state.agent.store.engine.connect() as c:
        events = "\n".join(r[0] for r in c.execute(text("SELECT data FROM events")))
    assert "1713.37" not in events and "171337" not in events


def test_model_wording_with_a_figure_code_did_not_compute_is_thrown_away(st):
    open_lot(st, "9500001006")
    nid = post_need(st, st.buyer)
    st.c.post("/api/buyer/agent/ceiling", json={"need_id": nid, "max_landed_price_per_qtl": 1550}, headers=st.buyer)
    ai = st.app.state.ai
    ai.gemini = FakeGemini({"text": "Bid 1490 a quintal, you will surely win."})
    e = st.c.get("/api/buyer/agent?lang=en", headers=st.buyer).json()["explanation"]
    assert e["mode"] == "live" and "model_text_rejected" in e and e["text"] == e["text_en"]
    p = st.c.get("/api/buyer/agent", headers=st.buyer).json()["needs"][0]["lots"][0]["proposal"]
    good = f"Bid {p['price_per_qtl']:,.0f} with your own truck; landed {p['landed_per_qtl']:,.0f}."
    ai.gemini = FakeGemini({"text": good})
    e = st.c.get("/api/buyer/agent?lang=en", headers=st.buyer).json()["explanation"]
    assert e["text"] == good and "model_text_rejected" not in e
    ai.gemini = None


# ---------------------------------------------------------------- ring-pattern flags

def ring_app(tmp_path):
    book = PriceBook({"maize": dict(SNAP)}, {"maize": "snapshot"}).merged(PriceBook(DEMO_PRICES, {}))
    return make(tmp_path, book=book, name="ring.db")


RING = ("B01", "B02", "B03", "B08")  # four simulated buyers of the Davangere taluk and its neighbours


def ring_round(st, phone, ring=True, under=30.0):
    """A lot on which the same four buyers all bid `under` rupees below each one's yard research price (S51)."""
    from bele.adapters.simulated import BUYERS

    cid = open_lot(st, phone)
    if ring:
        for b in (x for x in BUYERS if x.buyer_id in RING):
            bid = {"bid_id": f"{cid}-ring-{b.buyer_id}", "buyer_id": b.buyer_id, "buyer_name": b.name,
                   "buyer_kind": b.kind, "mandi": b.mandi, "price_per_qtl": SNAP[b.mandi] - under, "quantity_qtl": 20.0,
                   "distance_km": round(farm_to_mandi_km("Davangere", b.mandi), 1),
                   "payment_delay_days": b.payment_delay_days, "pickup_by_buyer": b.pickup, "firm": True}
            st.agent._emit(st.agent.view(cid), ("bid_received", f"buyer:{b.buyer_id}", bid, True))
    st.advance(400)
    if st.agent.view(cid).state.value == "bidding":
        st.advance(400)
    return cid


def test_s51_a_taluk_bidding_30_under_the_yard_rate_is_flagged_for_a_human_and_nothing_is_blocked(tmp_path):
    with TestClient(ring_app(tmp_path)) as c:
        st = Stage(c)
        cids = [ring_round(st, f"95000020{i:02d}") for i in range(4)]
        events = {cid: len(st.agent.view(cid).events) for cid in cids}
        r = c.post("/api/operator/ring-flags/scan", headers=st.op)
        assert r.status_code == 200 and r.json()["raised"] >= 1 and r.json()["never_blocks"] is True
        assert {cid: len(st.agent.view(cid).events) for cid in cids} == events  # a scan writes no case event
        flags = c.get("/api/operator/ring-flags", headers=st.op).json()["flags"]
        band = [f for f in flags if f["pattern"] == "tight_band_under_research"]
        assert band and set(RING) <= {b["buyer_id"] for b in band[0]["buyers"]} and len(band[0]["lots"]) == 4
        ev = band[0]["evidence"]
        assert ev["research_source"] == P.RESEARCH_SOURCE_SNAPSHOT and 1.5 < ev["median_under_research_pct"] < 2.5
        raw = json.dumps(flags)
        for cid in cids:
            assert cid not in raw
        for b in st.agent.view(cids[0]).bids:
            assert f"{b['price_per_qtl']}" not in raw  # no bid price reaches the Cafe
        # a second scan raises nothing new; a review is written by a person and blocks nothing
        assert c.post("/api/operator/ring-flags/scan", headers=st.op).json()["raised"] == 0
        rv = c.post(f"/api/operator/ring-flags/{band[0]['id']}/review", json={"outcome": "watch", "note": "call them"},
                    headers=st.op).json()
        assert (rv["status"], rv["outcome"], rv["reviewed_by"]) == ("reviewed", "watch", "cafe-davangere-01")
        assert c.post(f"/api/operator/ring-flags/{band[0]['id']}/review", json={"outcome": "ban"},
                      headers=st.op).status_code == 422
        # the rounds still ranked and a new lot still takes every bid
        assert all(st.agent.view(cid).ranking for cid in cids)
        nxt = open_lot(st, "9500002099")
        assert len(st.agent.view(nxt).bids) > 0
        st.bid(nxt)
        assert any(b["buyer_id"] == "WDEMO001" for b in st.agent.view(nxt).bids)


def test_ordinary_rounds_raise_no_band_flag(tmp_path):
    with TestClient(ring_app(tmp_path)) as c:
        st = Stage(c)
        for i in range(4):
            ring_round(st, f"95000030{i:02d}", ring=False)
        c.post("/api/operator/ring-flags/scan", headers=st.op).raise_for_status()
        flags = c.get("/api/operator/ring-flags", headers=st.op).json()["flags"]
        assert [f for f in flags if f["pattern"] == "tight_band_under_research"] == []


def test_only_the_cafe_reads_or_runs_the_ring_flags(st):
    for who in (st.buyer, st.tr):
        assert st.c.get("/api/operator/ring-flags", headers=who).status_code == 403
        assert st.c.post("/api/operator/ring-flags/scan", headers=who).status_code == 403
    assert st.c.get("/api/operator/ring-flags").status_code == 401
    assert st.c.post("/api/operator/ring-flags/scan", headers=st.demo).status_code == 200  # stage control, demo only


def fake_view(cid, bids, top):
    from types import SimpleNamespace as NS
    from datetime import datetime

    at = datetime(2026, 12, 1, 10)
    ev = [NS(type="bids_invited", data={"round": 1}, at=at)]
    ev += [NS(type="bid_received", data={"bid_id": f"{cid}-{b}", "buyer_id": b, "buyer_name": b, "mandi": "Davangere",
                                         "price_per_qtl": p}, at=at) for b, p in bids.items()]
    ev += [NS(type="ranked", data={"ranking": [{"buyer_id": top}]}, at=at)]
    return NS(case_id=cid, lot=NS(crop="maize"), events=ev)


def test_one_buyer_topping_every_round_by_the_same_step_is_flagged():
    views = [fake_view(f"L{i}", {"X": 1590 + i * 10 + 7, "Y": 1590 + i * 10, "Z": 1500}, "X") for i in range(3)]
    flags = R.fixed_step(R.closed_rounds(views, lambda c: "P" + c), {})
    assert [(f["pattern"], [b["buyer_id"] for b in f["buyers"]], f["evidence"]["step_per_qtl_rupees"]) for f in flags] \
        == [("fixed_step_winner", ["X"], 7.0)]
    views[1] = fake_view("L1", {"X": 1640, "Y": 1600}, "X")  # a different step once: no flag
    assert R.fixed_step(R.closed_rounds(views, lambda c: "P" + c), {}) == []


def test_shared_identity_flags_a_refused_duplicate_and_matching_last_fours(st):
    register(st.c)
    register(st.c, phone="9811100002", name="Copy Traders", status=409, licence="KA-LIC-1")
    st.c.post("/api/operator/ring-flags/scan", headers=st.op).raise_for_status()
    flags = [f for f in st.c.get("/api/operator/ring-flags", headers=st.op).json()["flags"]
             if f["pattern"] == "shared_identity"]
    assert len(flags) == 1 and flags[0]["evidence"]["field"] == "bank_account"
    assert flags[0]["buyers"][0]["name"] == "Kotturu Grain Traders" and BANK not in json.dumps(flags)
    ids = [{"buyer_id": "A", "field": "bank_account", "hash": "h1", "last4": "1234"},
           {"buyer_id": "A", "field": "licence", "hash": "h2", "last4": "0917"},
           {"buyer_id": "B", "field": "bank_account", "hash": "h3", "last4": "1234"},
           {"buyer_id": "B", "field": "licence", "hash": "h4", "last4": "0917"}]
    f = R.shared_identity(ids, [], {})
    assert [x["evidence"]["kind"] for x in f] == ["bank account and licence end in the same 4 characters"]


def test_research_prices_fall_back_to_the_committed_snapshot(st):
    rp = R.ResearchPrices(st.agent.store.engine)
    assert rp.source == P.RESEARCH_SOURCE_SNAPSHOT and rp.price("maize", "Davangere") == SNAP["Davangere"]
    assert rp.price("onion", "Davangere") is None


# ---------------------------------------------------------------- reputation and the wider radius (existing)

def test_receipt_inputs_read_the_existing_rounds_radius_and_standing(st):
    cid = open_lot(st, "9500004001")
    st.advance(400)
    if st.agent.view(cid).state.value == "bidding":
        st.advance(400)
    v = st.agent.view(cid)
    ri = receipt_inputs(v, st.agent.standing())
    assert ri["rounds"][0]["radius_km"] == C.INVITE_RADIUS_KM and ri["base_radius_km"] == C.INVITE_RADIUS_KM
    assert ri["widened"] == any(e.data.get("radius_km", 0) > C.INVITE_RADIUS_KM
                                for e in v.events if e.type == "bids_invited")
    assert own_standing({}, "W1") == {"won": 0, "paid_on_time": 0, "paid_late": 0, "never_paid": 0}
    assert st.c.get("/api/buyer/agent", headers=st.buyer).json()["your_standing"] == own_standing(st.agent.standing(),
                                                                                                    "WDEMO001")


def test_accounts_me_for_a_cafe_registered_buyer_and_refused_for_other_roles(st):
    me = st.c.get("/api/accounts/me", headers=st.buyer).json()
    assert me["status"] == "active" and me["self_registered"] is False
    assert st.c.get("/api/accounts/me", headers=st.tr).json()["role"] == "transporter"
    assert st.c.get("/api/accounts/me", headers=st.op).status_code == 403
    assert CANARY_PHONE not in json.dumps(me)
