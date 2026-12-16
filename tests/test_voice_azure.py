"""Bele's second speaking service (12 Dec: both Gemini speaking models were over their free daily quota)."""
import httpx
import pytest

from bele.voice.azure import AzureSpeech

WAV = b"RIFF" + b"\x00" * 60


class Fake:
    def __init__(self, status=200, content=WAV):
        self.status, self.content, self.calls = status, content, []

    def post(self, url, content=None, headers=None, **kw):
        self.calls.append((url, content.decode("utf-8"), headers))
        return httpx.Response(self.status, content=self.content, request=httpx.Request("POST", url))


def test_it_sends_his_text_as_kannada_ssml_to_the_region_and_returns_the_wav():
    a = AzureSpeech("k", "centralindia")
    a.http = Fake()
    assert a.speak("ನಮಸ್ಕಾರ") == WAV
    url, body, headers = a.http.calls[0]
    assert url == "https://centralindia.tts.speech.microsoft.com/cognitiveservices/v1"
    assert "kn-IN-GaganNeural" in body and "ನಮಸ್ಕಾರ" in body and "xml:lang='kn-IN'" in body
    assert headers["X-Microsoft-OutputFormat"] == "riff-24khz-16bit-mono-pcm"


def test_text_cannot_break_out_of_the_ssml():
    a = AzureSpeech("k", "centralindia")
    a.http = Fake()
    a.speak("A & B <voice name='x'>")
    assert "A &amp; B &lt;voice name='x'&gt;" in a.http.calls[0][1]


def test_a_reply_is_fetched_once_then_served_from_the_cache(tmp_path):
    a = AzureSpeech("k", "centralindia", cache_dir=tmp_path)
    a.http = Fake()
    assert a.speak("ಧನ್ಯವಾದ") == a.speak("ಧನ್ಯವಾದ")
    assert len(a.http.calls) == 1


@pytest.mark.parametrize("status,content", [(429, b"quota"), (401, b"bad key"), (200, b"<html>not audio</html>")])
def test_a_refusal_or_a_non_audio_answer_raises_and_is_not_cached(tmp_path, status, content):
    a = AzureSpeech("k", "centralindia", cache_dir=tmp_path)
    a.http = Fake(status, content)
    with pytest.raises(RuntimeError):
        a.speak("ನಮಸ್ಕಾರ")
    assert list(tmp_path.iterdir()) == []


# ------------------------------------------------------------------ the language layer (16 Dec 2026)

@pytest.mark.parametrize("lang,locale,voice,text", [
    ("kn", "kn-IN", "kn-IN-GaganNeural", "ನಮಸ್ಕಾರ"),
    ("te", "te-IN", "te-IN-MohanNeural", "నమస్కారం"),
    ("hi", "hi-IN", "hi-IN-MadhurNeural", "नमस्ते"),
])
def test_each_language_is_spoken_with_its_own_locale_and_voice(lang, locale, voice, text):
    a = AzureSpeech("k", "centralindia")
    a.http = Fake()
    assert a.speak(text, lang) == WAV
    body = a.http.calls[0][1]
    assert f"xml:lang='{locale}'" in body and f"<voice name='{voice}'>" in body and text in body
    assert body.count("<voice ") == 1


def test_an_unknown_language_is_refused_before_anything_is_sent():
    a = AzureSpeech("k", "centralindia")
    a.http = Fake()
    with pytest.raises(ValueError):
        a.speak("hello", "ta")
    assert a.http.calls == []


def test_the_voice_overrides_come_from_the_environment_per_language(monkeypatch):
    from bele.lang import LANGUAGES

    monkeypatch.setenv("AZURE_SPEECH_VOICE", "kn-IN-SapnaNeural")
    monkeypatch.setenv("AZURE_SPEECH_VOICE_TE", "te-IN-ShrutiNeural")
    monkeypatch.delenv("AZURE_SPEECH_VOICE_HI", raising=False)
    # built the way the app builds it
    a = AzureSpeech("k", "centralindia", voice=None, voices={c: L.voice_for() for c, L in LANGUAGES.items()})
    assert (a.voice, a.voice_for("te"), a.voice_for("hi")) == ("kn-IN-SapnaNeural", "te-IN-ShrutiNeural",
                                                              "hi-IN-MadhurNeural")
    assert AzureSpeech("k", "r", voice="kn-IN-SapnaNeural").voice == "kn-IN-SapnaNeural"  # the old argument still works


def test_the_cache_keeps_one_file_per_voice(tmp_path):
    """The same words in two voices are two recordings: changing a language's voice must not replay the old one."""
    one = AzureSpeech("k", "centralindia", cache_dir=tmp_path)
    one.http = Fake()
    two = AzureSpeech("k", "centralindia", cache_dir=tmp_path, voices={"te": "te-IN-ShrutiNeural"})
    two.http = Fake()
    one.speak("1", "te")
    two.speak("1", "te")
    one.speak("1", "te")
    assert len(one.http.calls) == 1 and len(two.http.calls) == 1 and len(list(tmp_path.iterdir())) == 2
