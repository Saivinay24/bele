"""Call Bele from the app (levels/voicecall): only a signed-in farmer starts a call, the voice service never learns
who he is, he can end only his own call, calls are capped, and filling a sale from the call checks every field against
HIS lines as the server received them (a figure the model adds is not taken). Nothing is listed by the call."""

from __future__ import annotations

import json

from bele.levels._ai import AIResult
from bele.levels.voicecall import LyzrVoice
from bele.levels.voicecall import params as P
from test_api import CANARY_NAME, CANARY_PHONE, b  # noqa: F401


class FakeVoice:
    def __init__(self):
        self.calls, self.n = [], 0

    def __call__(self, path, body):
        self.calls.append((path, body))
        if path.endswith("/start"):
            self.n += 1
            return {"userToken": "tok-" + str(self.n), "roomName": f"room-{self.n}", "sessionId": "s",
                    "livekitUrl": "wss://example.livekit.cloud", "agentDispatched": True,
                    "agentConfig": {"engine": {"kind": "realtime"}, "tools": []}}
        return {}


def wire(b):
    fake = FakeVoice()
    b.c.app.state.lyzr_voice = LyzrVoice("k", "agent-1", transport=fake)
    return fake


def test_only_a_signed_in_farmer_starts_a_call_and_the_service_never_learns_who(b):
    fake = wire(b)
    assert b.c.post("/api/voicecall/session").status_code == 401
    assert b.c.post("/api/voicecall/session", headers=b.buyer).status_code == 401
    me = b.person()
    r = b.c.post("/api/voicecall/session", headers=me)
    assert r.status_code == 200, r.text
    out = r.json()
    assert set(out) == {"room", "url", "token", "lang", "minutes"}  # never the agent config or a key
    sent = json.dumps(fake.calls)
    for secret in (CANARY_PHONE, CANARY_NAME, CANARY_PHONE[-4:]):
        assert secret not in sent, secret
    identity = fake.calls[0][1]["userIdentity"]
    assert identity.startswith("bele-") and identity == fake.calls[0][1]["userIdentity"]


def test_he_ends_only_his_own_call_and_a_new_call_closes_his_old_one(b):
    fake = wire(b)
    me, other = b.person(), b.person(phone="9811177788", name="Other")
    room = b.c.post("/api/voicecall/session", headers=me).json()["room"]
    assert b.c.post("/api/voicecall/end", json={"room": room}, headers=other).status_code == 404
    room2 = b.c.post("/api/voicecall/session", headers=me).json()["room"]
    assert ("/v1/sessions/end", {"roomName": room}) in fake.calls  # the old one was closed first
    assert b.c.post("/api/voicecall/end", json={"room": room2}, headers=me).json() == {"ended": True}
    assert b.c.post("/api/voicecall/end", json={"room": room2}, headers=me).status_code == 404


def test_calls_are_capped_per_hour(b):
    wire(b)
    me = b.person()
    for _ in range(P.SESSIONS_PER_HOUR):
        assert b.c.post("/api/voicecall/session", headers=me).status_code == 200
    assert b.c.post("/api/voicecall/session", headers=me).status_code == 429


def test_no_voice_agent_configured_says_so(b):
    b.c.app.state.lyzr_voice = None
    import os
    old = os.environ.pop("BELE_VOICE_AGENT_ID", None)
    try:
        r = b.c.post("/api/voicecall/session", headers=b.person())
        assert r.status_code == 503 and r.json()["error"]["code"] == "VOICE_AGENT_OFF"
    finally:
        if old is not None:
            os.environ["BELE_VOICE_AGENT_ID"] = old


SAID = "ನನ್ನ ಹತ್ತಿರ 20 ಕ್ವಿಂಟಾಲ್ ಮೆಕ್ಕೆಜೋಳ ಇದೆ"


def answer(**over):
    base = {"transcript": SAID, "english": "I have 20 quintal maize", "crop": "maize", "crop_span": "ಮೆಕ್ಕೆಜೋಳ",
            "quantity": 20, "quantity_unit": "quintal", "quantity_span": "20 ಕ್ವಿಂಟಾಲ್", "has_dues": False}
    return {**base, **over}


def fake_ai(b, data):
    seen = []

    def ask_json(level, purpose, prompt, schema, **kw):
        seen.append((level, purpose, prompt))
        if data is None:
            return AIResult(None, "fallback", None, 0, 0, 0.0, "no key")
        return AIResult(data, "live", "lyzr:openai/gpt-4o", 1, 1, 0.1)
    b.c.app.state.ai.ask_json = ask_json
    return seen


def test_a_sale_from_the_call_is_checked_against_his_own_lines(b):
    seen = fake_ai(b, answer())
    me = b.person()
    r = b.c.post("/api/voicecall/listing", json={"said": SAID, "lang": "kn"}, headers=me)
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["draft_lot"]["crop"] == "maize" and out["draft_lot"]["quantity_qtl"] == 20
    assert out["unconfirmed"] == [] and out["draft_dues"] is None
    assert seen[0][:2] == ("seller", "listing_from_call") and SAID in seen[0][2]
    assert CANARY_PHONE not in seen[0][2] and CANARY_NAME not in seen[0][2]
    assert b.c.post("/api/voicecall/listing", json={"said": SAID}).status_code == 401
    # nothing was listed by the call: no case exists until he says yes on the read-back
    assert b.c.app.state.agent.all_views() == []


def test_a_figure_the_model_adds_is_not_taken_even_if_its_own_transcript_has_it(b):
    # the model rewrites the transcript with 30 and points its span there; the server checks HIS lines, which say 20
    fake_ai(b, answer(transcript=SAID.replace("20", "30"), quantity=30, quantity_span="30 ಕ್ವಿಂಟಾಲ್"))
    out = b.c.post("/api/voicecall/listing", json={"said": SAID, "lang": "kn"}, headers=b.person()).json()
    assert "quantity" in out["unconfirmed"]  # goes to the form, highlighted, not to a one-tap read-back
    assert out["transcript"] == SAID


def test_no_model_falls_back_and_says_so(b):
    fake_ai(b, None)
    out = b.c.post("/api/voicecall/listing", json={"said": SAID}, headers=b.person()).json()
    assert out["draft_lot"] is None and out["fell_back"] == "no key"


def test_the_call_hears_him_in_the_language_on_his_screen(b):
    """Measured on a phone: with the Studio language (kn) fixed, his Telugu came back in Kannada letters and the
    sale was filled from that. The call now starts in the language he picked."""
    fake = wire(b)
    me = b.person()
    out = b.c.post("/api/voicecall/session", json={"lang": "te"}, headers=me).json()
    assert out["lang"] == "te"
    body = fake.calls[-1][1]
    assert body["agentConfig"]["engine"] == {**P.VOICE_ENGINE, "language": "te"} and body["agentId"] == "agent-1"
    assert b.c.post("/api/voicecall/session", json={"lang": "fr"}, headers=me).status_code == 422


def test_one_hundred_is_100_not_1():
    """From the phone call: "ఒక వంద క్వింటాళ్లు" (one hundred quintal) let 1 pass the check and the form said 1."""
    from bele.voice.gemini import numbers_in
    assert numbers_in("ఒక వంద క్వింటాళ్లు", "te") == {100.0}
    assert numbers_in("ಒಂದು ನೂರು ಕ್ವಿಂಟಾಲ್", "kn") == {100.0}
    assert 20.0 in numbers_in("ఇరవై క్వింటాళ్లు", "te")
