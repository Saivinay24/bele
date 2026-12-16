"""Call Bele (P1-B, telephone line simulated): the third channel over the same engine and the same consent gates.

Voice is off and a fake voice object is injected, so no speech service is touched. The sale is driven over the
call API from the first ring to PAID across the calls it needs, in Kannada, Telugu and Hindi, and compared line for
line with the app path on the same seeded lot (BELE_DEMO_IDS=694: same lot id, same simulated bids)."""
from __future__ import annotations

import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from bele.adapters.simulated import PriceBook
from bele.api.app import create_app
from bele.domain.decision import PriceRange
from bele.forecast.service import FixedRanges
from bele.lang import en_messages, get
from bele.voice.gemini import FieldCheck, Heard
from bele.wiring import DEMO_PRICES
from test_api import FLAT
from test_lang import ANY_FARMER_SCRIPT, SAMPLE, SCRIPTS, _sell

ROOT = Path(__file__).resolve().parent.parent
PHONE, PIN = "9900011122", "2580"

# what a clear voice note of test_lang's SAMPLE lot is heard as: every field grounded
SAMPLE_RAW = {"crop": "maize", "quantity": 20, "quantity_unit": "quintal", "ready_when": None, "has_dues": True,
              "trader_name": "Manjunath", "dues_rupees": 15000, "dues_months": 4, "interest_rate_pct_per_year": 24}


class FakeVoice:
    """Stands in for Gemini: hands back what the test queued, and counts what it was asked."""

    last_model = "fake"

    def __init__(self) -> None:
        self.listings: list[Heard] = []
        self.intents: list[dict] = []
        self.asked: list[tuple[str, str]] = []

    def hear_listing(self, audio: bytes, mime: str = "audio/wav", lang: str = "kn") -> Heard:
        self.asked.append(("listing", lang))
        return self.listings.pop(0)

    def hear_intent(self, audio: bytes, question: str, mime: str = "audio/wav", lang: str = "kn") -> dict:
        self.asked.append(("intent", lang))
        return self.intents.pop(0)

    def speak(self, text: str, lang: str = "kn") -> bytes:
        return b"RIFF" + text.encode()[:8]


def heard(raw=SAMPLE_RAW, ungrounded=()) -> Heard:
    checks = [FieldCheck(k, raw.get(k), "", k not in ungrounded, "test") for k in ("crop", "quantity", *ungrounded)]
    return Heard("(what he said)", "(english)", dict(raw), checks)


def make(tmp_path, monkeypatch, name="call.db", ranges=FLAT):
    monkeypatch.setenv("BELE_DEMO_IDS", "694")
    app = create_app(f"sqlite:///{tmp_path / name}", price_book=PriceBook(DEMO_PRICES, {"maize": "test"}),
                     ranges=ranges, voice_enabled=False, demo=True)
    app.state.voice = FakeVoice()
    return app


