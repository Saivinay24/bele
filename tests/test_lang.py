"""The language layer (16 Dec 2026): one registry, a table per language, Kannada unchanged byte for byte, and the
whole sale run end to end in Telugu and in Hindi with the same rupee figures as in Kannada."""
from __future__ import annotations

import importlib.util
import json
import re
import sqlite3
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from bele.adapters.simulated import BUYERS, PriceBook
from bele.agent import messages as MSG
from bele.api.app import create_app
from bele.lang import (
    DEFAULT,
    EN_ONLY_PLACEHOLDERS,
    LANGUAGES,
    en_messages,
    get,
    placeholders,
)
from bele.voice.gemini import ground, numbers_in, plausibility, rate_check
from bele.wiring import DEMO_PRICES

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE / "golden"))
from message_cases import CASES
from test_api import FLAT

SCRIPTS = {"kn": re.compile("[ಀ-೿]"), "te": re.compile("[ఀ-౿]"), "hi": re.compile("[ऀ-ॿ]")}
ANY_FARMER_SCRIPT = re.compile("[ऀ-ॿఀ-೿]")
RUPEES = re.compile(r"₹-?\d+(?:,\d+)*")


# ------------------------------------------------------------------ Kannada is unchanged

GOLDEN = json.loads((HERE / "golden" / "messages_kn.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("name,fn,args,kw", CASES, ids=[c[0] for c in CASES])
def test_kannada_messages_are_byte_identical_to_the_snapshot(name, fn, args, kw):
    kn, en = getattr(MSG, fn)(*args, **kw)
    assert (kn, en, MSG.kn_names(kn)) == (GOLDEN[name]["kn"], GOLDEN[name]["en"], GOLDEN[name]["kn_named"])
    assert getattr(MSG, fn)(*args, **kw, lang="kn") == (kn, en)


def test_every_message_function_is_in_the_snapshot():
    import inspect

    public = {n for n, f in inspect.getmembers(MSG, inspect.isfunction)
              if f.__module__ == MSG.__name__ and not n.startswith("_")}
    helpers = {"rs", "qtl", "rate_words", "months_words", "kn_names", "names", "crop_name", "at"}
    assert public - helpers == {c[1] for c in CASES}


def test_kannada_tables_and_prompts_are_unchanged():
    from bele.api import app as A
    from bele.voice import gemini as G

    g = json.loads((HERE / "golden" / "tables_kn.json").read_text(encoding="utf-8"))
    kn = get("kn")
    assert kn.crops == g["crops"] and kn.names == g["names"] and kn.tap_words == g["tap_words"] == A.TAP_WORDS
    assert {k: float(v) for k, v in kn.number_words.items()} == {k: float(v) for k, v in g["number_words"].items()}
    assert kn.multipliers == g["multipliers"] and list(kn.debt_words) == g["debt_words"]
    assert G.listing_prompt("kn") == G.LISTING_PROMPT == g["listing_prompt"]
    assert G.intent_prompt("Shall I go ahead?", "kn") == g["intent_prompt"]
    assert G.style("kn") == G.STYLE == g["style"]


# ------------------------------------------------------------------ the registry and the tables

def test_the_registry_has_three_languages_none_native_checked_yet():
    assert DEFAULT == "kn" and list(LANGUAGES) == ["kn", "te", "hi"]
    for L in LANGUAGES.values():
        assert L.native_checked is False and L.checked_by is None and L.checked_on is None
    assert (get("te").voice, get("te").alt_voice) == ("te-IN-MohanNeural", "te-IN-ShrutiNeural")
    assert (get("hi").voice, get("hi").alt_voice) == ("hi-IN-MadhurNeural", "hi-IN-SwaraNeural")
    assert (get("kn").voice, get("kn").alt_voice) == ("kn-IN-GaganNeural", "kn-IN-SapnaNeural")
    with pytest.raises(ValueError):
        get("ta")


def test_every_message_key_is_in_every_language_and_in_english():
    keys = set(en_messages())
    for code, L in LANGUAGES.items():
        assert set(L.messages) == keys, (code, set(L.messages) ^ keys)


def test_placeholders_agree_across_languages_for_every_key():
    """A sentence that drops a figure in one language would say less to that farmer. The farmer languages must
    carry exactly the same placeholders; the English mirror may carry more only where EN_ONLY_PLACEHOLDERS says."""
    for key, en in en_messages().items():
        kn = placeholders(get("kn").messages[key])
        for code in LANGUAGES:
            assert placeholders(get(code).messages[key]) == kn, (code, key)
        assert placeholders(en) == kn | EN_ONLY_PLACEHOLDERS.get(key, set()), key


def test_each_table_is_written_in_its_own_script():
    for code, L in LANGUAGES.items():
        for key, text in L.messages.items():
            letters = ANY_FARMER_SCRIPT.findall(text)
            assert letters or not re.sub(r"\{[^}]*\}", "", text).strip(" :.,0123456789"), (code, key)
            assert all(SCRIPTS[code].match(ch) for ch in letters), (code, key)
        for table in (L.crops, L.tap_words):
            assert all(SCRIPTS[code].search(v) for v in table.values()), code
        assert set(L.crops) == set(get("kn").crops)
        assert set(L.tap_words) == set(get("kn").tap_words)


def test_every_buyer_is_named_in_the_farmers_script():
    for code in ("te", "hi"):
        for b in BUYERS:
            local = MSG.names(b.name, code)
            assert SCRIPTS[code].search(local) and not re.search("[A-Za-z]{3,}", local), (code, b.name, local)


@pytest.mark.parametrize("code", ["te", "hi"])
@pytest.mark.parametrize("name,fn,args,kw", CASES, ids=[c[0] for c in CASES])
def test_every_message_renders_in_telugu_and_hindi_with_the_same_figures(code, name, fn, args, kw):
    s, en = getattr(MSG, fn)(*args, **kw, lang=code)
    kn, en_kn = getattr(MSG, fn)(*args, **kw)
    assert en == en_kn  # the English mirror does not depend on the farmer's language
    assert s and "{" not in s and "}" not in s
    assert not SCRIPTS["kn"].search(s) and SCRIPTS[code].search(s)
    assert sorted(RUPEES.findall(s)) == sorted(RUPEES.findall(kn)), (s, kn)


STRAY_SCAN = ["src/bele/agent/messages.py", "src/bele/agent/orchestrator.py", "src/bele/agent/case.py",
              "src/bele/api/app.py", "src/bele/voice/gemini.py", "src/bele/voice/azure.py", "src/bele/constants.py",
              "src/bele/repos/store.py"]


@pytest.mark.parametrize("path", STRAY_SCAN)
def test_no_farmer_language_text_outside_the_language_tables(path):
    """Kannada, Telugu or Devanagari letters anywhere in these files (code, comments, docstrings) mean a sentence or
    a word escaped the tables, and the next language would silently be read Kannada there."""
    hits = [(i, line.strip()[:60]) for i, line in enumerate((ROOT / path).read_text(encoding="utf-8").splitlines(), 1)
            if ANY_FARMER_SCRIPT.search(line)]
    assert hits == [], hits


# ------------------------------------------------------------------ hearing: numbers per language
# the same cases as the Kannada grounding tests in test_voice_checks.py, in every language

GROUNDING = {
    "kn": {"eighteen_bags": "ಹದಿನೆಂಟು ಚೀಲ", "twenty_five_thousand": "ಇಪ್ಪತ್ತೈದು ಸಾವಿರ ಬಾಕಿ",
           "two_and_a_half_thousand": "ಎರಡೂವರೆ ಸಾವಿರ", "fifteen_hundred": "ಸಾವಿರದ ಐನೂರು",
           "hundred_twenty": "ನೂರ ಇಪ್ಪತ್ತು", "two_and_a_half_rupees": "ಎರಡೂವರೆ ರೂಪಾಯಿ ಬಡ್ಡಿ",
           "two_rupees": "ಎರಡು ರೂಪಾಯಿ ಬಡ್ಡಿ", "eighteen_sentence": "ಹದಿನೆಂಟು ಚೀಲ ಮೆಕ್ಕೆಜೋಳ ಇದೆ",
           "native_digits": "೨೫ ಸಾವಿರ",
           "debt_story": "ಮಂಜುನಾಥ ಅವರಿಗೆ ಹದಿನೈದು ಸಾವಿರ ಬಾಕಿ, ಎರಡೂವರೆ ರೂಪಾಯಿ ಬಡ್ಡಿ",
           "unfilled_debt": "ಇಪ್ಪತ್ತು ಕ್ವಿಂಟಾಲ್ ಮೆಕ್ಕೆಜೋಳ ಇದೆ. ಪ್ರಕಾಶ್ ಅವರಿಗೆ 5000 ಬಾಕಿ ಇದೆ.",
           "no_debt": "ಇಪ್ಪತ್ತು ಕ್ವಿಂಟಾಲ್ ಮೆಕ್ಕೆಜೋಳ ಇದೆ.", "forty_bags": "ನಲವತ್ತು ಚೀಲ",
           "one_word_25": "ಇಪ್ಪತ್ತೈದು"},
    "te": {"eighteen_bags": "పద్దెనిమిది బస్తాలు", "twenty_five_thousand": "ఇరవై ఐదు వేలు బాకీ",
           "two_and_a_half_thousand": "రెండున్నర వేలు", "fifteen_hundred": "వెయ్యి ఐదు వందలు",
           "hundred_twenty": "నూట ఇరవై", "two_and_a_half_rupees": "రెండున్నర రూపాయల వడ్డీ",
           "two_rupees": "రెండు రూపాయల వడ్డీ", "eighteen_sentence": "పద్దెనిమిది బస్తాల మొక్కజొన్న ఉంది",
           "native_digits": "౨౫ వేలు",
           "debt_story": "మంజునాథ్ గారికి పదిహేను వేలు బాకీ, రెండున్నర రూపాయల వడ్డీ",
           "unfilled_debt": "ఇరవై క్వింటాళ్ళ మొక్కజొన్న ఉంది. ప్రకాష్ గారికి 5000 బాకీ ఉంది.",
           "no_debt": "ఇరవై క్వింటాళ్ళ మొక్కజొన్న ఉంది.", "forty_bags": "నలభై బస్తాలు",
           "one_word_25": "ఇరవయ్యైదు"},
    "hi": {"eighteen_bags": "अठारह बोरी", "twenty_five_thousand": "पच्चीस हज़ार बकाया",
           "two_and_a_half_thousand": "ढाई हज़ार", "fifteen_hundred": "एक हज़ार पाँच सौ",
           "hundred_twenty": "एक सौ बीस", "two_and_a_half_rupees": "ढाई रुपये सैकड़ा ब्याज",
           "two_rupees": "दो रुपये सैकड़ा ब्याज", "eighteen_sentence": "अठारह बोरी मक्का है।",
           "native_digits": "२५ हज़ार",
           "debt_story": "मंजुनाथ जी का पंद्रह हज़ार बकाया, ढाई रुपये सैकड़ा ब्याज",
           "unfilled_debt": "बीस क्विंटल मक्का है। प्रकाश जी का 5000 उधार है।",
           "no_debt": "बीस क्विंटल मक्का है।", "forty_bags": "चालीस बोरी",
           "one_word_25": "पच्चीस"},
}
LANGS = list(GROUNDING)


@pytest.mark.parametrize("code", LANGS)
def test_every_number_from_1_to_99_has_a_word(code):
    have = {int(v) for v in get(code).number_words.values() if float(v).is_integer()}
    assert set(range(1, 100)) <= have


@pytest.mark.parametrize("code", LANGS)
def test_spoken_amounts_are_read_as_numbers(code):
    g = GROUNDING[code]
    assert 18.0 in numbers_in(g["eighteen_bags"], code)
    assert 25000.0 in numbers_in(g["twenty_five_thousand"], code)
    assert 2500.0 in numbers_in(g["two_and_a_half_thousand"], code)
    assert 1500.0 in numbers_in(g["fifteen_hundred"], code)
    assert 120.0 in numbers_in(g["hundred_twenty"], code)
    assert 2.5 in numbers_in(g["two_and_a_half_rupees"], code)
    assert 25000.0 in numbers_in(g["native_digits"], code)
    assert 25.0 in numbers_in(g["one_word_25"], code)
    assert ground(g["eighteen_sentence"], "quantity", 18, g["eighteen_bags"].split()[0], True, code).grounded
    assert not ground(g["eighteen_sentence"], "quantity", 180, g["eighteen_bags"].split()[0], True, code).grounded


@pytest.mark.parametrize("code", LANGS)
def test_two_and_a_half_rupees_reported_as_two_is_flagged(code):
    g = GROUNDING[code]
    tr, span = g["debt_story"], g["two_and_a_half_rupees"].replace(" सैकड़ा", "").replace(" ब्याज", " सैकड़ा ब्याज")
    span = next(s for s in (g["two_and_a_half_rupees"], span) if s in tr)
    wrong = rate_check({"interest_rate_pct_per_year": 24, "interest_span": span}, tr, code)
    assert [f.name for f in wrong] == ["interest_rate"] and not wrong[0].grounded
    assert rate_check({"interest_rate_pct_per_year": 30, "interest_span": span}, tr, code) == []
    assert rate_check({"interest_rate_pct_per_year": 24, "interest_span": g["two_rupees"]}, g["two_rupees"], code) == []


@pytest.mark.parametrize("code", LANGS)
def test_a_debt_in_the_words_that_was_not_filled_in_is_asked_about(code):
    raw = {"transcript": GROUNDING[code]["unfilled_debt"], "quantity": 20, "quantity_unit": "quintal",
           "has_dues": False}
    assert [f.name for f in plausibility(raw, code)] == ["dues"]
    raw["transcript"] = GROUNDING[code]["no_debt"]
    assert plausibility(raw, code) == []


@pytest.mark.parametrize("code", LANGS)
def test_bags_without_a_weight_are_asked_back_not_assumed(code):
    raw = {"quantity": 40, "quantity_unit": "bag", "bag_kg": None, "quantity_span": GROUNDING[code]["forty_bags"],
           "has_dues": False}
    flags = plausibility(raw, code)
    assert [f.name for f in flags] == ["quantity"] and "kilos a bag holds" in flags[0].reason
    assert plausibility({**raw, "bag_kg": 60}, code) == []


def test_telugu_compounds_heard_as_one_word_and_hindi_fractions():
    te = get("te").number_words
    assert te["ఇరవైఐదు"] == te["ఇరవయ్యైదు"] == 25 and te["ముప్పయ్యొకటి"] == 31 and te["నలభయ్యారు"] == 46
    assert te["ఒకటిన్నర"] == 1.5 and te["పదిన్నర"] == 10.5
    assert 3500.0 in numbers_in("साढ़े तीन हज़ार", "hi")
    assert 1500.0 in numbers_in("डेढ़ हज़ार", "hi")
    assert 2.25 in numbers_in("सवा दो", "hi") and 1.75 in numbers_in("पौने दो", "hi")
    assert 18.0 in numbers_in("अठारह।", "hi")  # the danda is not part of the word


@pytest.mark.parametrize("code", LANGS)
def test_hearing_prompts_are_filled_from_the_table(code):
    from bele.voice.gemini import intent_prompt, listing_prompt, listing_schema

    L = get(code)
    p, q = listing_prompt(code), intent_prompt("Shall I go ahead?", code)
    assert L.name_en in p and L.listen["bag"] in p and L.listen["interest"] in p and "{" not in p
    assert L.listen["yes"] in q and L.listen["no"] in q and "Shall I go ahead?" in q
    assert f"{L.script} script for {L.name_en}" in listing_schema(code)["properties"]["transcript"]["description"]
    if code != "kn":
        assert not SCRIPTS["kn"].search(p + q)


def test_the_speaking_style_line_names_the_language():
    from bele.voice.gemini import style

    assert "Telugu" in style("te") and "Hindi" in style("hi") and "Kannada" in style("kn")


# ------------------------------------------------------------------ the farmer record on an old database

OLD_SCHEMA = """
CREATE TABLE farmers (farmer_id VARCHAR NOT NULL PRIMARY KEY, name VARCHAR NOT NULL, phone_last4 VARCHAR NOT NULL,
                      created_at DATETIME NOT NULL);
INSERT INTO farmers VALUES ('FOLD0000001', 'Basavaraj', '1122', '2026-12-10 09:00:00');
"""


def test_a_database_made_before_the_language_column_keeps_working(tmp_path):
    db = tmp_path / "old.db"
    con = sqlite3.connect(db)
    con.executescript(OLD_SCHEMA)
    con.close()
    app = create_app(f"sqlite:///{db}", price_book=PriceBook(DEMO_PRICES, {"maize": "test"}), ranges=FLAT,
                     voice_enabled=False, demo=True)
    with TestClient(app):
        server = app.state.agent  # noqa: F841  (the app opened and migrated the database)
    cols = [r[1] for r in sqlite3.connect(db).execute("PRAGMA table_info(farmers)")]
    assert "lang" in cols
    row = sqlite3.connect(db).execute("SELECT name, lang FROM farmers").fetchall()
    assert row == [("Basavaraj", "kn")]  # the farmer from before is Kannada, as he was
    from bele.repos.store import ServerStore

    s = ServerStore(app.state.agent.store.engine)  # opening it again does not try to add the column twice
    s.set_farmer_lang("FOLD0000001", "te")
    assert s.farmer("FOLD0000001")["lang"] == "te"


# ------------------------------------------------------------------ the whole sale over HTTP, per language

def _app(tmp_path, name, monkeypatch, langs=None):
    monkeypatch.setenv("BELE_DEMO_IDS", "694")  # the same lot id, so the same simulated bids, in every run
    if langs:
        monkeypatch.setenv("BELE_LANGS", langs)
    return create_app(f"sqlite:///{tmp_path / name}", price_book=PriceBook(DEMO_PRICES, {"maize": "test"}),
                      ranges=FLAT, voice_enabled=False, demo=True)


SAMPLE = {"lot": {"crop": "maize", "quantity_qtl": 20, "home_mandi": "Davangere", "village_cluster": "Mayakonda"},
          "dues": {"trader_id": "T01", "trader_name": "Manjunath", "principal_rupees": 15000, "rate_pa": 0.24,
                   "days_outstanding": 120}}


def _register(c, lang, phone="9900011122"):
    sms = c.post("/api/farmers/otp", json={"phone": phone}).json()["simulated_sms"]
    r = c.post("/api/farmers/verify", json={"phone": phone, "code": sms.split("code is ")[1][:6], "name": "Basavaraj",
                                            "lang": lang})
    r.raise_for_status()
    assert r.json()["lang"] == lang
    return {"x-bele-person": r.json()["person_key"]}


def _sell(c, lang) -> dict:
    """Register in `lang`, list the sample lot (with the lender's dues), say yes to sharing, yes to telling the
    lender, wait for the bids, choose the best, confirm, let the buyer pay in and the truck load, yes to the slip."""
    demo = {"authorization": "Bearer " + c.post("/api/demo/session").json()["demo_key"]}
    person = _register(c, lang)
    v = c.post("/api/cases", json=SAMPLE, headers=person).json()
    assert v["lang"] == lang
    cid, me = v["case_id"], {"authorization": f"Bearer {v['farmer_key']}"}
    seen = []
    for _ in range(40):
        v = c.get(f"/api/cases/{cid}", headers=me).json()
        if v["terminal"]:
            break
        p = v["pending"] or {}
        kind = p.get("kind")
        seen.append(kind or v["state"])
        if kind in ("consent", "tell_trader", "payout", "confirm"):
            c.post(f"/api/cases/{cid}/reply", json={"intent": "yes"}, headers=me).raise_for_status()
        elif kind == "dues_dispute":
            c.post(f"/api/cases/{cid}/reply", json={"intent": "choose_option", "option": 1}, headers=me).raise_for_status()
        elif kind == "choose":
            o = p["options"][0]
            assert o["buyer_name_local"] == MSG.names(o["buyer_name"], lang)
            assert ("buyer_name_kn" in o) == (lang == "kn")
            c.post(f"/api/cases/{cid}/reply", json={"intent": "choose_option", "option": 1}, headers=me).raise_for_status()
        else:  # bid round, lender's window, buyer's money, truck: let the clock run
            c.post("/api/demo/advance", json={"minutes": 720}, headers=demo).raise_for_status()
    assert v["state"] == "paid", seen
    assert {"consent", "tell_trader", "choose", "confirm", "payout"} <= set(seen), seen
    return v


def _agent_lines(v) -> list[dict]:
    return [e["data"] for e in v["events"] if e["type"] in ("said", "receipt_sent") and e["actor"] != "farmer"]


@pytest.fixture()
def kannada_sale(tmp_path, monkeypatch):
    with TestClient(_app(tmp_path, "kn.db", monkeypatch)) as c:
        return _sell(c, "kn")


@pytest.mark.parametrize("lang", ["te", "hi"])
def test_a_full_sale_runs_in_the_farmers_language_with_the_same_figures(lang, tmp_path, monkeypatch, kannada_sale):
    with TestClient(_app(tmp_path, f"{lang}.db", monkeypatch)) as c:
        v = _sell(c, lang)
    kn_lines, lines = _agent_lines(kannada_sale), _agent_lines(v)
    assert len(lines) == len(kn_lines) and len(lines) >= 8
    for d, k in zip(lines, kn_lines):
        assert d["lang"] == lang and d["text"] and "kn" not in d
        assert not SCRIPTS["kn"].search(d["text"]) and SCRIPTS[lang].search(d["text"]), d["text"]
        assert not re.search(r"\b(the|and|your|with|lender|warehouse|loan)\b", d["text"], re.IGNORECASE), d["text"]
        assert sorted(RUPEES.findall(d["text"])) == sorted(RUPEES.findall(k["text"])), (d["text"], k["text"])
        assert d["en"] == k["en"]  # the operator's mirror reads the same whatever the farmer's language
        assert k["kn"] == k["text"] and k["lang"] == "kn"
    # what the farmer tapped is logged in his language too, never under "kn"
    taps = [e["data"] for e in v["events"] if e["type"] == "said" and e["actor"] == "farmer"]
    assert taps and all(t["lang"] == lang and "kn" not in t and (t["text"] in get(lang).tap_words.values() or t["text"].isdigit()) for t in taps)
    # and every yes he tapped is written to the approval in his words
    said_yes = [e["data"]["utterance"] for e in v["events"] if e["type"] == "approval" and e["actor"] == "farmer"]
    assert said_yes and all(u in get(lang).tap_words.values() for u in said_yes), said_yes
    assert v["lang"] == lang and v["last_message"] == lines[-1]["text"] and v["last_message_kn"] is None
    assert kannada_sale["last_message_kn"] == kannada_sale["last_message"]
    assert v["settlement"]["farmer_paise"] == kannada_sale["settlement"]["farmer_paise"]


def test_the_case_language_defaults_to_the_farmers_and_a_lot_can_override_it(tmp_path, monkeypatch):
    with TestClient(_app(tmp_path, "d.db", monkeypatch)) as c:
        person = _register(c, "te")
        assert c.post("/api/cases", json=SAMPLE, headers=person).json()["lang"] == "te"
        assert c.post("/api/farmers/lang", json={"lang": "hi"}, headers=person).json() == {"lang": "hi"}
        assert c.post("/api/cases", json={**SAMPLE, "lot": {**SAMPLE["lot"], "village_cluster": "Anagodu"}},
                      headers=person).json()["lang"] == "hi"
        v = c.post("/api/cases", json={**SAMPLE, "lang": "kn"}, headers=person).json()
        assert v["lang"] == "kn" and v["last_message_kn"] == v["last_message"]


def test_meta_lists_the_languages_and_each_crops_names(tmp_path, monkeypatch):
    with TestClient(_app(tmp_path, "m.db", monkeypatch)) as c:
        m = c.get("/api/meta").json()
    assert m["default_language"] == "kn"
    assert [x["code"] for x in m["languages"]] == ["kn", "te", "hi"]
    assert {x["code"]: x["speech_lang"] for x in m["languages"]} == {"kn": "kn-IN", "te": "te-IN", "hi": "hi-IN"}
    assert all(x["native_checked"] is False and x["name"] and x["name_en"] for x in m["languages"])
    assert m["crops"]["maize"]["names"] == {"kn": get("kn").crops["maize"], "te": get("te").crops["maize"],
                                            "hi": get("hi").crops["maize"], "en": "maize"}
    assert m["crops"]["maize"]["kannada"] == get("kn").crops["maize"]


def test_an_unknown_or_not_offered_language_is_refused_with_the_usual_envelope(tmp_path, monkeypatch):
    with TestClient(_app(tmp_path, "r.db", monkeypatch, langs="kn,te")) as c:
        m = c.get("/api/meta").json()
        assert [x["code"] for x in m["languages"]] == ["kn", "te"] and set(m["crops"]["maize"]["names"]) == {"kn", "te", "en"}
        person = _register(c, "te")
        for code in ("hi", "xx"):  # hi is registered but not offered here
            for r in (c.post("/api/cases", json={**SAMPLE, "lang": code}, headers=person),
                      c.post("/api/farmers/lang", json={"lang": code}, headers=person),
                      c.post("/api/tts", json={"text": "x", "lang": code}, headers=person)):
                assert r.status_code == 422 and r.json()["error"]["code"] == "INVALID_INPUT", r.json()
        r = c.post("/api/voice/listing", files={"audio": ("a.wav", b"RIFF", "audio/wav")}, data={"lang": "xx"},
                   headers=person)
        assert r.status_code in (422, 503)  # voice is off in tests: either refusal is before any speech service


# ------------------------------------------------------------------ the review sheet cannot drift

def _review():
    spec = importlib.util.spec_from_file_location("lang_review", ROOT / "scripts" / "lang_review.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_the_committed_review_sheet_matches_the_tables():
    assert (ROOT / "docs" / "LANG_REVIEW.md").read_text(encoding="utf-8") == _review().render()


def test_the_review_sheet_has_no_em_dashes_and_lists_the_least_sure_first():
    text = _review().render()
    assert "—" not in text
    assert text.index("Least sure") < text.index("## Telugu")
    for code in ("te", "hi"):
        for key in get(code).messages:
            assert f"`{key}`" in text
