"""L5 time and retention: standing crops and alerts on clock ticks (an alert never acts), the split plan from the
existing rule, the season statement from the passbook, the floor guarantee calculator and each of its refusals, the
crop advisor (retrieval threshold, citations, escalation, the banned-pesticide filter against a fake model), and the
gains table read from the evidence of record. No key, no network: the model is a fake, the corpus is read from the repo.
"""
from __future__ import annotations

import json
from datetime import date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from test_api import CANARY_NAME, FLAT, Bele, consent, listing, sell, to_options
from test_levels_ai import FakeGemini

from bele.adapters.simulated import PriceBook
from bele.agent.case import State
from bele.api.app import create_app
from bele.domain.decision import PriceRange, recommend, store_value
from bele.forecast.service import FixedRanges
from bele.levels.retention import advisor as A
from bele.levels.retention import params as P
from bele.levels.retention import prices as PR
from bele.levels.retention.guarantee import quote
from bele.levels.retention.statement import season_of
from bele.market import load_snapshot
from bele.wiring import DEMO_PRICES

ROOT = Path(__file__).resolve().parents[1]
ADVISOR = ROOT / "data" / "advisor"
RAW = ROOT / "data" / "raw" / "maize"
DAV = next(m["modal_price_per_qtl"] for m in load_snapshot("maize")["markets"] if m["market"] == "Davangere")


def make(tmp_path, ranges=FLAT):
    return create_app(f"sqlite:///{tmp_path / 'ret.db'}", price_book=PriceBook(DEMO_PRICES, {"maize": "test"}),
                      ranges=ranges, voice_enabled=False, demo=True)


@pytest.fixture()
def b(tmp_path):
    app = make(tmp_path)
    with TestClient(app) as c:
        bb = Bele(c)
        bb.app = app
        yield bb


def day(b, n=0) -> str:
    return (b.app.state.clock.now().date() + timedelta(days=n)).isoformat()


def add_crop(b, harvest_in, crop="maize", phone="9900011122", **kw):
    r = b.c.post("/api/farmer/crops", json={"crop": crop, "acres": 2, "harvest_date": day(b, harvest_in),
                                             "home_mandi": "Davangere", **kw}, headers=b.person(phone))
    assert r.status_code == 200, r.text
    return r.json()


def agenda(b, phone="9900011122"):
    r = b.c.get("/api/farmer/agenda", headers=b.person(phone))
    assert r.status_code == 200, r.text
    return r.json()


def events_of(b) -> dict[str, tuple]:
    agent = b.app.state.agent
    return {cid: (len(agent.view(cid).events), agent.view(cid).state) for cid, _f, _at in agent.store.list_cases()}


# ================================================================== standing crops, phases and alerts (F11)

def test_a_standing_crop_moves_from_growing_to_pre_harvest_to_selling_with_alerts_on_ticks(b):
    out = add_crop(b, 30)
    it = out["agenda"]["items"][0]
    assert it["phase"] == "growing" and it["next_action"]["what"] == "weekly_check"
    assert [a["phase"] for a in it["alerts"]] == ["growing"]  # the tick on the day it was entered
    b.advance(17 * 24 * 60)
    it = agenda(b)["items"][0]
    assert it["phase"] == "pre_harvest" and it["next_action"]["what"] == "daily_price_watch"
    # weekly while growing (days 0, 7, 14), daily from 14 days before harvest (days 16, 17)
    assert [(a["day"], a["phase"]) for a in reversed(it["alerts"])] == [
        (day(b, -17), "growing"), (day(b, -10), "growing"), (day(b, -3), "growing"),
        (day(b, -1), "pre_harvest"), (day(b, 0), "pre_harvest")]
    pre = it["alerts"][0]["figures"]
    assert pre["price"]["per_qtl"] == DAV and pre["price"]["used"] == "agmarknet_snapshot" and pre["price"]["as_of"]
    assert pre["range"]["horizon_days"] == 28 and pre["range"]["low"] == 1400 and pre["range"]["estimate"]
    assert set(pre["demand"]) >= {"buyers", "week_start", "within_km"} and pre["acts"] is False
    assert it["alerts"][1]["figures"]["written_late"] is True  # caught up on this read, and says so
    b.advance(14 * 24 * 60)
    it = agenda(b)["items"][0]
    assert it["phase"] == "selling" and it["next_action"]["what"] == "list_the_lot"
    assert it["next_action"]["by"] == "farmer" and "confirm" in it["next_action"]["how"]


