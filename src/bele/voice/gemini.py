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

def _kn_number_words() -> dict[str, float]:
    """Kannada number words for grounding checks: every number from 1 to 99, the hundreds, the multipliers, and
    the halves and quarters farmers use for interest and bags ("ಎರಡೂವರೆ" = two and a half).

    11 to 99 are built from the tens stem plus the unit ending, with the common spoken contraction for 3 and 4
    (ಇಪ್ಪತ್ತಮೂರು / ಇಪ್ಪತ್ಮೂರು). Before the review of 9 Dec 2026 the table had only 25 hand-picked words, so
    "eighteen bags" said in words could never be grounded. A native reader should still check the list once."""
    units = {"ಒಂದು": 1, "ಎರಡು": 2, "ಮೂರು": 3, "ನಾಲ್ಕು": 4, "ಐದು": 5, "ಆರು": 6, "ಏಳು": 7, "ಎಂಟು": 8, "ಒಂಬತ್ತು": 9}
    w: dict[str, float] = dict(units)
    w.update({"ಹತ್ತು": 10, "ಹನ್ನೊಂದು": 11, "ಹನ್ನೆರಡು": 12, "ಹದಿಮೂರು": 13, "ಹದಿನಾಲ್ಕು": 14, "ಹದಿನೈದು": 15,
              "ಹದಿನಾರು": 16, "ಹದಿನೇಳು": 17, "ಹದಿನೆಂಟು": 18, "ಹತ್ತೊಂಬತ್ತು": 19})
    stems = {"ಇಪ್ಪತ್ತ": 20, "ಮೂವತ್ತ": 30, "ನಲವತ್ತ": 40, "ಐವತ್ತ": 50, "ಅರವತ್ತ": 60, "ಎಪ್ಪತ್ತ": 70, "ಎಂಬತ್ತ": 80,
             "ತೊಂಬತ್ತ": 90}
    endings = {1: ["ೊಂದು"], 2: ["ೆರಡು"], 3: ["ಮೂರು"], 4: ["ನಾಲ್ಕು"], 5: ["ೈದು"], 6: ["ಾರು"], 7: ["ೇಳು"], 8: ["ೆಂಟು"],
               9: ["ೊಂಬತ್ತು"]}
    for stem, tens in stems.items():
        w[stem + "ು"] = tens
        for u, ends in endings.items():
            for e in ends:
                w[stem + e] = tens + u
                if u in (3, 4):  # spoken contraction drops the stem's last vowel: ಇಪ್ಪತ್ + ಮೂರು
                    w[stem[:-1] + e] = tens + u
    w.update({"ನೂರು": 100, "ನೂರ": 100, "ಇನ್ನೂರು": 200, "ಮುನ್ನೂರು": 300, "ನಾನೂರು": 400, "ಐನೂರು": 500, "ಆರುನೂರು": 600,
              "ಏಳುನೂರು": 700, "ಎಂಟುನೂರು": 800, "ಒಂಬೈನೂರು": 900, "ಸಾವಿರ": 1000, "ಸಾವಿರದ": 1000, "ಲಕ್ಷ": 100000,
              "ಲಕ್ಷದ": 100000, "ಅರ್ಧ": 0.5, "ಕಾಲು": 0.25, "ಮುಕ್ಕಾಲು": 0.75})
    for word, n in list(units.items()) + [("ಹತ್ತು", 10)]:
        # "-ೂವರೆ" = and a half: ಒಂದೂವರೆ 1.5, ಎರಡೂವರೆ 2.5 ... (the final ು of the unit becomes ೂ)
        if word.endswith("ು"):
            w[word[:-1] + "ೂವರೆ"] = n + 0.5
    return w


KN_NUMBER_WORDS = _kn_number_words()
MULTIPLIERS = {"ನೂರು": 100, "ನೂರ": 100, "ಸಾವಿರ": 1000, "ಸಾವಿರದ": 1000, "ಲಕ್ಷ": 100000, "ಲಕ್ಷದ": 100000}
DEBT_WORDS = ("ಬಾಕಿ", "ಸಾಲ", "ಕೊಡಬೇಕು", "ಕೊಡಬೇಕಿದೆ", "ಉದ್ರಿ", "owe", "loan", "udhar", "udhaar")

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
        "trader_quote_per_qtl": {"type": "NUMBER", "nullable": True,
                                 "description": "the price per quintal his own trader offered him, if he said it"},
        "trader_quote_span": {"type": "STRING"},
        "moisture_pct": {"type": "NUMBER", "nullable": True, "description": "moisture reading in percent, if he said one"},
    },
    "required": ["transcript", "english", "crop", "crop_span", "quantity", "quantity_unit", "quantity_span",
                 "has_dues"],
}

