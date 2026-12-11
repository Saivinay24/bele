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