class Caller:
    def __init__(self, c: TestClient, app):
        self.c, self.app = c, app
        self.demo = {"authorization": "Bearer " + c.post("/api/demo/session").json()["demo_key"]}
        self.voice: FakeVoice = app.state.voice
        self.seen: list[dict] = []

    def register(self, lang, phone=PHONE, pin=PIN):
        sms = self.c.post("/api/farmers/otp", json={"phone": phone}).json()["simulated_sms"]
        r = self.c.post("/api/farmers/verify", json={"phone": phone, "code": sms.split("code is ")[1][:6],
                                                     "name": "Basavaraj", "lang": lang})
        r.raise_for_status()
        person = {"x-bele-person": r.json()["person_key"]}
        if pin:
            r = self.c.post("/api/farmers/call-pin", json={"pin": pin}, headers=person)
            assert r.status_code == 200, r.json()
        return person

    def start(self, phone=PHONE):
        r = self.c.post("/api/call/start", json={"from": phone})
        assert r.status_code == 200, r.json()
        s = r.json()
        self.key = {"authorization": "Bearer " + s["call_key"]}
        return self.note(s)

    def note(self, s):
        self.seen.append(s)
        self.s = s
        return s

    def keys(self, digits, turn=None, key=None):
        r = self.c.post(f"/api/call/{self.s['call_id']}/keys", json={"digits": digits, "turn": turn or self.s["turn"]},
                        headers=key if key is not None else self.key)
        return self.note(r.json()) if r.status_code == 200 else r

    def speak(self, sample=False):
        r = self.c.post(f"/api/call/{self.s['call_id']}/speech", headers=self.key,
                        data={"turn": self.s["turn"], **({"sample": "1"} if sample else {})},
                        files=None if sample else {"audio": ("a.wav", b"RIFF0000", "audio/wav")})
        return self.note(r.json()) if r.status_code == 200 else r

    def advance_until(self, cid, states):
        for _ in range(12):
            if self.app.state.agent.view(cid).state.value in states:
                return
            self.c.post("/api/demo/advance", json={"minutes": 720}, headers=self.demo).raise_for_status()
        raise AssertionError(self.app.state.agent.view(cid).state)


def sell_by_call(c, app, lang):
    """Call 1: PIN, the lot after the tone, yes to the read-back, yes to the lender question; told to call again.
    Call 2: the offers, 1, yes to the read-back. Call 3: yes to the slip."""
    k = Caller(c, app)
    k.register(lang)
    k.voice.listings.append(heard())
    s = k.start()
    assert s["expects"] == "pin" and s["prompt"]["lang"] == lang and not s["ended"]
    s = k.keys(PIN)
    assert s["expects"] == "speech" and s["state"] == "listing"
    s = k.speak()
    assert s["state"] == "consent" and s["expects"] == "keys_or_speech"
    cid = s["case_id"]
    s = k.keys("1")
    assert s["state"] == "tell_trader"
    s = k.keys("1")
    assert s["ended"] and s["end_reason"] == "waiting for bids"
    k.advance_until(cid, {"awaiting_farmer"})
    k.start()
    s = k.keys(PIN)
    assert s["state"] == "choose"
    s = k.keys("1")
    assert s["state"] == "confirm"
    s = k.keys("1")
    assert s["ended"]
    k.advance_until(cid, {"awaiting_payout_ok"})
    k.start()
    s = k.keys(PIN)
    assert s["state"] == "payout"
    s = k.keys("1")
    assert s["ended"] and s["end_reason"] == "paid"
    return k, app.state.agent.view(cid)


@pytest.mark.parametrize("lang", ["kn", "te", "hi"])
def test_a_full_sale_by_call_to_paid_with_the_app_paths_bound_amounts(lang, tmp_path, monkeypatch):
    with TestClient(make(tmp_path, monkeypatch, f"call-{lang}.db")) as c:
        k, v = sell_by_call(c, c.app, lang)
    with TestClient(make(tmp_path, monkeypatch, f"app-{lang}.db")) as c:
        app_v = _sell(c, lang)
    assert v.state.value == "paid" and v.lang == lang
    farmer = [a for a in v.approvals if a["by"] == "farmer"]
    assert farmer and all(a["channel"] == "call" for a in farmer)
    # one action, one amount: the same gates with the same bound amounts as the app path on the same lot
    assert [(a["gate"], a["amount_paise"]) for a in farmer] == \
        [(a["gate"], a["amount_paise"]) for a in app_v["approvals"] if a["by"] == "farmer"]
    assert v.settlement["farmer_paise"] == app_v["settlement"]["farmer_paise"]
    # what he answered is on the case file, in his language, under channel "call"
    said = [e.data for e in v.events if e.type == "said" and e.actor == "farmer"]
    assert said and all(d["channel"] == "call" and d["lang"] == lang for d in said)
    # every prompt is in his language (the English mirror beside it), and the read-backs are the app's own lines
    for s in k.seen:
        assert s["prompt"]["lang"] == lang and s["prompt"]["text"] and s["prompt"]["en"]
        letters = ANY_FARMER_SCRIPT.findall(s["prompt"]["text"])
        assert letters and all(SCRIPTS[lang].match(ch) for ch in letters), s["prompt"]["text"]
    app_lines = [e["data"]["text"] for e in app_v["events"] if e["type"] == "said" and e["actor"] == "agent"]
    consent = next(s for s in k.seen if s["state"] == "consent")["prompt"]["text"]
    # the same consent read-back as the app. Since the demand view, the app's first line is "who needs this crop this
    # week"; the call carries the core sale only and does not read it, so the read-back is the app's second line
    assert any(consent.startswith(line.strip()) for line in app_lines[:2])
    lender = next(s for s in k.seen if s["state"] == "tell_trader")["prompt"]
    assert get(lang).messages["ask_tell_trader"].format(t=get(lang).names["Manjunath"]).strip() in lender["text"]
    offers = next(s for s in k.seen if s["state"] == "choose")["prompt"]["en"]
    assert "reaches you" in offers and "Press the number of the offer" in offers


