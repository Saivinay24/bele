"""Kannada speech out through Azure Speech (neural voices kn-IN-GaganNeural, kn-IN-SapnaNeural).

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

URL = "https://{region}.tts.speech.microsoft.com/cognitiveservices/v1"


class AzureSpeech:
    def __init__(self, key: str, region: str, voice: str = "kn-IN-GaganNeural", cache_dir: Path | None = None,
                 timeout: float = 20.0) -> None:
        self.key, self.region, self.voice, self.cache = key, region, voice, cache_dir
        self.http = httpx.Client(timeout=timeout)

    def ssml(self, text_kn: str) -> str:
        # a little slower than the voice's default: he is listening to money figures
        return (f"<speak version='1.0' xml:lang='kn-IN'><voice name='{self.voice}'>"
                f"<prosody rate='-6%'>{escape(text_kn)}</prosody></voice></speak>")

    def speak(self, text_kn: str) -> bytes:
        """WAV bytes (24 kHz mono) for Kannada text, cached by hash. Raises RuntimeError if the service refuses."""
        h = hashlib.sha256(f"azure|{self.voice}|{text_kn}".encode()).hexdigest()[:24]
        if self.cache:
            f = self.cache / f"{h}.wav"
            if f.exists():
                return f.read_bytes()
        try:
            r = self.http.post(URL.format(region=self.region), content=self.ssml(text_kn).encode("utf-8"), headers={
                "Ocp-Apim-Subscription-Key": self.key, "Content-Type": "application/ssml+xml",
                "X-Microsoft-OutputFormat": "riff-24khz-16bit-mono-pcm", "User-Agent": "bele"})
        except httpx.HTTPError as e:
            raise RuntimeError(f"azure speech: {e}") from e
        if r.status_code != 200 or r.content[:4] != b"RIFF":
            raise RuntimeError(f"azure speech {r.status_code}: {r.text[:120]}")
        if self.cache:
            self.cache.mkdir(parents=True, exist_ok=True)
            (self.cache / f"{h}.wav").write_bytes(r.content)
        return r.content