def test_reading_the_agenda_twice_writes_no_alert_twice(b):
    add_crop(b, 20)
    b.advance(8 * 24 * 60)
    first = agenda(b)
    again = agenda(b)
    assert again["alerts_written_now"] == 0 and first["items"][0]["alerts"] == again["items"][0]["alerts"]


def test_a_long_clock_jump_writes_at_most_the_cap_and_counts_the_rest(b):
    add_crop(b, 110)
    b.advance(109 * 24 * 60)
    it = agenda(b)["items"][0]
    store = b.app.state.retention["store"]
    assert store.alert_count(it["item"]) == P.ALERT_CATCHUP_MAX + 1  # the tick on day 0, then the capped catch-up
    assert it["alerts_not_written_on_catch_up"] > 0


def test_an_alert_never_acts_no_case_event_and_no_state_change(b):
    v = b.create(listing())
    consent(b, v["case_id"])  # his maize lot is now in the sealed round
    add_crop(b, 10)
    before = events_of(b)
    b.app.state.clock.advance(3 * 24 * 60)  # the clock moves without running any case
    r = b.c.post("/api/retention/tick", headers=b.demo)
    assert r.status_code == 200 and r.json()["acts"] is False
    agenda(b)
    assert events_of(b) == before  # not one event written, not one state changed
    assert b.c.post("/api/retention/tick", headers=b.buyer).status_code == 403
    assert b.c.post("/api/retention/tick").status_code == 401


def test_a_lot_listed_after_the_crop_links_to_it_and_the_phase_follows_the_sale(b):
    add_crop(b, 5)
    v = b.create(listing())
    it = agenda(b)["items"][0]
    assert it["case_id"] == v["case_id"] and it["phase"] == "selling"
    assert it["next_action"]["what"] == "follow_the_sale"


def test_a_stored_lot_is_watched_daily_with_the_existing_rule_and_told_not_acted_on(b):
    v = to_options(b, b.create(listing())["case_id"])
    cid = v["case_id"]
    b.reply(cid, {"intent": "store"})
    b.reply(cid, {"intent": "yes"})
    b.c.post(f"/api/cases/{cid}/operator/cosign", headers=b.op).raise_for_status()
    assert b.reply(cid, {"intent": "yes"}).json()["state"] == "stored"
    it = next(i for i in agenda(b)["items"] if i["case_id"] == cid)
    assert it["phase"] == "stored" and it["next_action"]["what"] == "daily_storage_watch"
    rule = it["alerts"][0]["figures"]["rule"]
    want = recommend("maize", DAV, FLAT.ranges("maize", "Davangere")[0])
    assert rule["action"] == want.action.value and rule["best_now_per_qtl"] == DAV
    before = events_of(b)
    b.app.state.clock.advance(2 * 24 * 60)
    it = next(i for i in agenda(b)["items"] if i["case_id"] == cid)
    assert len(it["alerts"]) == 3 and events_of(b) == before
    assert b.app.state.agent.view(cid).state is State.STORED


def test_alerts_are_said_in_the_farmers_language_with_an_english_mirror(b):
    add_crop(b, 30)
    a = agenda(b)["items"][0]["alerts"][0]
    assert any("ಀ" <= ch <= "೿" for ch in a["said"])  # Kannada letters: his language by default
    assert "30 days to harvest" in a["said_en"] and "Bele does nothing without your yes" in a["said_en"]


def test_a_standing_crop_needs_a_farmers_key_and_sane_fields(b):
    body = {"crop": "maize", "acres": 2, "harvest_date": day(b, 30), "home_mandi": "Davangere"}
    assert b.c.post("/api/farmer/crops", json=body).status_code == 401
    for k in (b.buyer, b.op, b.demo):
        assert b.c.post("/api/farmer/crops", json=body, headers=k).status_code == 403
    for bad in ({"crop": "rice"}, {"acres": 0}, {"home_mandi": "Mumbai"}, {"harvest_date": day(b, 400)},
                {"harvest_date": "tomorrow"}):
        r = b.c.post("/api/farmer/crops", json={**body, **bad}, headers=b.person())
        assert r.status_code == 422 and r.json()["error"]["code"] == "INVALID_INPUT", bad