def test_hold_line_on_every_listening_step_and_never_otherwise(tmp_path, monkeypatch):
    with TestClient(make(tmp_path, monkeypatch)) as c:
        k, _v = sell_by_call(c, c.app, "te")
    hold = get("te").messages["call_hold"]
    listening = [s for s in k.seen if s["expects"] in ("speech", "keys_or_speech")]
    assert len(listening) >= 5
    for s in k.seen:
        if s["expects"] in ("speech", "keys_or_speech"):
            assert s["hold"]["text"] == hold and s["hold"]["en"] == en_messages()["call_hold"]
            assert s["hold"]["audio"].startswith(f"/api/call/{s['call_id']}/say?part=hold")
        else:
            assert s["hold"] is None
        assert s["line"] == "simulated"


def test_the_sample_caller_lists_the_sample_lot_on_the_stage_demo_only(tmp_path, monkeypatch):
    with TestClient(make(tmp_path, monkeypatch)) as c:
        k = Caller(c, c.app)
        k.register("kn")
        k.start()
        k.keys(PIN)
        s = k.speak(sample=True)
        assert s["state"] == "consent" and k.voice.asked == []  # no speech service was asked
        v = c.app.state.agent.view(s["case_id"])
        assert v.lot.quantity_qtl == 20 and v.dues.principal_rupees == 15000 and v.lot.trader_quote_per_qtl == 1480
        assert "audio skipped" in next(e.data for e in v.events if e.type == "lot_drafted")["utterance"]
        r = k.speak(sample=True)  # only at the listing step
        assert r.status_code == 409
    monkeypatch.setenv("BELE_DEMO_IDS", "694")
    off = create_app(f"sqlite:///{tmp_path / 'off.db'}", price_book=PriceBook(DEMO_PRICES, {"maize": "t"}), ranges=FLAT,
                     voice_enabled=False, demo=False)
    with TestClient(off) as c:
        # no demo: register through the store directly is not possible, so the probe is the route itself
        r = c.post("/api/call/start", json={"from": PHONE}).json()
        assert r["ended"] and r["end_reason"] == "number not registered"


# ------------------------------------------------------------------ identity

def test_no_pin_set_ends_the_call_and_never_falls_back_to_the_number(tmp_path, monkeypatch):
    with TestClient(make(tmp_path, monkeypatch)) as c:
        k = Caller(c, c.app)
        k.register("hi", pin=None)
        s = k.start()
        assert s["ended"] and s["end_reason"] == "no call PIN set" and s["expects"] == "none"
        assert s["prompt"]["text"] == get("hi").messages["call_no_pin"]
        assert k.keys(PIN).status_code == 409  # nothing to type a PIN into
        s = k.start(phone="9811111111")
        assert s["ended"] and s["end_reason"] == "number not registered"


