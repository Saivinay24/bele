"""A person waiting on a phone is not kept waiting on a speech model that is not answering (11 Dec, live demo:
the first model timed out three times at 90 s each before the second answered in 7 s)."""
import httpx

from bele.voice.gemini import Gemini


class FakeHttp:
    def __init__(self, behaviour):
        self.behaviour, self.calls = behaviour, []

    def post(self, url, params=None, json=None, **kw):
        model = url.split("/models/")[1].split(":")[0]
        self.calls.append((model, kw.get("timeout")))
        out = self.behaviour[model]
        if out == "timeout":
            raise httpx.ReadTimeout("The read operation timed out")
        return httpx.Response(out, json={"ok": model}, request=httpx.Request("POST", url))


def quick(behaviour):
    g = Gemini("k", models=("first", "second"), try_timeout=20.0, cooldown=300.0)
    g.http = FakeHttp(behaviour)
    return g


def test_timeout_moves_straight_to_the_next_model():
    g = quick({"first": "timeout", "second": 200})
    assert g._call(g.models, {}) == {"ok": "second"}
    assert g.http.calls == [("first", 20.0), ("second", 20.0)]


def test_a_model_that_failed_is_left_alone_for_the_cooldown():
    g = quick({"first": "timeout", "second": 200})
    g._call(g.models, {})
    g.http.calls.clear()
    assert g._call(g.models, {}) == {"ok": "second"}
    assert g.http.calls == [("second", 20.0)]


def test_if_every_model_is_resting_all_are_tried_again():
    g = quick({"first": "timeout", "second": "timeout"})
    try:
        g._call(g.models, {})
    except RuntimeError:
        pass
    g.http.behaviour = {"first": 200, "second": 200}
    assert g._call(g.models, {}) == {"ok": "first"}


def test_the_evaluation_keeps_its_patient_behaviour(monkeypatch):
    import time
    monkeypatch.setattr(time, "sleep", lambda s: None)
    g = Gemini("k", models=("first", "second"))
    g.http = FakeHttp({"first": "timeout", "second": 200})
    assert g._call(g.models, {}) == {"ok": "second"}
    assert [m for m, _ in g.http.calls] == ["first", "first", "first", "second"]
    assert all(t is None for _, t in g.http.calls)


def test_a_speech_model_over_its_quota_does_not_stop_the_other_from_speaking():
    """12 Dec, live demo: the first speaking model was over its daily quota (429) and the second, which answered in
    3 s, was never tried because the first failure ended the attempt loop."""
    import base64

    class Tts(FakeHttp):
        def post(self, url, params=None, json=None, **kw):
            model = url.split("/models/")[1].split(":")[0]
            self.calls.append((model, kw.get("timeout")))
            self.said = json["contents"][0]["parts"][0]["text"]
            if model == "tts-a":
                return httpx.Response(429, json={"error": "quota"}, request=httpx.Request("POST", url))
            pcm = base64.b64encode(b"\x00\x00" * 100).decode()
            return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"inlineData": {"data": pcm}}]}}]},
                                  request=httpx.Request("POST", url))

    g = Gemini("k", tts_models=("tts-a", "tts-b"), try_timeout=12.0, cooldown=900.0)
    g.http = Tts({})
    import time
    real = time.sleep
    time.sleep = lambda s: None
    try:
        wav = g.speak("ನಮಸ್ಕಾರ")
        assert wav[:4] == b"RIFF"
        assert g.http.calls[-1] == ("tts-b", 40.0)
        assert g.http.said == "ನಮಸ್ಕಾರ"   # a model the style line was not tested on gets his words only
        g.http.calls.clear()
        g.speak("ಧನ್ಯವಾದ")          # the model over quota is resting: the working one is asked first
        assert g.http.calls == [("tts-b", 40.0)]
    finally:
        time.sleep = real
