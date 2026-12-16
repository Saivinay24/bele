"""English as a farmer language (17 Dec 2026): registered beside Kannada, Telugu and Hindi, offered only when
BELE_LANGS names it (scripts/start_prototype.sh does), and a whole sale runs to paid in English with the same rupee
figures as the Kannada sale."""
from __future__ import annotations

import re

import pytest
from fastapi.testclient import TestClient

from bele.agent import messages as MSG
from bele.lang import LANGUAGES, REGISTRY, get, offered, placeholders
from bele.voice.gemini import ground, numbers_in, plausibility
from test_lang import CASES, RUPEES, _agent_lines, _app, _sell

INDIC = re.compile("[ऀ-ॿఀ-౿ಀ-೿]")


def test_english_is_registered_but_offered_only_when_named(monkeypatch):
    assert list(LANGUAGES) == ["kn", "te", "hi"] and list(REGISTRY) == ["kn", "te", "hi", "en"]
    L = get("en")
    assert (L.speech_locale, L.voice, L.alt_voice) == ("en-IN", "en-IN-PrabhatNeural", "en-IN-NeerjaNeural")
    assert L.native_checked is False
    monkeypatch.delenv("BELE_LANGS", raising=False)
    assert offered() == ["kn", "te", "hi"]
    monkeypatch.setenv("BELE_LANGS", "kn,te,hi,en")
    assert offered() == ["kn", "te", "hi", "en"]


def test_the_english_farmer_table_has_every_key_with_the_farmers_placeholders():
    kn, en = get("kn"), get("en")
    assert set(en.messages) == set(kn.messages)
    for key, text in en.messages.items():
        assert placeholders(text) == placeholders(kn.messages[key]), key
        assert not INDIC.search(text) and "—" not in text, key
    assert set(en.crops) == set(kn.crops) and set(en.tap_words) == set(kn.tap_words)


@pytest.mark.parametrize("text,value", [
    ("20 quintal maize", 20), ("twenty quintal maize", 20), ("Twenty quintal", 20), ("I owe Manjunath 15000", 15000),
    ("15 thousand", 15000), ("fifteen thousand", 15000), ("Fifteen Thousand rupees", 15000), ("1,480 a quintal", 1480),
    ("twenty five", 25), ("twenty-five", 25), ("two and a half rupees interest", 2.5), ("2 lakh", 200000),
    ("one hundred and twenty", 120),
])
def test_english_amounts_are_read_typed_or_spoken(text, value):
    assert value in numbers_in(text, "en"), (text, sorted(numbers_in(text, "en")))
    assert ground(text, "x", value, text, True, "en").grounded


def test_an_english_debt_left_unfilled_is_asked_back():
    raw = {"transcript": "20 quintal maize. I owe Prakash 5000.", "has_dues": False}
    assert [c.name for c in plausibility(raw, "en")] == ["dues"]
    assert plausibility({"transcript": "20 quintal maize.", "has_dues": False}, "en") == []


@pytest.mark.parametrize("name,fn,args,kw", CASES, ids=[c[0] for c in CASES])
def test_every_message_renders_in_english_with_the_same_figures(name, fn, args, kw):
    s, en = getattr(MSG, fn)(*args, **kw, lang="en")
    kn, en_kn = getattr(MSG, fn)(*args, **kw)
    assert en == en_kn and s and "{" not in s and not INDIC.search(s)
    assert sorted(RUPEES.findall(s)) == sorted(RUPEES.findall(kn)), (s, kn)


def test_meta_offers_english_when_enabled(tmp_path, monkeypatch):
    with TestClient(_app(tmp_path, "m.db", monkeypatch, langs="kn,te,hi,en")) as c:
        m = c.get("/api/meta").json()
    assert [x["code"] for x in m["languages"]] == ["kn", "te", "hi", "en"]
    en = next(x for x in m["languages"] if x["code"] == "en")
    assert en == {"code": "en", "name": "English", "name_en": "English", "native_checked": False, "speech_lang": "en-IN"}
    assert m["crops"]["maize"]["names"]["en"] == "maize"


def test_english_is_refused_where_it_is_not_offered(tmp_path, monkeypatch):
    with TestClient(_app(tmp_path, "r.db", monkeypatch)) as c:
        assert [x["code"] for x in c.get("/api/meta").json()["languages"]] == ["kn", "te", "hi"]
        r = c.post("/api/farmers/otp", json={"phone": "9900011122"}).json()["simulated_sms"]
        r = c.post("/api/farmers/verify", json={"phone": "9900011122", "code": r.split("code is ")[1][:6],
                                                "name": "Basavaraj", "lang": "en"})
        assert r.status_code == 422 and r.json()["error"]["code"] == "INVALID_INPUT"


def test_a_full_sale_runs_to_paid_in_english(tmp_path, monkeypatch):
    with TestClient(_app(tmp_path, "kn.db", monkeypatch, langs="kn,te,hi,en")) as c:
        kannada = _sell(c, "kn")
    with TestClient(_app(tmp_path, "en.db", monkeypatch, langs="kn,te,hi,en")) as c:
        v = _sell(c, "en")
    lines, kn_lines = _agent_lines(v), _agent_lines(kannada)
    assert v["state"] == "paid" and v["lang"] == "en" and len(lines) == len(kn_lines) >= 8
    for d, k in zip(lines, kn_lines):
        assert d["lang"] == "en" and d["text"] and "kn" not in d and not INDIC.search(d["text"]), d["text"]
        assert re.search(r"[A-Za-z]{3,}", d["text"]), d["text"]
        assert sorted(RUPEES.findall(d["text"])) == sorted(RUPEES.findall(k["text"])), (d["text"], k["text"])
        assert d["en"] == k["en"]
    taps = [e["data"] for e in v["events"] if e["type"] == "said" and e["actor"] == "farmer"]
    assert taps and all(t["lang"] == "en" and (t["text"] in get("en").tap_words.values() or t["text"].isdigit())
                        for t in taps)
    said_yes = [e["data"]["utterance"] for e in v["events"] if e["type"] == "approval" and e["actor"] == "farmer"]
    assert said_yes and all(u in get("en").tap_words.values() for u in said_yes), said_yes
    assert v["last_message"] == lines[-1]["text"] and v["last_message_kn"] is None
    assert v["settlement"]["farmer_paise"] == kannada["settlement"]["farmer_paise"]