def test_three_wrong_pins_lock_it_across_calls_until_reset_with_a_fresh_code(tmp_path, monkeypatch):
    with TestClient(make(tmp_path, monkeypatch)) as c:
        k = Caller(c, c.app)
        person = k.register("kn")
        k.start()
        s = k.keys("1111")
        assert s["state"] == "pin" and s["prompt"]["text"] == get("kn").messages["call_pin_wrong"]
        k.start()  # a new call does not reset the count
        k.keys("2222")
        k.start()
        s = k.keys("3333")
        assert s["ended"] and s["end_reason"] == "call PIN locked"
        s = k.start()
        assert s["ended"] and s["end_reason"] == "call PIN locked"
        # the person key alone cannot unlock it; a fresh one-time code to his own number can
        r = c.post("/api/farmers/call-pin", json={"pin": "4826"}, headers=person)
        assert r.status_code == 403 and r.json()["error"]["code"] == "CODE_NEEDED"
        code = c.post("/api/farmers/otp", json={"phone": PHONE}).json()["simulated_sms"].split("code is ")[1][:6]
        assert c.post("/api/farmers/call-pin", json={"pin": "4826", "code": "000000"}, headers=person).status_code == 403
        code = c.post("/api/farmers/otp", json={"phone": PHONE}).json()["simulated_sms"].split("code is ")[1][:6]
        assert c.post("/api/farmers/call-pin", json={"pin": "4826", "code": code}, headers=person).status_code == 200
        k.start()
        assert k.keys(PIN)["state"] == "pin"  # the old PIN is gone
        k.start()
        assert k.keys("4826")["state"] == "listing"


def test_the_pin_needs_a_person_key_is_not_weak_and_is_kept_only_as_a_keyed_hash(tmp_path, monkeypatch):
    from sqlalchemy import text

    with TestClient(make(tmp_path, monkeypatch)) as c:
        k = Caller(c, c.app)
        person = k.register("kn", pin=None)
        for hdr in ({}, k.demo, {"x-bele-person": "person.FX.0123456789abcdef0123456789abcdef"}):
            assert c.post("/api/farmers/call-pin", json={"pin": PIN}, headers=hdr).status_code in (401, 403)
        for weak in ("0000", "1234", "9876", "1122"):  # 1122: the end of his own number
            r = c.post("/api/farmers/call-pin", json={"pin": weak}, headers=person)
            assert r.status_code == 422 and r.json()["error"]["code"] == "WEAK_PIN", weak
        assert c.post("/api/farmers/call-pin", json={"pin": "12345"}, headers=person).status_code == 422
        assert c.post("/api/farmers/call-pin", json={"pin": PIN}, headers=person).json()["call_pin"] == "set"
        with c.app.state.agent.store.engine.connect() as db:
            rows = [tuple(r) for r in db.execute(text("select * from call_pins"))]
        assert rows and PIN not in repr(rows)


def test_the_right_pin_from_another_number_opens_nothing(tmp_path, monkeypatch):
    with TestClient(make(tmp_path, monkeypatch)) as c:
        k = Caller(c, c.app)
        k.register("kn")
        k.register("kn", phone="9811111111", pin="7391")
        k.start(phone="9811111111")
        s = k.keys(PIN)
        assert s["state"] == "pin" and s["prompt"]["text"] == get("kn").messages["call_pin_wrong"]