# ================================================================== split plan

def test_the_split_plan_is_the_existing_rule_in_figures_and_says_one_tap_is_not_built(tmp_path):
    rng = [PriceRange(28, DAV - 300, DAV + 200, DAV + 600, 0.82), PriceRange(56, DAV - 400, DAV + 150, DAV + 700, 0.83)]
    app = make(tmp_path, FixedRanges({("maize", "Davangere"): rng}))
    with TestClient(app) as c:
        bb = Bele(c)
        r = c.get("/api/farmer/split", params={"crop": "maize", "quantity_qtl": 40}, headers=bb.person())
        assert r.status_code == 200
        s = r.json()
        assert s["plan"] is True and s["acts"] is False and s["one_tap_split"] == "not built"
        assert s["as_run"]["action"] == recommend("maize", DAV, rng).action.value  # ALLOW_SPLIT as the sale runs it
        want = recommend("maize", DAV, rng, allow_split=True)
        assert s["with_split"]["action"] == "split" == want.action.value
        f = s["figures"]
        assert f["store_qtl"] == round(40 * want.store_fraction, 1) and f["store_qtl"] + f["sell_now_qtl"] == 40
        sv = store_value("maize", next(x for x in rng if x.horizon_days == want.horizon_days), DAV)
        assert f["store_net_per_qtl"]["low"] == round(sv.low, 1) and f["sell_now_rupees"] == round(f["sell_now_qtl"] * DAV)
        assert f["loan_now_rupees"] == round(0.70 * DAV * f["store_qtl"])


def test_the_split_plan_for_a_crop_that_does_not_keep_is_sell_now(b):
    s = b.c.get("/api/farmer/split", params={"crop": "tomato", "quantity_qtl": 10}, headers=b.person()).json()
    assert s["plan"] is True and s["available"] is False


def test_the_split_plan_refuses_other_roles_and_another_farmers_lot(b):
    q = {"crop": "maize", "quantity_qtl": 20}
    assert b.c.get("/api/farmer/split", params=q, headers=b.buyer).status_code == 403
    v = b.create(listing(), phone="9811111111")
    r = b.c.get("/api/farmer/split", params={**q, "case_id": v["case_id"]}, headers=b.person())
    assert r.status_code == 404


# ================================================================== the sales statement for credit

def test_season_rule():
    assert season_of("2026-12-16") == "2026-27 kharif half"
    assert season_of("2027-02-01") == "2026-27 rabi half"
    assert season_of("2026-07-01") == "2026-27 kharif half" and season_of("2026-06-30") == "2025-26 rabi half"


def test_the_statement_adds_up_to_the_passbook_and_the_bank_sees_no_buyer_or_case(b):
    v = to_options(b, b.create(listing())["case_id"])
    cid = v["case_id"]
    sell(b, cid)
    assert b.reply(cid, {"intent": "yes"}).json()["state"] == "paid"
    st = b.c.get("/api/passbook/statement", headers=b.person()).json()
    pb = b.c.get("/api/passbook", headers=b.person()).json()
    assert sum(s["sold_paise"] for s in st["seasons"]) == pb["summary"]["sold_paise"]
    assert sum(s["in_hand_paise"] for s in st["seasons"]) == pb["summary"]["in_hand_paise"]
    assert st["seasons"][0]["sales"] == 1 and st["seasons"][0]["season"] == season_of(pb["entries"][0]["date"])
    key = b.c.post("/api/passbook/share", headers=b.person()).json()["passbook_key"]
    bank = b.c.get("/api/passbook/statement", headers={"authorization": f"Bearer {key}"})
    assert bank.status_code == 200 and bank.json()["seasons"] == st["seasons"]
    assert cid not in bank.text and "buyer_name" not in bank.text
    for k in (b.buyer, b.op):
        assert b.c.get("/api/passbook/statement", headers=k).status_code == 403