LISTING_PROMPT = """You are listening to a small farmer in Karnataka who wants to sell a harvest. He may speak
Kannada, a Kannada dialect, or mix Kannada with English or Hindi words. Transcribe exactly what he said, then
fill the fields. For every field you fill, copy into its *_span field the exact words from your transcript that
it came from (character for character). If he did not say something, leave the field null and the span empty.
Never guess a number he did not say. Interest: 'ಎರಡು ರೂಪಾಯಿ ಬಡ್ಡಿ' style rates mean rupees per 100 per month
(2 per month = 24 per year; 'ಎರಡೂವರೆ' is two and a half = 30 per year). Units: quintal = 100 kg; a tonne = 10
quintal. If he counts in bags (ಚೀಲ) and does not say the weight of a bag, leave bag_kg null: do not assume one.
If he says what his own trader offered per quintal, put it in trader_quote_per_qtl. The minimum he wants is a
different thing and goes in reserve_price_per_qtl."""

INTENT_SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "transcript": {"type": "STRING"},
        "intent": {"type": "STRING", "enum": ["yes", "no", "choose_option", "store", "cancel", "question", "unclear"]},
        "option_number": {"type": "INTEGER", "nullable": True},
        "span": {"type": "STRING"},
    },
    "required": ["transcript", "intent", "span"],
}

