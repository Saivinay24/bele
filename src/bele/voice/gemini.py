"""Voice in and out, through the Gemini API (REST, no SDK).

Listening: one call turns a voice note in the farmer's language (or mixed with English) into a transcript, an English gloss, and a
draft lot. Every extracted field must come with the exact transcript span it was read from; code then
checks the span really is in the transcript and that its number agrees with the field. Fields that fail
the check are not trusted: the agent asks the farmer to confirm them (generator + checker).

Speaking: text in the farmer's language (from the language tables, see bele/lang/) to speech, cached on disk by
text hash. Prompts, number words, yes and no words all come from the case's language table.
"""

from __future__ import annotations

import base64
import copy
import hashlib
import io
import json
import re
import wave
from dataclasses import dataclass, field
from pathlib import Path

import httpx

from bele.lang import get

API = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"

# the Kannada tables under their old names, for callers that predate the language layer (bele/lang/kn.py holds them)
KN_DIGITS = get("kn").digit_table
KN_NUMBER_WORDS = get("kn").number_words
MULTIPLIERS = get("kn").multipliers
DEBT_WORDS = get("kn").debt_words

_LISTING_SCHEMA_T = {
    "type": "OBJECT",
    "properties": {
        "transcript": {"type": "STRING", "description": "verbatim, in the script spoken ({script} script for {language})"},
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

LISTING_TEMPLATE = """You are listening to a small farmer in {region} who wants to sell a harvest. He may speak
{language}, a {language} dialect, or mix {language} with {mix} words. Transcribe exactly what he said, then
fill the fields. For every field you fill, copy into its *_span field the exact words from your transcript that
it came from (character for character). If he did not say something, leave the field null and the span empty.
Never guess a number he did not say. Interest: {interest} style rates mean rupees per 100 per month
(2 per month = 24 per year; {half} is two and a half = 30 per year). Units: quintal = 100 kg; a tonne = 10
quintal. If he counts in bags ({bag}) and does not say the weight of a bag, leave bag_kg null: do not assume one.
If he says what his own trader offered per quintal, put it in trader_quote_per_qtl. The minimum he wants is a
different thing and goes in reserve_price_per_qtl. If he owes money, put the name of the
person he owes it to (his trader or lender, e.g. "I owe Manjunath") in trader_name, and the exact words that name him in
trader_span; leave it null only if no name was said."""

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

INTENT_TEMPLATE = """A farmer is answering a question from his selling assistant: "{question}". He may speak {language}
or mixed {language}/English. Transcribe him and classify: yes ({yes}), no ({no}),
choose_option (he names option 1/2/3, {choose} etc.), store (he wants to store / wait), cancel (he wants
to undo a sale already agreed: {cancel}), question, or unclear.
Copy the exact words that decided it into span. If in any doubt, answer unclear: a wrong yes moves his money."""


def listing_schema(lang: str = "kn") -> dict:
    L = get(lang)
    sch = copy.deepcopy(_LISTING_SCHEMA_T)
    t = sch["properties"]["transcript"]
    t["description"] = t["description"].format(script=L.script, language=L.name_en)
    return sch


def listing_prompt(lang: str = "kn") -> str:
    """The listening instruction in the farmer's language: where he is, what he may mix in, and his language's own
    words for interest, a half and a bag, all from the language table."""
    L = get(lang)
    return LISTING_TEMPLATE.format(region=L.region, language=L.name_en, mix=L.mix, interest=L.listen["interest"],
                                   half=L.listen["half"], bag=L.listen["bag"])


def intent_prompt(question: str, lang: str = "kn") -> str:
    L = get(lang)
    return INTENT_TEMPLATE.format(question=question, language=L.name_en, yes=L.listen["yes"], no=L.listen["no"],
                                  choose=L.listen["choose"], cancel=L.listen["cancel"])


CALL_LISTING_TEMPLATE = """Below, between <<< and >>>, is what a small farmer in {region} said on a call to his selling
assistant, as the call transcribed it. He may speak {language}, a {language} dialect, or mix {language} with {mix}
words. Put that text unchanged in transcript. Then fill the fields from what HE said. For every field you fill, copy
into its *_span field the exact words from that text it came from (character for character). If he did not say
something, leave the field null and the span empty. Never guess a number he did not say. Interest: {interest} style
rates mean rupees per 100 per month (2 per month = 24 per year; {half} is two and a half = 30 per year). Units:
quintal = 100 kg; a tonne = 10 quintal. If he counts in bags ({bag}) and does not say the weight of a bag, leave bag_kg
null. If he says what his own trader offered per quintal, put it in trader_quote_per_qtl. The minimum he wants is a
different thing and goes in reserve_price_per_qtl. If he owes money, put the name of the
person he owes it to (his trader or lender, e.g. "I owe Manjunath") in trader_name, and the exact words that name him in
trader_span; leave it null only if no name was said.

<<<{said}>>>"""


def call_listing_prompt(said: str, lang: str = "kn") -> str:
    """The same listening rules as a voice note, over the farmer's own lines from a voice-agent call (text, not audio)."""
    L = get(lang)
    return CALL_LISTING_TEMPLATE.format(region=L.region, language=L.name_en, mix=L.mix, interest=L.listen["interest"],
                                        half=L.listen["half"], bag=L.listen["bag"], said=said)


def listing_checks(raw: dict, tr: str, lang: str = "kn") -> list["FieldCheck"]:
    """Every filled field's span must be in the transcript `tr`, and every figure in its span. For a call, `tr` is
    the farmer's own lines as Bele received them, never the model's copy of them."""
    checks = [
        ground(tr, "crop", raw.get("crop"), raw.get("crop_span", ""), False, lang),
        ground(tr, "quantity", raw.get("quantity"), raw.get("quantity_span", ""), True, lang),
        ground(tr, "ready_when", raw.get("ready_when"), raw.get("ready_span", ""), False, lang),
    ]
    if raw.get("has_dues"):
        checks += [ground(tr, "trader_name", raw.get("trader_name"), raw.get("trader_span", ""), False, lang),
                   ground(tr, "dues_rupees", raw.get("dues_rupees"), raw.get("dues_span", ""), True, lang)]
        checks += rate_check(raw, tr, lang)
    if raw.get("trader_quote_per_qtl"):
        checks.append(ground(tr, "trader_quote_per_qtl", raw.get("trader_quote_per_qtl"),
                             raw.get("trader_quote_span", ""), True, lang))
    if raw.get("reserve_price_per_qtl"):
        checks.append(ground(tr, "reserve_price_per_qtl", raw.get("reserve_price_per_qtl"),
                             raw.get("reserve_span", ""), True, lang))
    return checks + plausibility(raw, lang)


def draft_of(raw: dict, unconfirmed: list[str], home_mandi: str, village_cluster: str) -> tuple[dict, dict | None, list[str]]:
    """The lot and dues drafts the listing form opens with, from what was heard. Months and rates are never assumed:
    a dues figure said without them leaves those fields empty and asked."""
    draft: dict = {"crop": raw.get("crop"), "quantity_qtl": qty_quintal(raw), "ready_date": raw.get("ready_when"),
                   "home_mandi": home_mandi, "village_cluster": village_cluster,
                   "reserve_price_per_qtl": raw.get("reserve_price_per_qtl"),
                   "trader_quote_per_qtl": raw.get("trader_quote_per_qtl"), "moisture_pct": raw.get("moisture_pct")}
    dues = None
    unconfirmed = list(unconfirmed)
    if raw.get("has_dues") and raw.get("dues_rupees"):
        months = raw.get("dues_months")
        rate = raw.get("interest_rate_pct_per_year")
        dues = {"trader_id": "T01", "trader_name": raw.get("trader_name") or "trader",
                "principal_rupees": raw["dues_rupees"], "rate_pa": rate / 100 if rate else None,
                "days_outstanding": int(round(months * 30)) if months else None}
        if not months:
            unconfirmed.append("dues_months")
        if not rate:
            unconfirmed.append("interest_rate")
    return draft, dues, unconfirmed


LISTING_SCHEMA = listing_schema("kn")
LISTING_PROMPT = listing_prompt("kn")
INTENT_PROMPT = intent_prompt("{question}", "kn")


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


def plausibility(raw: dict, lang: str = "kn") -> list["FieldCheck"]:
    """Checks that do not trust the transcript. Grounding only proves a value is in what the model *heard*; on
    8 kHz audio 'nooru' (100) can be heard as 'mooru' (3) and the wrong span grounds perfectly. So a lot size outside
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
    debt_words = [get(lang).norm(w).lower() for w in get(lang).debt_words]
    if not (raw.get("has_dues") and raw.get("dues_rupees")) and any(w in get(lang).norm(tr) for w in debt_words):
        # the checks above only test fields the model filled; a debt it left out is silent (HONEST_LOG 22).
        # If the words speak of a debt and no debt was filled in, ask.
        out.append(FieldCheck("dues", None, "", False, "the words mention a debt but none was filled in; ask about it"))
    return out


def rate_check(raw: dict, transcript: str, lang: str = "kn") -> list["FieldCheck"]:
    """The interest rate said as rupees per hundred per month must be in the words: 'two and a half rupees'
    reported as 24% a year (2 a month) is flagged. Months outstanding are checked the same way."""
    out = []
    pct, span = raw.get("interest_rate_pct_per_year"), raw.get("interest_span") or ""
    if pct:
        if not span or span.strip() not in transcript:
            out.append(FieldCheck("interest_rate", pct, span, False, "span not found in transcript"))
        else:
            nums = numbers_in(span, lang)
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


def numbers_in(text: str, lang: str = "kn") -> set[float]:
    """Numbers said in a span: digits (Latin or the language's own) and that language's number words, incl.
    products like twenty thousand said as two words (20 x 1000), and sums of words said one after another
    (Telugu "twenty five" said as two words is 25)."""
    L = get(lang)
    t = L.norm(text).translate(L.digit_table).replace(",", "")
    out = {float(x) for x in re.findall(r"\d+(?:\.\d+)?", t)}
    found = [w for w in re.findall(L.word_pattern, t) if w in L.number_words or w in L.modifiers]
    acc = 0.0
    cur = 0.0
    lift = 0.0  # a "saadhe / sawa / paune" word waiting for the number after it
    for i, word in enumerate(found):
        if word in L.modifiers and word not in L.number_words:
            lift += L.modifiers[word]
            continue
        w, mult = L.number_words[word], word in L.multipliers
        if lift and not mult:
            w, lift = w + lift, 0.0
        # a word that only counts the multiplier after it is not a number on its own: Telugu "oka vanda" (one
        # hundred) is 100, never 1. Measured on a phone call: the 1 passed the check and the form said 1 quintal.
        if mult or i + 1 >= len(found) or found[i + 1] not in L.multipliers:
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
    # "20 thousand" style: digit times a multiplier word
    mults = {**L.digit_multipliers, "thousand": 1000, "lakh": 100000}
    alt = "|".join(re.escape(k) for k in mults)
    for m in re.finditer(rf"(\d+(?:\.\d+)?)\s*({alt})", t):
        out.add(float(m.group(1)) * mults[m.group(2)])
    return out


def ground(transcript: str, name: str, value, span: str, numeric: bool, lang: str = "kn") -> FieldCheck:
    if value in (None, "", "unknown"):
        return FieldCheck(name, value, span, True, "not said")
    if not span or span.strip() not in transcript:
        return FieldCheck(name, value, span, False, "span not found in transcript")
    if numeric:
        nums = numbers_in(span, lang)
        if not any(abs(n - float(value)) < 1e-6 for n in nums):
            return FieldCheck(name, value, span, False, f"number {value} not in span {sorted(nums)}")
    return FieldCheck(name, value, span, True, "grounded")


STYLE_TEMPLATE = ("Read this {language} text aloud, warmly and clearly, at an unhurried pace, like a trusted village "
                  "helper: ")


def style(lang: str = "kn") -> str:
    return STYLE_TEMPLATE.format(language=get(lang).name_en)


STYLE = style("kn")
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
        # set by levels/_ai.py: called once per answered request with (provider, model, usage, seconds), so the
        # tokens of every call are counted where the cost is measured. Never raises into the call.
        self.on_usage = None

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
                t0 = time.monotonic()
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
                    d = r.json()
                    if self.on_usage:
                        try:
                            self.on_usage("gemini", model, d.get("usageMetadata") or {}, time.monotonic() - t0)
                        except Exception:  # noqa: BLE001  counting must never break a reply
                            pass
                    return d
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

    def hear_listing(self, audio: bytes, mime: str = "audio/wav", lang: str = "kn") -> Heard:
        raw = self._json(audio, mime, listing_prompt(lang), listing_schema(lang))
        tr = raw.get("transcript", "")
        return Heard(tr, raw.get("english", ""), raw, listing_checks(raw, tr, lang))

    def hear_intent(self, audio: bytes, question: str, mime: str = "audio/wav", lang: str = "kn") -> dict:
        raw = self._json(audio, mime, intent_prompt(question, lang), INTENT_SCHEMA)
        if raw["intent"] in ("yes", "no", "choose_option", "store", "cancel") and (not raw.get("span") or raw["span"] not in raw["transcript"]):
            raw["intent"] = "unclear"  # ungrounded yes is not a yes
        return raw

    def speak(self, text: str, lang: str = "kn") -> bytes:
        """WAV bytes for text in the farmer's language. Cached by hash so the demo and repeated prompts cost nothing."""
        get(lang)
        # "v2": audio cached before 12 Dec may have the style instruction read aloud (see STYLED below). Kannada keeps
        # its old key so the cache made before the language layer is still used; other languages add their code
        tag = "v2" if lang == "kn" else f"v2|{lang}"
        h = hashlib.sha256(f"{tag}|{self.tts_models[0]}|{self.voice}|{text}".encode()).hexdigest()[:24]
        if self.cache:
            f = self.cache / f"{h}.wav"
            if f.exists():
                return f.read_bytes()
        def body_for(model: str) -> dict:
            # Only the model the style line was tested on gets it. Another model read the instruction itself aloud
            # ("...at an unhurried pace, like a trusted village helper: <the farmer's line>"), so it is given the
            # farmer's text and nothing else.
            said = (style(lang) + text) if model in STYLED else text
            return {"contents": [{"parts": [{"text": said}]}],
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