def test_a_farmer_with_no_sale_has_an_empty_statement(b):
    st = b.c.get("/api/passbook/statement", headers=b.person()).json()
    assert st["seasons"] == [] and st["summary"]["sales"] == 0


# ================================================================== the floor guarantee (F7)

def _view(state, at, paid_out=True, mandi="Davangere"):
    return SimpleNamespace(state=state, case_id=f"L{at.isoformat()}", lot=SimpleNamespace(home_mandi=mandi),
                           events=[SimpleNamespace(at=at)], settlement={"paid_out": paid_out} if paid_out else None)


def _ctx(tmp_path, data_dir):
    from sqlalchemy import create_engine

    return SimpleNamespace(agent=SimpleNamespace(store=SimpleNamespace(engine=create_engine(f"sqlite:///{tmp_path / 'g.db'}"))),
                           data=data_dir)


AVG = {"average_per_qtl": 1600.0, "from": "2017-05-24", "to": "2017-06-22", "days_with_price": 25, "days_estimated": 0,
       "market": "Davangere", "used": "agmarknet_history", "source": "test", "note": "test"}


def test_guarantee_refuses_a_crop_that_does_not_keep(tmp_path, monkeypatch):
    monkeypatch.setattr("bele.levels.retention.guarantee.thirty_day_average", lambda *a: AVG)
    q = quote(_ctx(tmp_path, tmp_path), [_view(State.PAID, datetime(2026, 12, 1))], "tomato", 20)
    assert q["plan"] is True and not q["eligible"] and [r["code"] for r in q["refusals"]] == ["NOT_STORABLE"]
    assert q["quote"] is None


def test_guarantee_refuses_a_farmer_with_no_sale_on_bele(tmp_path, monkeypatch):
    monkeypatch.setattr("bele.levels.retention.guarantee.thirty_day_average", lambda *a: AVG)
    stored = SimpleNamespace(state=State.STORED, case_id="L1", lot=SimpleNamespace(home_mandi="Davangere"),
                             events=[SimpleNamespace(at=datetime(2026, 12, 1))], settlement=None)
    for views in ([], [stored]):  # a lot in storage is not a closed sale
        q = quote(_ctx(tmp_path, tmp_path), views, "maize", 20)
        assert [r["code"] for r in q["refusals"]] == ["NO_SALE_ON_APP"] and q["plan"] is True


def test_guarantee_refuses_when_the_last_lot_was_stopped_even_after_an_earlier_sale(tmp_path, monkeypatch):
    monkeypatch.setattr("bele.levels.retention.guarantee.thirty_day_average", lambda *a: AVG)
    views = [_view(State.PAID, datetime(2026, 10, 1)), _view(State.STOPPED, datetime(2026, 12, 1), paid_out=False)]
    q = quote(_ctx(tmp_path, tmp_path), views, "maize", 20)
    assert [r["code"] for r in q["refusals"]] == ["LAST_SALE_NOT_CLOSED"] and q["quote"] is None


def test_guarantee_refuses_with_no_price_history(tmp_path):
    q = quote(_ctx(tmp_path, tmp_path / "nodata"), [_view(State.PAID, datetime(2026, 12, 1))], "maize", 20)
    assert [r["code"] for r in q["refusals"]] == ["NO_PRICE_HISTORY"] and q["plan"] is True


def test_guarantee_quote_is_ninety_percent_capped_and_a_receipt_plus_a_seventy_percent_loan(tmp_path, monkeypatch):
    monkeypatch.setattr("bele.levels.retention.guarantee.thirty_day_average", lambda *a: AVG)
    q = quote(_ctx(tmp_path, tmp_path), [_view(State.PAID, datetime(2026, 12, 1))], "maize", 80)
    assert q["eligible"] and q["plan"] is True and q["no_money_moves"] is True and q["rule"]["bele_buys"] is False
    g = q["quote"]
    assert g["floor_per_qtl"] == 1440.0 and g["covered_qtl"] == P.GUARANTEE_CAP_QTL == 50 and g["capped"]
    assert g["floor_value_rupees"] == 72000 and g["carried_out_as"]["loan_rupees"] == 50400
    assert q["rule"]["cap_assumed"] is True and "not decided" in g["who_funds_the_gap"]


