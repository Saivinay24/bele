"""Speech out through Azure Speech neural voices, in the farmer's language: the locale and the voice come from the
language table (kn-IN-GaganNeural, te-IN-MohanNeural, hi-IN-MadhurNeural by default).

Added 12 Dec 2026 after both Gemini speaking models ran out of their free daily quota on the live demo: every reply
was text only. Azure answers in about 1.3 s for a 12 s reply (Gemini took about 10 s) and its free tier is counted
per month. Hearing (voice notes) stays with Gemini; this module only speaks.

Only what Bele's own templates say is sent here, never the farmer's audio.
"""
from __future__ import annotations

import hashlib
from pathlib import Path
from xml.sax.saxutils import escape

import httpx

from bele.lang import get

URL = "https://{region}.tts.speech.microsoft.com/cognitiveservices/v1"


class AzureSpeech:
    def __init__(self, key: str, region: str, voice: str | None = None, cache_dir: Path | None = None,
                 timeout: float = 20.0, voices: dict[str, str] | None = None) -> None:
        """`voice` overrides the Kannada voice (AZURE_SPEECH_VOICE, as before the language layer); `voices` overrides
        others by language code. Anything not overridden uses the language table's default voice."""
        self.key, self.region, self.cache = key, region, cache_dir
        self.voices = {**(voices or {}), **({"kn": voice} if voice else {})}
        self.http = httpx.Client(timeout=timeout)
        # set by levels/_ai.py: called once per synthesised (not cached) reply with (provider, voice, usage, seconds)
        self.on_usage = None

    @property
    def voice(self) -> str:  # the Kannada voice, the name this attribute had before the language layer
        return self.voice_for("kn")

    def voice_for(self, lang: str) -> str:
        return self.voices.get(lang) or get(lang).voice

    def ssml(self, text: str, lang: str = "kn") -> str:
        # a little slower than the voice's default: he is listening to money figures
        return (f"<speak version='1.0' xml:lang='{get(lang).speech_locale}'><voice name='{self.voice_for(lang)}'>"
                f"<prosody rate='-6%'>{escape(text)}</prosody></voice></speak>")

    def speak(self, text: str, lang: str = "kn") -> bytes:
        """WAV bytes (24 kHz mono) for text in the farmer's language, cached by voice and text. Raises RuntimeError if
        the service refuses."""
        voice = self.voice_for(lang)
        h = hashlib.sha256(f"azure|{voice}|{text}".encode()).hexdigest()[:24]
        if self.cache:
            f = self.cache / f"{h}.wav"
            if f.exists():
                return f.read_bytes()
        try:
            r = self.http.post(URL.format(region=self.region), content=self.ssml(text, lang).encode("utf-8"), headers={
                "Ocp-Apim-Subscription-Key": self.key, "Content-Type": "application/ssml+xml",
                "X-Microsoft-OutputFormat": "riff-24khz-16bit-mono-pcm", "User-Agent": "bele"})
        except httpx.HTTPError as e:
            raise RuntimeError(f"azure speech: {e}") from e
        if r.status_code != 200 or r.content[:4] != b"RIFF":
            raise RuntimeError(f"azure speech {r.status_code}: {r.text[:120]}")
        if self.cache:
            self.cache.mkdir(parents=True, exist_ok=True)
            (self.cache / f"{h}.wav").write_bytes(r.content)
        if self.on_usage:
            try:  # 24 kHz, 16 bit, mono: 48,000 bytes a second after the 44 byte header
                self.on_usage("azure_speech", voice, {"characters": len(text),
                                                      "audio_seconds": round(max(0, len(r.content) - 44) / 48000, 2)},
                              r.elapsed.total_seconds())
            except Exception:  # noqa: BLE001  counting must never break a reply
                pass
        return r.content
