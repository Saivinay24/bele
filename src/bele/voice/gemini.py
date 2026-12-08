"""Voice in and out, through the Gemini API (REST, no SDK).

Listening: one call turns a Kannada or mixed-language voice note into a transcript, an English gloss, and a
draft lot. Every extracted field must come with the exact transcript span it was read from; code then
checks the span really is in the transcript and that its number agrees with the field. Fields that fail
the check are not trusted: the agent asks the farmer to confirm them (generator + checker).

Speaking: Kannada text (from templates, see agent/messages.py) to speech, cached on disk by text hash.
"""

from __future__ import annotations

import base64
import hashlib
import io
import json
import re
import wave
from dataclasses import dataclass, field
from pathlib import Path

import httpx

API = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"

KN_DIGITS = str.maketrans("೦೧೨೩೪೫೬೭೮೯", "0123456789")

# Kannada number words a farmer is likely to say for quantities and money, for grounding checks.
KN_NUMBER_WORDS = {
    "ಒಂದು": 1, "ಎರಡು": 2, "ಮೂರು": 3, "ನಾಲ್ಕು": 4, "ಐದು": 5, "ಆರು": 6, "ಏಳು": 7, "ಎಂಟು": 8, "ಒಂಬತ್ತು": 9,
    "ಹತ್ತು": 10, "ಹನ್ನೆರಡು": 12, "ಹದಿನೈದು": 15, "ಇಪ್ಪತ್ತು": 20, "ಇಪ್ಪತ್ತೈದು": 25, "ಮೂವತ್ತು": 30,
    "ಮೂವತ್ತೈದು": 35, "ನಲವತ್ತು": 40, "ಐವತ್ತು": 50, "ಅರವತ್ತು": 60, "ಎಪ್ಪತ್ತು": 70, "ಎಂಬತ್ತು": 80,
    "ತೊಂಬತ್ತು": 90, "ನೂರು": 100, "ಸಾವಿರ": 1000, "ಲಕ್ಷ": 100000,
}

LISTING_SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "transcript": {"type": "STRING", "description": "verbatim, in the script spoken (Kannada script for Kannada)"},
        "english": {"type": "STRING"},
        "crop": {"type": "STRING", "enum": ["maize", "onion", "tomato", "potato", "ragi", "tur", "other", "unknown"]},
        "crop_span": {"type": "STRING"},
        "quantity": {"type": "NUMBER", "nullable": True},
        "quantity_unit": {"type": "STRING", "enum": ["quintal", "tonne", "kg", "bag", "unknown"]},
        "quantity_span": {"type": "STRING"},
        "bag_kg": {"type": "NUMBER", "nullable": True, "description": "kg per bag if bags were mentioned with a size"},
        "ready_when": {"type": "STRING", "nullable": True, "description": "as said, e.g. Thursday, next week"},
        "ready_span": {"type": "STRING"},
        "has_dues": {"type": "BOOLEAN"},
        "trader_name": {"type": "STRING", "nullable": True},
        "trader_span": {"type": "STRING"},
        "dues_rupees": {"type": "NUMBER", "nullable": True},
        "dues_span": {"type": "STRING"},
        "dues_months": {"type": "NUMBER", "nullable": True},
        "interest_rate_pct_per_year": {"type": "NUMBER", "nullable": True},
        "interest_span": {"type": "STRING"},
        "reserve_price_per_qtl": {"type": "NUMBER", "nullable": True},
        "reserve_span": {"type": "STRING"},
    },
    "required": ["transcript", "english", "crop", "crop_span", "quantity", "quantity_unit", "quantity_span",
                 "has_dues"],
}

LISTING_PROMPT = """You are listening to a small farmer in Karnataka who wants to sell a harvest. He may speak
Kannada, a Kannada dialect, or mix Kannada with English or Hindi words. Transcribe exactly what he said, then
fill the fields. For every field you fill, copy into its *_span field the exact words from your transcript that
it came from (character for character). If he did not say something, leave the field null and the span empty.
Never guess a number he did not say. Interest: 'ಎರಡು ರೂಪಾಯಿ ಬಡ್ಡಿ' style rates mean rupees per 100 per month
(2 per month = 24 per year). Units: quintal = 100 kg; a tonne = 10 quintal."""

INTENT_SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "transcript": {"type": "STRING"},
        "intent": {"type": "STRING", "enum": ["yes", "no", "choose_option", "store", "question", "unclear"]},
        "option_number": {"type": "INTEGER", "nullable": True},
        "span": {"type": "STRING"},
    },
    "required": ["transcript", "intent", "span"],
}