def test_the_call_key_is_refused_everywhere_else_and_on_other_calls(tmp_path, monkeypatch):
    with TestClient(make(tmp_path, monkeypatch)) as c:
        k = Caller(c, c.app)
        person = k.register("kn")
        lot = c.post("/api/cases", json=SAMPLE, headers=person).json()
        cid = lot["case_id"]
        s = k.start()
        key = k.key
        other = c.post("/api/call/start", json={"from": PHONE}).json()
        for method, url, kw in [("get", f"/api/cases/{cid}", {}), ("post", f"/api/cases/{cid}/reply", {"json": {"intent": "yes"}}),
                                ("get", "/api/cases", {}), ("get", "/api/passbook", {}), ("post", "/api/passbook/share", {}),
                                ("post", "/api/tts", {"json": {"text": "x"}}), ("post", "/api/farmers/call-pin", {"json": {"pin": "4826"}}),
                                ("post", "/api/demo/advance", {"json": {"minutes": 5}}),
                                ("post", "/api/farmers/lang", {"json": {"lang": "te"}}),
                                ("get", "/api/buyer/lots", {}),
                                ("post", "/api/voice/listing", {"files": {"audio": ("a.wav", b"x", "audio/wav")}})]:
            for hdr in (key, {"x-bele-person": key["authorization"][7:]}):
                r = getattr(c, method)(url, headers=hdr, **kw)
                assert r.status_code in (401, 403), (url, r.status_code)
        r = c.post(f"/api/call/{other['call_id']}/keys", json={"digits": PIN, "turn": other["turn"]}, headers=key)
        assert r.status_code == 403
        assert c.app.state.agent.view(cid).state.value == "draft" and not c.app.state.agent.view(cid).approvals
        assert s["call_id"] != other["call_id"]


def test_an_expired_call_key_and_a_hung_up_call_take_no_keys(tmp_path, monkeypatch):
    with TestClient(make(tmp_path, monkeypatch)) as c:
        k = Caller(c, c.app)
        k.register("kn")
        k.start()
        c.post("/api/demo/advance", json={"minutes": 16}, headers=k.demo).raise_for_status()
        r = k.keys(PIN)
        assert r.status_code == 401 and r.json()["error"]["code"] == "CALL_KEY_EXPIRED"
        k.start()
        assert c.post(f"/api/call/{k.s['call_id']}/hangup", headers=k.key).json()["ended"]
        r = k.keys(PIN)
        assert r.status_code == 409 and r.json()["error"]["code"] == "CALL_ENDED"


# ------------------------------------------------------------------ the script

def test_a_replayed_yes_for_an_earlier_question_is_refused(tmp_path, monkeypatch):
    with TestClient(make(tmp_path, monkeypatch)) as c:
        k = Caller(c, c.app)
        k.register("kn")
        k.voice.listings.append(heard())
        k.start()
        k.keys(PIN)
        s = k.speak()
        consent_turn, cid = s["turn"], s["case_id"]
        k.keys("1")  # yes to the read-back: now the lender question is asked
        n = len(c.app.state.agent.view(cid).approvals)
        r = k.keys("1", turn=consent_turn)
        assert r.status_code == 409 and r.json()["error"]["code"] == "STALE_TURN"
        assert len(c.app.state.agent.view(cid).approvals) == n and c.app.state.agent.view(cid).state.value == "ask_trader"


def test_unclear_answers_repeat_the_question_then_end_with_nothing_committed(tmp_path, monkeypatch):
    with TestClient(make(tmp_path, monkeypatch)) as c:
        k = Caller(c, c.app)
        k.register("te")
        k.voice.listings.append(heard())
        k.start()
        k.keys(PIN)
        s = k.speak()
        cid, first = s["case_id"], s["prompt"]["text"]
        s = k.keys("9")  # a wrong key
        assert s["state"] == "consent" and s["prompt"]["text"].startswith(get("te").messages["call_repeat"].strip())
        assert first in s["prompt"]["text"]
        k.voice.intents.append({"intent": "unclear", "transcript": "mm", "span": ""})
        s = k.speak()  # unclear speech
        assert s["state"] == "consent" and not s["ended"]
        s = k.keys("7")
        assert s["ended"] and s["end_reason"] == "unclear answers"
        assert s["prompt"]["text"] == get("te").messages["call_too_many"]
        v = c.app.state.agent.view(cid)
        assert v.state.value == "draft" and v.approvals == []


