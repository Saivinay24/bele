"""Lyzr as a second provider behind the AI door: routes only text purposes, never audio or images, checks the schema,
and on any failure the same call goes to Gemini (or to the labelled fallback) exactly as before."""

from __future__ import annotations

import json

from sqlalchemy import create_engine

from bele.levels._ai import AI, Meter
from bele.levels._lyzr import Lyzr, conforms

INTENT = {"type": "OBJECT", "properties": {"intent": {"type": "STRING", "enum": ["price", "unknown"]}},
          "required": ["intent"]}


class FakeTransport:
    def __init__(self, answer):
        self.answer, self.calls = answer, []

    def __call__(self, method, path, body=None):
        self.calls.append((method, path, body))
        if method == "GET":
            return [{"_id": "a1", "name": "bele-seller", "provider_id": "openai", "model": "gpt-4o"}]
        if isinstance(self.answer, Exception):
            raise self.answer
        return {"response": self.answer, "prompt_tokens": 10, "completion_tokens": 3}


class FakeGemini:
    models, last_model, on_usage = ("g",), "gemini-test", None

    def __init__(self, data):
        self.data, self.calls = data, 0

    def _call(self, models, body):
        self.calls += 1
        return {"candidates": [{"content": {"parts": [{"text": json.dumps(self.data)}]}}],
                "usageMetadata": {"promptTokenCount": 5, "candidatesTokenCount": 2}}


def make(answer, gemini_data=None, purposes=frozenset({"farmer_ask_intent"})):
    meter = Meter(create_engine("sqlite://"))
    t = FakeTransport(answer)
    g = FakeGemini(gemini_data) if gemini_data is not None else None
    return AI(meter, g, Lyzr("k", purposes, transport=t)), t, g, meter


def test_routed_text_purpose_is_answered_by_lyzr_and_metered():
    ai, t, g, meter = make('{"intent": "price"}', {"intent": "unknown"})
    res = ai.ask_json("seller", "farmer_ask_intent", "q", INTENT)
    assert res.live and res.data == {"intent": "price"} and res.model == "lyzr:openai/gpt-4o"
    assert g.calls == 0
    by = meter.summary()["by"]
    assert [(r["provider"], r["mode"]) for r in by] == [("lyzr", "live")]


def test_audio_and_images_never_go_to_lyzr():
    ai, t, g, _ = make('{"intent": "price"}', {"intent": "unknown"})
    assert ai.ask_json("seller", "farmer_ask_intent", "q", INTENT, audio=(b"x", "audio/wav")).data == {"intent": "unknown"}
    assert ai.ask_json("seller", "farmer_ask_intent", "q", INTENT, images=[(b"x", "image/jpeg")]).data == {"intent": "unknown"}
    assert not [c for c in t.calls if c[0] == "POST"]


def test_unrouted_purpose_and_unknown_level_stay_on_gemini():
    ai, t, g, _ = make('{"intent": "price"}', {"intent": "unknown"})
    assert ai.ask_json("seller", "outreach_message", "q", INTENT).data == {"intent": "unknown"}
    assert ai.ask_json("quality", "farmer_ask_intent", "q", INTENT).data == {"intent": "unknown"}
    assert not [c for c in t.calls if c[0] == "POST"]


def test_schema_mismatch_or_error_goes_to_gemini_not_to_the_farmer():
    for bad in ('{"intent": "sell now"}', "not json", '["price"]', RuntimeError("down")):
        ai, t, g, meter = make(bad, {"intent": "unknown"})
        res = ai.ask_json("seller", "farmer_ask_intent", "q", INTENT)
        assert res.data == {"intent": "unknown"} and g.calls == 1, bad
        modes = {(r["provider"], r["mode"]) for r in meter.summary()["by"]}
        assert modes == {("lyzr", "fallback"), ("gemini", "live")}


def test_lyzr_failure_with_no_gemini_is_the_labelled_fallback():
    ai, *_ = make(RuntimeError("down"))
    res = ai.ask_json("seller", "farmer_ask_intent", "q", INTENT)
    assert res.mode == "fallback" and res.data is None


def test_code_fence_is_tolerated():
    ai, *_ = make('```json\n{"intent": "price"}\n```')
    assert ai.ask_json("seller", "farmer_ask_intent", "q", INTENT).data == {"intent": "price"}


def test_off_by_default(monkeypatch):
    monkeypatch.setenv("LYZR_API_KEY", "k")
    monkeypatch.delenv("BELE_LYZR", raising=False)
    assert Lyzr.from_env() is None
    monkeypatch.setenv("BELE_LYZR", "1")
    monkeypatch.setenv("BELE_LYZR_PURPOSES", "farmer_ask_intent, read_meter")
    assert Lyzr.from_env().purposes == frozenset({"farmer_ask_intent"})


def test_conforms():
    s = {"type": "OBJECT", "properties": {"n": {"type": "NUMBER", "nullable": True}, "k": {"type": "STRING",
         "enum": ["a"]}, "xs": {"type": "ARRAY", "items": {"type": "INTEGER"}}}, "required": ["k"]}
    assert conforms({"k": "a", "n": None, "xs": [1, 2]}, s)
    assert not conforms({"k": "b"}, s)
    assert not conforms({"n": 1}, s)
    assert not conforms({"k": "a", "n": "1"}, s)
    assert not conforms({"k": "a", "xs": [True]}, s)


def test_faq_intents_answer_with_the_reviewed_template_in_every_language_and_no_lot():
    from bele.lang import LANGUAGES, en_messages
    from bele.levels.seller import ask

    for intent in ask.FAQ:
        key, fill, data = ask.answer(None, None, intent, "kn")
        assert key == "seller_" + intent and fill == {} and data == {"explains": intent[4:]}
        for table in [L.messages for L in LANGUAGES.values()] + [en_messages()]:
            text = table[key]
            assert text and not any(ch.isdigit() for ch in text)  # no figure in a FAQ answer, ever
    # the model picking a FAQ intent is accepted; a made-up one is refused by the schema check
    ai, *_ = make('{"intent": "faq_deposit"}')
    ai.lyzr.purposes = frozenset({"farmer_ask_intent"})
    schema_ok = ask.pick_intent(ai, "what is this deposit?", None, "en", None)[0]
    assert schema_ok == "faq_deposit"
    ai, *_ = make('{"intent": "faq_loans"}')
    got, label = ask.pick_intent(ai, "loan?", None, "en", None)
    assert got != "faq_loans" and label["mode"] == "fallback"  # off-list answer fails the schema: keywords take over


def test_keyword_fallback_never_picks_a_faq_intent():
    from bele.levels.seller import ask

    assert set(ask.KW) == set(ask.OWN)


def test_lyzr_session_never_carries_the_case_id_and_is_long_enough():
    from bele.levels._ai import session_id

    ai, t, _, _ = make('{"intent": "price"}')
    ai.ask_json("seller", "farmer_ask_intent", "q", INTENT, case_id="L37AAF402")
    sess = t.calls[-1][2]["session_id"]
    assert "L37AAF402" not in sess and len(sess) >= 20 and sess == session_id("seller", "farmer_ask_intent", "L37AAF402")
    assert session_id("seller", "x", "A") != session_id("seller", "x", "B")