INTENT_PROMPT = """A farmer is answering a question from his selling assistant: "{question}". He may speak Kannada
or mixed Kannada/English. Transcribe him and classify: yes (ಹೌದು, ಸರಿ, ಆಯ್ತು, ok, haan), no (ಬೇಡ, ಇಲ್ಲ),
choose_option (he names option 1/2/3, ಒಂದನೇದು etc.), store (he wants to store / wait), question, or unclear.
Copy the exact words that decided it into span. If in any doubt, answer unclear: a wrong yes moves his money."""


def qty_quintal(raw: dict) -> float | None:
    """Quantity in quintal from what was said: tonne = 10 q, kg / 100, bags x bag size (default 100 kg)."""
    q, u = raw.get("quantity"), raw.get("quantity_unit")
    if q is None:
        return None
    if u == "tonne":
        return q * 10
    if u == "kg":
        return q / 100
    if u == "bag":
        return q * (raw.get("bag_kg") or 100) / 100
    return q


def plausibility(raw: dict) -> list["FieldCheck"]:
    """Checks that do not trust the transcript. Grounding only proves a value is in what the model *heard*; on
    8 kHz audio 'ನೂರು' (100) can be heard as 'ಮೂರು' (3) and the wrong span grounds perfectly. So a lot size outside
    what one farmer brings, or dues with no one to owe them to, is asked back instead of acted on.
    Added 2026-12-08 after voice eval case 7 (see HONEST_LOG)."""
    from bele.constants import LOT_QTL_MAX, LOT_QTL_MIN

    out = []
    q = qty_quintal(raw)
    if q is not None and not (LOT_QTL_MIN <= q <= LOT_QTL_MAX):
        out.append(FieldCheck("quantity", q, raw.get("quantity_span", ""), False,
                              f"{q:g} quintal is outside a usual single-farmer lot ({LOT_QTL_MIN:g} to {LOT_QTL_MAX:g})"))
    if raw.get("has_dues") and not raw.get("trader_name"):
        out.append(FieldCheck("trader_name", None, "", False, "dues mentioned but no name heard"))
    return out


@dataclass
class FieldCheck:
    name: str
    value: object
    span: str
    grounded: bool
    reason: str


@dataclass
class Heard:
    transcript: str
    english: str
    raw: dict
    checks: list[FieldCheck] = field(default_factory=list)

    @property
    def unconfirmed(self) -> list[str]:
        return [c.name for c in self.checks if not c.grounded]


def numbers_in(text: str) -> set[float]:
    """Numbers said in a span: digits (Latin or Kannada) and simple Kannada number words, incl. products like
    'ಇಪ್ಪತ್ತು ಸಾವಿರ' (20 x 1000)."""
    t = text.translate(KN_DIGITS).replace(",", "")
    out = {float(x) for x in re.findall(r"\d+(?:\.\d+)?", t)}
    words = [KN_NUMBER_WORDS[w] for w in re.findall(r"[ಀ-೿]+", t) if w in KN_NUMBER_WORDS]
    acc = 0.0
    cur = 0.0
    for w in words:
        out.add(float(w))
        if w in (100, 1000, 100000):
            cur = (cur or 1) * w
            if w >= 1000:
                acc += cur
                cur = 0
        else:
            cur += w
    if acc or cur:
        out.add(acc + cur)
    # "20 ಸಾವಿರ" style: digit times a multiplier word
    for m in re.finditer(r"(\d+(?:\.\d+)?)\s*(ಸಾವಿರ|ಲಕ್ಷ|thousand|lakh)", t):
        mult = {"ಸಾವಿರ": 1000, "thousand": 1000, "ಲಕ್ಷ": 100000, "lakh": 100000}[m.group(2)]
        out.add(float(m.group(1)) * mult)
    return out


def ground(transcript: str, name: str, value, span: str, numeric: bool) -> FieldCheck:
    if value in (None, "", "unknown"):
        return FieldCheck(name, value, span, True, "not said")
    if not span or span.strip() not in transcript:
        return FieldCheck(name, value, span, False, "span not found in transcript")
    if numeric:
        nums = numbers_in(span)
        if not any(abs(n - float(value)) < 1e-6 for n in nums):
            return FieldCheck(name, value, span, False, f"number {value} not in span {sorted(nums)}")
    return FieldCheck(name, value, span, True, "grounded")