def test_a_spoken_yes_is_heard_in_his_language_and_logged_as_said_on_the_call(tmp_path, monkeypatch):
    with TestClient(make(tmp_path, monkeypatch)) as c:
        k = Caller(c, c.app)
        k.register("hi")
        k.voice.listings.append(heard())
        k.start()
        k.keys(PIN)
        s = k.speak()
        k.voice.intents.append({"intent": "yes", "transcript": "haan ji", "span": "haan"})
        s = k.speak()
        assert s["state"] == "tell_trader" and ("intent", "hi") in k.voice.asked and ("listing", "hi") in k.voice.asked
        a = c.app.state.agent.view(s["case_id"]).approvals
        assert {x["gate"] for x in a} == {"share_lot", "record_dues"}
        assert all(x["channel"] == "call" and x["utterance"] == "haan ji" for x in a)


def test_an_unconfirmed_listing_is_asked_again_once_then_sent_to_the_cafe(tmp_path, monkeypatch):
    with TestClient(make(tmp_path, monkeypatch)) as c:
        k = Caller(c, c.app)
        k.register("kn")
        k.voice.listings += [heard(ungrounded=("dues_rupees",)), heard(ungrounded=("quantity",))]
        k.start()
        k.keys(PIN)
        s = k.speak()
        assert s["state"] == "listing" and s["prompt"]["text"] == get("kn").messages["call_say_again"] and s["hold"]
        s = k.speak()
        assert s["ended"] and s["prompt"]["text"] == get("kn").messages["call_go_cafe"]
        assert c.app.state.agent.store.list_cases() == []  # nothing listed from the call
        # months never assumed: dues said without how long is not listed either
        k.voice.listings += [heard({**SAMPLE_RAW, "dues_months": None}), heard({**SAMPLE_RAW, "crop": None})]
        k.start()
        k.keys(PIN)
        assert k.speak()["state"] == "listing"
        assert k.speak()["ended"] and c.app.state.agent.store.list_cases() == []


def test_a_restart_mid_call_resumes_at_the_question_asked(tmp_path, monkeypatch):
    with TestClient(make(tmp_path, monkeypatch, "r.db")) as c:
        k = Caller(c, c.app)
        k.register("te")
        k.voice.listings.append(heard())
        k.start()
        k.keys(PIN)
        s = k.speak()
        assert s["state"] == "consent"
        key, call_id, turn = k.key, s["call_id"], s["turn"]
    # a new process on the same database: the call's question, turn and key all still hold
    with TestClient(make(tmp_path, monkeypatch, "r.db")) as c:
        s = c.get(f"/api/call/{call_id}", headers=key).json()
        assert s["state"] == "consent" and s["turn"] == turn and s["hold"]
        s = c.post(f"/api/call/{call_id}/keys", json={"digits": "1", "turn": turn}, headers=key).json()
        assert s["state"] == "tell_trader"
        assert {a["channel"] for a in c.app.state.agent.view(s["case_id"]).approvals} == {"call"}


def test_a_second_call_resumes_the_open_lot_and_the_question_moved_on_elsewhere_is_not_answered(tmp_path, monkeypatch):
    with TestClient(make(tmp_path, monkeypatch)) as c:
        k = Caller(c, c.app)
        person = k.register("kn")
        lot = c.post("/api/cases", json=SAMPLE, headers=person).json()  # listed in the app
        me = {"authorization": f"Bearer {lot['farmer_key']}"}
        k.start()
        s = k.keys(PIN)
        assert s["state"] == "consent" and s["case_id"] == lot["case_id"]  # the call picks up the app's lot
        # he answers on the app while the call waits: the call's "yes" is not applied to the next question
        c.post(f"/api/cases/{lot['case_id']}/reply", json={"intent": "yes"}, headers=me).raise_for_status()
        s = k.keys("1")
        assert s["state"] == "tell_trader"
        v = c.app.state.agent.view(lot["case_id"])
        assert [a["channel"] for a in v.approvals] == ["tap", "tap"] and v.state.value == "ask_trader"