@pytest.mark.skipif(not (RAW.exists() and any(RAW.glob("*.csv"))), reason="Agmarknet history not downloaded")
def test_guarantee_over_http_after_a_real_sale_uses_the_agmarknet_30_day_average(b):
    r = b.c.get("/api/guarantee/quote", headers=b.person())
    assert r.status_code == 200 and [x["code"] for x in r.json()["refusals"]] == ["NO_SALE_ON_APP"]
    cid = to_options(b, b.create(listing())["case_id"])["case_id"]
    sell(b, cid)
    b.reply(cid, {"intent": "yes"})
    before = events_of(b)
    q = b.c.get("/api/guarantee/quote", params={"crop": "maize", "quantity_qtl": 20}, headers=b.person()).json()
    assert q["eligible"] and q["price"]["used"] == "agmarknet_history" and q["price"]["to"] == "2017-06-22"
    avg = PR.thirty_day_average(None, ROOT / "data", "maize", "Davangere", 30, 8)
    assert q["quote"]["floor_per_qtl"] == round(0.9 * avg["average_per_qtl"], 2)
    assert events_of(b) == before  # a quote writes nothing to any case
    assert b.c.get("/api/guarantee/quote", headers=b.buyer).status_code == 403


def test_research_prices_are_used_when_that_level_is_present(tmp_path, monkeypatch):
    from sqlalchemy import create_engine, text

    eng = create_engine(f"sqlite:///{tmp_path / 'r.db'}")
    with eng.begin() as c:
        c.execute(text("CREATE TABLE price_obs (crop TEXT, market TEXT, obs_date TEXT, modal REAL, source TEXT, estimate INTEGER)"))
        for i in range(10):
            c.execute(text("INSERT INTO price_obs VALUES ('maize', 'Davangere', :d, :p, 'agmarknet_mirror', :e)"),
                      {"d": (date(2017, 6, 1) + timedelta(days=i)).isoformat(), "p": 1500 + i * 10, "e": int(i == 9)})
    monkeypatch.setattr(PR, "research_mounted", lambda: True)
    p = PR.price_today(eng, None, "maize", "Davangere")
    assert p["used"] == "research" and p["per_qtl"] == 1590 and p["estimate"] is True and p["as_of"] == "2017-06-10"
    avg = PR.thirty_day_average(eng, tmp_path, "maize", "Davangere", 30, 8)
    assert avg["used"] == "research" and avg["average_per_qtl"] == 1545.0 and avg["days_estimated"] == 1
    monkeypatch.setattr(PR, "research_mounted", lambda: False)
    assert PR.price_today(eng, None, "maize", "Davangere")["used"] == "agmarknet_snapshot"


# ================================================================== the crop advisor (F8)

def corpus():
    return A.load_corpus(str(ADVISOR))


def seller(b, phone="9900011122"):
    v = b.create(listing(), phone=phone)
    consent(b, v["case_id"])  # his lot went out to buyers: he sells on Bele
    return v


def ask(b, text=None, files=None, phone="9900011122", **form):
    data = {**({"text": text} if text is not None else {}), **form}
    return b.c.post("/api/advisor/ask", data=data, files=files, headers=b.person(phone))


def test_the_corpus_is_small_official_cited_and_names_no_banned_pesticide():
    c = corpus()
    assert sum(f.stat().st_size for f in ADVISOR.iterdir()) < 200_000
    for p in c.passages:
        assert p.source in c.sources and c.banned_in(p.text) == [], p.id
        assert len(p.text) < 600, p.id  # a few sentences, never a long passage
    for s in c.sources.values():
        assert s["url"].startswith("https://") and s["fetched"] == "2026-12-16"
    assert c.helpline["verified"] is True and c.helpline["number"] == "1800-180-1551"
    assert c.helpline["url"] == "https://mkisan.gov.in/Home/AboutKCC"
    assert "—" not in "".join(f.read_text(encoding="utf-8") for f in ADVISOR.iterdir())