class Gemini:
    def __init__(self, api_key: str, models: tuple[str, ...] = ("gemini-3.8-flash", "gemini-2.5-flash"),
                 tts_models: tuple[str, ...] = ("gemini-2.5-flash-preview-tts", "gemini-3.8-flash-tts"),
                 tts_voice: str = "Charon", cache_dir: Path | None = None, timeout: float = 90.0) -> None:
        self.key, self.models, self.tts_models, self.voice = api_key, models, tts_models, tts_voice
        self.cache = cache_dir
        self.http = httpx.Client(timeout=timeout)
        self.last_model: str | None = None

    def _call(self, models: tuple[str, ...], body: dict) -> dict:
        """Try each model in order, retrying overload (429/500/503) twice with backoff before falling back."""
        import time

        errors = []
        for model in models:
            for attempt in range(3):
                try:
                    r = self.http.post(API.format(model=model), params={"key": self.key}, json=body)
                except httpx.HTTPError as e:
                    errors.append(f"{model}: {e}")
                    time.sleep(1.5 * (attempt + 1))
                    continue
                if r.status_code == 200:
                    self.last_model = model
                    return r.json()
                errors.append(f"{model} {r.status_code}: {r.text[:160]}")
                if r.status_code not in (429, 500, 503):
                    break
                time.sleep(1.5 * (attempt + 1))
        raise RuntimeError("all models failed: " + " | ".join(errors))

    def _json(self, audio: bytes, mime: str, prompt: str, schema: dict) -> dict:
        body = {"contents": [{"parts": [{"inline_data": {"mime_type": mime, "data": base64.b64encode(audio).decode()}},
                                        {"text": prompt}]}],
                "generationConfig": {"responseMimeType": "application/json", "responseSchema": schema,
                                     "temperature": 0}}
        d = self._call(self.models, body)
        return json.loads(d["candidates"][0]["content"]["parts"][0]["text"])

    def hear_listing(self, audio: bytes, mime: str = "audio/wav") -> Heard:
        raw = self._json(audio, mime, LISTING_PROMPT, LISTING_SCHEMA)
        tr = raw.get("transcript", "")
        checks = [
            ground(tr, "crop", raw.get("crop"), raw.get("crop_span", ""), False),
            ground(tr, "quantity", raw.get("quantity"), raw.get("quantity_span", ""), True),
            ground(tr, "ready_when", raw.get("ready_when"), raw.get("ready_span", ""), False),
        ]
        if raw.get("has_dues"):
            checks += [ground(tr, "trader_name", raw.get("trader_name"), raw.get("trader_span", ""), False),
                       ground(tr, "dues_rupees", raw.get("dues_rupees"), raw.get("dues_span", ""), True)]
        if raw.get("reserve_price_per_qtl"):
            checks.append(ground(tr, "reserve_price_per_qtl", raw.get("reserve_price_per_qtl"),
                                 raw.get("reserve_span", ""), True))
        checks += plausibility(raw)
        return Heard(tr, raw.get("english", ""), raw, checks)

    def hear_intent(self, audio: bytes, question: str, mime: str = "audio/wav") -> dict:
        raw = self._json(audio, mime, INTENT_PROMPT.format(question=question), INTENT_SCHEMA)
        if raw["intent"] in ("yes", "no", "choose_option") and (not raw.get("span") or raw["span"] not in raw["transcript"]):
            raw["intent"] = "unclear"  # ungrounded yes is not a yes
        return raw

    def speak(self, text_kn: str) -> bytes:
        """WAV bytes for Kannada text. Cached by hash so the demo and repeated prompts cost nothing."""
        h = hashlib.sha256(f"{self.tts_models[0]}|{self.voice}|{text_kn}".encode()).hexdigest()[:24]
        if self.cache:
            f = self.cache / f"{h}.wav"
            if f.exists():
                return f.read_bytes()
        body = {"contents": [{"parts": [{"text": "Read this Kannada text aloud, warmly and clearly, at an "
                                                 "unhurried pace, like a trusted village helper: " + text_kn}]}],
                "generationConfig": {"responseModalities": ["AUDIO"], "speechConfig": {
                    "voiceConfig": {"prebuiltVoiceConfig": {"voiceName": self.voice}}}}}
        part = None
        for attempt in range(4):
            model = self.tts_models[attempt % len(self.tts_models)]
            d = self._call((model,), body)
            try:
                part = d["candidates"][0]["content"]["parts"][0]["inlineData"]
                break
            except (KeyError, IndexError):  # the model returned no audio (finishReason OTHER); try again
                continue
        if part is None:
            raise RuntimeError("TTS returned no audio after 4 attempts")
        data = base64.b64decode(part["data"])
        if data[:4] != b"RIFF":
            buf = io.BytesIO()
            with wave.open(buf, "wb") as w:
                w.setnchannels(1)
                w.setsampwidth(2)
                w.setframerate(24000)
                w.writeframes(data)
            data = buf.getvalue()
        if self.cache:
            self.cache.mkdir(parents=True, exist_ok=True)
            (self.cache / f"{h}.wav").write_bytes(data)
        return data