def test_storage_is_not_offered_on_the_call_and_the_cafe_is_named(tmp_path, monkeypatch):
    # a forecast high enough that storing is the advice
    high = FixedRanges({("maize", "Davangere"): [PriceRange(28, 2400, 2550, 2700, 0.81),
                                                 PriceRange(56, 2380, 2560, 2750, 0.83)]})
    with TestClient(make(tmp_path, monkeypatch, ranges=high)) as c:
        k = Caller(c, c.app)
        k.register("kn")
        k.voice.listings.append(heard())
        k.start()
        k.keys(PIN)
        cid = k.speak()["case_id"]
        k.keys("1")
        k.keys("2")  # no to telling the lender
        k.advance_until(cid, {"awaiting_farmer"})
        v = c.app.state.agent.view(cid)
        assert v.recommendation["action"] == "store"
        store_en = "A warehouse loan is available"  # the end of the options_store sentence, which has no figure
        assert store_en in en_messages()["options_store"]
        app_offers = next(e.data for e in v.events if e.type == "said" and e.actor == "agent" and store_en in e.data["en"])
        k.start()
        s = k.keys(PIN)
        assert s["state"] == "choose"
        assert store_en in app_offers["en"] and store_en not in s["prompt"]["en"]
        from bele.agent import messages as MSG

        kn_store = MSG._pair("kn", "options_store", days=v.recommendation["horizon_days"],
                             low=MSG.rs(v.recommendation["low"]))[0]
        assert kn_store in app_offers["text"] and kn_store not in s["prompt"]["text"]
        assert get("kn").messages["call_store_at_cafe"].strip() in s["prompt"]["text"]
        k.voice.intents.append({"intent": "store", "transcript": "store", "span": "store"})
        s = k.speak()  # he asks to store: told it is at the Cafe, asked again; nothing picked
        assert s["state"] == "choose" and get("kn").messages["call_store_at_cafe"].strip() in s["prompt"]["text"]
        assert c.app.state.agent.view(cid).picked is None
        assert k.keys("4")["state"] == "choose"  # there is no key for storage


def test_a_disputed_lender_figure_is_settled_at_the_cafe_not_on_the_call(tmp_path, monkeypatch):
    with TestClient(make(tmp_path, monkeypatch)) as c:
        k = Caller(c, c.app)
        person = k.register("te")
        cid = c.post("/api/cases", json=SAMPLE, headers=person).json()["case_id"]
        c.app.state.failures.forced.add(f"dues_dispute@{cid}")  # the simulated lender's book shows more
        k.start()
        k.keys(PIN)
        k.keys("1")
        s = k.keys("1")  # yes to asking the lender: he answers with his own figure
        assert s["ended"] and s["end_reason"] == "lender's figure disputed: settled at the Cafe"
        assert s["prompt"]["text"] == get("te").messages["call_dispute_cafe"].format(t=get("te").names["Manjunath"])
        v = c.app.state.agent.view(cid)
        assert v.state.value == "dues_dispute" and not any(a["gate"] == "record_dues" and a["channel"] == "call"
                                                             and a["utterance"] in ("mine", "his") for a in v.approvals)


def test_no_farmer_language_text_in_the_call_code():
    for path in ("src/bele/api/call.py", "src/bele/repos/calls.py"):
        hits = [i for i, line in enumerate((ROOT / path).read_text(encoding="utf-8").splitlines(), 1)
                if ANY_FARMER_SCRIPT.search(line)]
        assert hits == [], (path, hits)


def test_the_call_reads_what_is_simulated():
    text = (ROOT / "docs" / "CALL_CHANNEL.md").read_text(encoding="utf-8")
    assert "Telephone line simulated" in text and "—" not in text
    assert re.search(r"H-http_\d{8}-\d{6}\.json", text) and re.search(r"C-call_\d{8}-\d{6}\.json", text)