INTENT_PROMPT = """A farmer is answering a question from his selling assistant: "{question}". He may speak Kannada
or mixed Kannada/English. Transcribe him and classify: yes (ಹೌದು, ಸರಿ, ಆಯ್ತು, ok, haan), no (ಬೇಡ, ಇಲ್ಲ),
choose_option (he names option 1/2/3, ಒಂದು, ಒಂದನೇದು, ಎರಡು etc.), store (he wants to store / wait), cancel (he wants
to undo a sale already agreed: ರದ್ದು, ಬೇಡ ಅಂತ ಮಾಡಿ), question, or unclear.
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
    if raw.get("quantity") is not None and raw.get("quantity_unit") == "bag" and not raw.get("bag_kg"):
        # a bag is 50 to 100 kg depending on crop and gunny; never assume, ask (review 2.3)
        out.append(FieldCheck("quantity", q, raw.get("quantity_span", ""), False,
                              "counted in bags with no weight per bag said; ask how many kilos a bag holds"))
    tr = (raw.get("transcript") or "").lower()
    if not (raw.get("has_dues") and raw.get("dues_rupees")) and any(w in tr for w in DEBT_WORDS):
        # the checks above only test fields the model filled; a debt it left out is silent (HONEST_LOG 22).
        # If the words speak of a debt and no debt was filled in, ask.
        out.append(FieldCheck("dues", None, "", False, "the words mention a debt but none was filled in; ask about it"))
    return out


def rate_check(raw: dict, transcript: str) -> list["FieldCheck"]:
    """The interest rate said as rupees per hundred per month must be in the words: 'two and a half rupees'
    reported as 24% a year (2 a month) is flagged. Months outstanding are checked the same way."""
    out = []
    pct, span = raw.get("interest_rate_pct_per_year"), raw.get("interest_span") or ""
    if pct:
        if not span or span.strip() not in transcript:
            out.append(FieldCheck("interest_rate", pct, span, False, "span not found in transcript"))
        else:
            nums = numbers_in(span)
            if not any(abs(n - pct / 12) < 1e-6 or abs(n - pct) < 1e-6 for n in nums):
                out.append(FieldCheck("interest_rate", pct, span, False,
                                      f"{pct:g}% a year is {pct / 12:g} a month; the words say {sorted(nums)}"))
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
    found = [w for w in re.findall(r"[ಀ-೿]+", t) if w in KN_NUMBER_WORDS]
    words = [(KN_NUMBER_WORDS[w], w in MULTIPLIERS) for w in found]
    acc = 0.0
    cur = 0.0
    for w, mult in words:
        out.add(float(w))
        if mult:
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


STYLE = "Read this Kannada text aloud, warmly and clearly, at an unhurried pace, like a trusted village helper: "
STYLED = ("gemini-2.5-flash-preview-tts",)


class Gemini:
    def __init__(self, api_key: str, models: tuple[str, ...] = ("gemini-3.8-flash", "gemini-2.5-flash"),
                 tts_models: tuple[str, ...] = ("gemini-2.5-flash-preview-tts", "gemini-3.8-flash-tts"),
                 tts_voice: str = "Charon", cache_dir: Path | None = None, timeout: float = 90.0,
                 try_timeout: float | None = None, cooldown: float = 0.0) -> None:
        """try_timeout and cooldown are for a person waiting on a phone (the app sets them; the evaluation does not):
        a model that does not answer in try_timeout seconds, or is overloaded twice, is left alone for cooldown
        seconds and the next model answers instead."""
        self.key, self.models, self.tts_models, self.voice = api_key, models, tts_models, tts_voice
        self.cache = cache_dir
        self.http = httpx.Client(timeout=timeout)
        self.last_model: str | None = None
        self.try_timeout, self.cooldown = try_timeout, cooldown
        self.tts_timeout = 40.0  # speaking a long message takes longer than hearing a short one
        self.down_until: dict[str, float] = {}

    def _call(self, models: tuple[str, ...], body: dict, try_timeout: float | None = None) -> dict:
        """Try each model in order, retrying overload (429/500/503) with backoff before falling back.

        With try_timeout set (the live app), nobody is kept waiting on a model that is not answering: a timeout moves
        straight to the next model, overload gets one retry, and a model that failed is skipped for cooldown seconds
        (unless every model is resting, in which case all are tried)."""
        import time

        quick = self.try_timeout is not None
        wait = try_timeout if (quick and try_timeout) else self.try_timeout
        now = time.monotonic()
        rested = tuple(m for m in models if self.down_until.get(m, 0.0) <= now)
        errors = []
        for model in rested or models:
            for attempt in range(2 if quick else 3):
                try:
                    r = self.http.post(API.format(model=model), params={"key": self.key}, json=body,
                                       **({"timeout": wait} if quick else {}))
                except httpx.HTTPError as e:
                    errors.append(f"{model}: {e}")
                    if quick and isinstance(e, httpx.TimeoutException):
                        break
                    time.sleep(1.5 * (attempt + 1))
                    continue
                if r.status_code == 200:
                    self.last_model = model
                    return r.json()
                errors.append(f"{model} {r.status_code}: {r.text[:160]}")
                if r.status_code not in (429, 500, 503):
                    break
                time.sleep(1.5 * (attempt + 1))
            if quick and self.cooldown:
                self.down_until[model] = time.monotonic() + self.cooldown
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
            checks += rate_check(raw, tr)
        if raw.get("trader_quote_per_qtl"):
            checks.append(ground(tr, "trader_quote_per_qtl", raw.get("trader_quote_per_qtl"),
                                 raw.get("trader_quote_span", ""), True))
        if raw.get("reserve_price_per_qtl"):
            checks.append(ground(tr, "reserve_price_per_qtl", raw.get("reserve_price_per_qtl"),
                                 raw.get("reserve_span", ""), True))
        checks += plausibility(raw)
        return Heard(tr, raw.get("english", ""), raw, checks)

    def hear_intent(self, audio: bytes, question: str, mime: str = "audio/wav") -> dict:
        raw = self._json(audio, mime, INTENT_PROMPT.format(question=question), INTENT_SCHEMA)
        if raw["intent"] in ("yes", "no", "choose_option", "store", "cancel") and (not raw.get("span") or raw["span"] not in raw["transcript"]):
            raw["intent"] = "unclear"  # ungrounded yes is not a yes
        return raw

    def speak(self, text_kn: str) -> bytes:
        """WAV bytes for Kannada text. Cached by hash so the demo and repeated prompts cost nothing."""
        # "v2": audio cached before 12 Dec may have the style instruction read aloud (see STYLED below)
        h = hashlib.sha256(f"v2|{self.tts_models[0]}|{self.voice}|{text_kn}".encode()).hexdigest()[:24]
        if self.cache:
            f = self.cache / f"{h}.wav"
            if f.exists():
                return f.read_bytes()
        def body_for(model: str) -> dict:
            # Only the model the style line was tested on gets it. Another model read the instruction itself aloud
            # ("...at an unhurried pace, like a trusted village helper: ನಾನು ಕೇಳಿದ್ದು..."), so it is given the
            # farmer's text and nothing else.
            text = (STYLE + text_kn) if model in STYLED else text_kn
            return {"contents": [{"parts": [{"text": text}]}],
                    "generationConfig": {"responseModalities": ["AUDIO"], "speechConfig": {
                        "voiceConfig": {"prebuiltVoiceConfig": {"voiceName": self.voice}}}}}

        part = None
        import time

        # a model that is over its quota or not answering must not stop the other one from speaking: the models that
        # are not resting go first, and a failed call moves on to the next attempt
        now = time.monotonic()
        order = sorted(self.tts_models, key=lambda m: self.down_until.get(m, 0.0) > now)
        failed: list[str] = []
        for attempt in range(4):
            model = order[attempt % len(order)]
            try:
                d = self._call((model,), body_for(model), try_timeout=self.tts_timeout)
            except RuntimeError as e:
                failed.append(str(e))
                continue
            try:
                part = d["candidates"][0]["content"]["parts"][0]["inlineData"]
                break
            except (KeyError, IndexError):  # the model returned no audio (finishReason OTHER); try again
                continue
        if part is None:
            raise RuntimeError("TTS returned no audio after 4 attempts" + (": " + " | ".join(failed[-2:]) if failed else ""))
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