def test_the_banned_filter_catches_names_aliases_and_case():
    c = corpus()
    assert [x["name"] for x in c.banned_in("Spray ENDOSULFAN now")] == ["Endosulfan"]
    assert {x["name"] for x in c.banned_in("gamma-HCH or dichlorvos or paraquat")} == {
        "Lindane", "Dichlorovos", "Paraquat Dichloride"}
    assert c.banned_in("2,4,5-T") and c.banned_in("methyl parathion")
    assert c.banned_in("spinetoram on the whorl") == [] and c.banned_in("mancozeb") == []
    assert [x["name"] for x in c.restricted_in("mancozeb 75% WP")] == ["Mancozeb"]


def test_retrieval_needs_more_than_a_common_word():
    c = corpus()
    assert c.retrieve("maize") == [] and c.retrieve("my maize crop") == []
    top = c.retrieve("fall armyworm larvae in the whorl, what spray")
    assert top and top[0][1] >= P.ADVISOR_HIGH_SCORE and all(s >= P.ADVISOR_MIN_SCORE for _, s in top)
    assert A.confidence(0.9) == "high" and A.confidence(0.4) == "medium" and A.confidence(0.1) == "low"


def test_the_advisor_is_for_farmers_who_sell_on_bele(b):
    r = ask(b, "fall armyworm in the whorl")
    assert r.status_code == 403 and r.json()["error"]["code"] == "ADVISOR_FOR_SELLERS"
    assert b.c.post("/api/advisor/ask", data={"text": "x"}).status_code == 401
    assert b.c.post("/api/advisor/ask", data={"text": "x"}, headers=b.buyer).status_code == 403
    seller(b)
    assert ask(b, "fall armyworm in the whorl").status_code == 200


def test_fallback_returns_the_passages_as_stored_cited_with_confidence_and_not_a_diagnosis(b):
    seller(b)
    r = ask(b, "fall armyworm larvae eating the whorl of my maize, which spray?", lang="en").json()
    assert r["outcome"] == "answered" and r["mode"] == "fallback" and r["confidence"] == "high"
    assert r["not_a_diagnosis"] is True and "not a diagnosis" in r["said"]
    assert r["answer"]["ai"] is False and r["answer"]["kind"] == "passages_as_stored"
    assert r["passages"][0]["id"] == "faw-02" and r["passages"][0]["source"]["url"].startswith("https://")
    assert all(f"[{p['id']}]" in r["answer"]["text"] for p in r["passages"])


def test_an_unmatched_question_is_sent_to_the_kisan_call_centre_not_guessed(b):
    seller(b)
    r = ask(b, "my tractor engine makes a noise", lang="en").json()
    assert r["outcome"] == "escalated" and r["answer"] is None and r["passages"] == [] and r["confidence"] == "low"
    assert "1800-180-1551" in r["said"] and r["helpline"]["verified"] is True


def test_a_photo_with_no_key_is_an_escalation(b):
    seller(b)
    r = ask(b, files={"photo": ("leaf.jpg", b"\xff\xd8fakejpeg", "image/jpeg")}).json()
    assert r["outcome"] == "escalated" and r["mode"] == "fallback" and "photo was not read" in r["notes"][0]
    k = ask(b, "ಮೆಕ್ಕೆಜೋಳ").json()  # Kannada text with no key
    assert k["outcome"] == "escalated"


def test_a_fake_model_that_recommends_a_banned_pesticide_is_blocked_with_the_reason(b):
    seller(b)
    b.app.state.ai.gemini = FakeGemini({"answer": "Spray Endosulfan into the whorl.", "passage_ids": ["faw-02"]})
    r = ask(b, "fall armyworm in the whorl, which spray", lang="en").json()
    assert r["outcome"] == "blocked" and r["answer"] is None and r["passages"] == []
    assert r["refusal"]["code"] == "BANNED_PESTICIDE" and r["refusal"]["named"][0]["name"] == "Endosulfan"
    assert "banned" in r["said"] and "1800-180-1551" in r["said"]
    assert "Endosulfan into the whorl" not in json.dumps(r)


