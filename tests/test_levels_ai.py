"""The shared AI door (levels/_ai.py): fallback without a key, metering with one, and who may read the meter."""
from __future__ import annotations

import json

from fastapi.testclient import TestClient
from test_api import FLAT

from bele.adapters.simulated import PriceBook
from bele.api.app import create_app
from bele.levels._ai import AI, FALLBACK_NOTE, Meter
from bele.wiring import DEMO_PRICES


def make(tmp_path):
    return create_app(f"sqlite:///{tmp_path / 'ai.db'}", price_book=PriceBook(DEMO_PRICES, {"maize": "test"}),
                      ranges=FLAT, voice_enabled=False, demo=True)


class FakeGemini:
    models = ("fake-model",)
    last_model = None
    on_usage = None

    def __init__(self, reply=None, fail=False):
        self.reply, self.fail, self.bodies = reply, fail, []

    def _call(self, models, body, try_timeout=None):
        self.bodies.append(body)
        if self.fail:
            raise RuntimeError("all models failed: fake 503")
        self.last_model = models[0]
        return {"candidates": [{"content": {"parts": [{"text": json.dumps(self.reply)}]}}],
                "usageMetadata": {"promptTokenCount": 120, "candidatesTokenCount": 30}}


def test_without_a_key_every_call_is_a_labelled_fallback_and_is_counted(tmp_path):
    app = make(tmp_path)
    with TestClient(app) as c:
        ai = app.state.ai
        assert c.get("/api/ai/status").json() == {"mode": "fallback", "provider": None, "note": FALLBACK_NOTE}
        res = ai.ask_json("quality", "read_meter", "read it", {"type": "OBJECT"}, case_id="L1")
        assert (res.data, res.mode, res.reason, res.live) == (None, "fallback", "no key", False)
        assert res.label() == {"ai": True, "mode": "fallback", "model": None, "note": FALLBACK_NOTE}
        s = ai.meter.summary()
        assert (s["calls"], s["live_calls"], s["fallback_calls"], s["tokens_in"]) == (1, 0, 1, 0)
        assert ai.meter.summary("L1")["calls"] == 1 and ai.meter.summary("other")["calls"] == 0


def test_a_live_call_returns_data_and_its_tokens_are_metered(tmp_path):
    app = make(tmp_path)
    fake = FakeGemini({"moisture_pct": 13.5})
    ai = AI(Meter(app.state.agent.store.engine), fake)
    res = ai.ask_json("quality", "read_meter", "read it", {"type": "OBJECT"}, images=[(b"jpegbytes", "image/jpeg")])
    assert res.live and res.data == {"moisture_pct": 13.5} and (res.tokens_in, res.tokens_out) == (120, 30)
    assert res.label() == {"ai": True, "mode": "live", "model": "fake-model"}
    parts = fake.bodies[0]["contents"][0]["parts"]
    assert parts[0]["inline_data"]["mime_type"] == "image/jpeg" and parts[-1] == {"text": "read it"}
    by = ai.meter.summary()["by"]
    assert by == [{"level": "quality", "purpose": "read_meter", "provider": "gemini", "model": "fake-model",
                   "mode": "live", "calls": 1, "tokens_in": 120, "tokens_out": 30, "characters": 0,
                   "audio_seconds": 0.0, "seconds": by[0]["seconds"]}]


def test_a_failing_model_falls_back_and_never_raises(tmp_path):
    app = make(tmp_path)
    ai = AI(Meter(app.state.agent.store.engine), FakeGemini(fail=True))
    res = ai.ask_json("seller", "word_message", "write it", {"type": "OBJECT"})
    assert res.data is None and res.mode == "fallback" and "fake 503" in res.reason
    assert ai.meter.summary()["fallback_calls"] == 1


def test_the_voice_hooks_feed_the_same_meter(tmp_path):
    app = make(tmp_path)
    m = app.state.ai.meter
    m.on_usage("gemini", "gemini-x", {"promptTokenCount": 900, "candidatesTokenCount": 60}, 1.2)
    m.on_usage("azure_speech", "kn-IN-GaganNeural", {"characters": 210, "audio_seconds": 14.5}, 0.9)
    s = m.summary()
    assert (s["tokens_in"], s["tokens_out"], s["characters"], s["audio_seconds"]) == (900, 60, 210, 14.5)


def test_only_the_cafe_reads_the_usage(tmp_path):
    app = make(tmp_path)
    with TestClient(app) as c:
        s = c.post("/api/demo/session").json()
        assert c.get("/api/ai/usage").status_code == 401
        for k in ("buyer_key", "transporter_key", "demo_key"):
            assert c.get("/api/ai/usage", headers={"authorization": f"Bearer {s[k]}"}).status_code == 403, k
        ok = c.get("/api/ai/usage", headers={"authorization": f"Bearer {s['operator_key']}"})
        assert ok.status_code == 200 and ok.json()["calls"] == 0
        # every level found is mounted (was `== []` while no level was built; changed when L2 seller landed)
        from bele.levels import level_names

        assert app.state.levels == level_names()