def test_model_wording_that_names_a_pesticide_the_passages_do_not_is_not_used(b):
    seller(b)
    b.app.state.ai.gemini = FakeGemini({"answer": "Use imidacloprid on the whorl.", "passage_ids": ["faw-02"]})
    r = ask(b, "fall armyworm in the whorl, which spray", lang="en").json()
    assert r["outcome"] == "answered" and r["answer"]["ai"] is False and "imidacloprid" in r["notes"][-1]


def test_live_wording_from_the_passages_is_used_and_labelled(b):
    seller(b)
    b.app.state.ai.gemini = FakeGemini({"answer": "Aim spinetoram at the whorl, as UAS Bangalore says.",
                                        "passage_ids": ["faw-02"]})
    r = ask(b, "fall armyworm in the whorl, which spray", lang="en").json()
    assert r["outcome"] == "answered" and r["mode"] == "live"
    assert r["answer"] == {"ai": True, "mode": "live", "kind": "worded_from_passages", "cites": ["faw-02"],
                           "text": "Aim spinetoram at the whorl, as UAS Bangalore says.",
                           "label": "worded by the language model from the cited passages only"}
    assert r["confidence"] == "high"  # from the retrieval score, whatever the model says


# ================================================================== gains

def test_gains_are_public_and_read_from_the_evidence_of_record(b):
    r = b.c.get("/api/gains")
    assert r.status_code == 200
    g = r.json()
    assert set(g["parties"]) == {"farmer", "trader_or_buyer", "transporter", "warehouse", "bank", "cafe", "bele"}
    ev = json.loads((ROOT / "evidence" / "R-where-when_maize_20261210-0923.json").read_text())["where_variants"]["within_60km"]
    assert g["parties"]["farmer"][0]["figure"] == ev["mean_gain_when_better_per_qtl"] == 99.8
    assert g["measured"]["harness"]["approval_attacks_refused"] == 557 == g["measured"]["harness"]["approval_attacks"]
    assert g["measured"]["harness"]["invariant_violations"] == 0 and g["measured"]["harness"]["lots"] == 200
    assert g["measured"]["village_load"]["saving_3_lots_per_qtl"] == 50.0
    assert all(x["basis"] in ("rule", "measured", "assumed") for rows in g["parties"].values() for x in rows)
    assert "—" not in r.text


# ================================================================== privacy

def test_no_farmer_endpoint_answers_another_role_and_no_response_leaks_a_rival_or_bid(b):
    v = seller(b)
    add_crop(b, 10)
    farmer_gets = ["/api/farmer/agenda", "/api/passbook/statement", "/api/guarantee/quote"]
    for path in farmer_gets:
        for k in (b.buyer, b.op, b.demo):
            assert b.c.get(path, headers=k).status_code in (401, 403), path
        assert b.c.get(path).status_code == 401, path
    for path in farmer_gets:
        t = b.c.get(path, headers=b.person()).text
        assert "buyer_name" not in t and "bid_id" not in t, path
    # the lot's own farmer key opens his agenda too, and shows his own case only
    t = b.c.get("/api/farmer/agenda", headers=b.farmer[v["case_id"]]).text
    assert v["case_id"] in t and CANARY_NAME not in t


def test_alert_price_line_is_in_the_farmer_language(tmp_path):
    """Hunt 18 Dec: a Kannada, Telugu or Hindi alert printed the mandi in English letters and the price book's English
    note "(illustrative price, not market data (no data downloaded for this crop))" inside the sentence."""
    from bele.levels.retention.agenda import Agenda
    data = {"crop": "onion", "phase": "growing", "days_to_harvest": 14, "harvest_date": "2027-01-01",
            "preharvest_from": "2026-12-18", "mandi": "Honnali",
            "price": {"per_qtl": 1165.0, "as_of": None,
                      "source": "illustrative price, not market data (no data downloaded for this crop)"}}
    for lang, mandi in (("kn", "ಹೊನ್ನಾಳಿ"), ("te", "హొన్నాళి"), ("hi", "होन्नाली")):
        s = Agenda.render(None, data, lang)
        assert mandi in s and "Honnali" not in s and "illustrative" not in s, (lang, s)
    assert "Honnali" in Agenda.render(None, data, "en")
