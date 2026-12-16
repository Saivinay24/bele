"""Messages to traders: worded by the language model when it is live, a template from the language table otherwise.

The model never sees a figure or a private fact. It is given the meaning of the message and asked for a short text in
the trader's language that carries named slots ({crop}, {qty}, {area}, {closes}, {ask}); code fills every slot. Then
code checks the text before anything is sent:
  * it must carry exactly the slots asked for, no digit of any script and no number word (English, or any word in
    the language tables' number lists), so no figure can come from the model;
  * the filled text must hold none of the farmer's canaries: his name, village, phone, his dues, his lender, his own
    trader's quote (whole-word match for names, number-for-number match for figures).
A text that fails any check is not sent; the template is, and the label says "fallback" with the reason.
"""

from __future__ import annotations

import re
from typing import Any

from bele.agent import messages as MSG
from bele.agent.case import CaseView
from bele.lang import LANGUAGES, en_messages, get, placeholders
from bele.levels.seller import params as P

NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?")
TEXT_SCHEMA = {"type": "OBJECT", "properties": {"text": {"type": "STRING"}}, "required": ["text"]}


def _ascii_digits(text: str) -> str:
    for L in LANGUAGES.values():
        text = text.translate(L.digit_table)
    return text


def canaries(v: CaseView, farmer: dict | None = None) -> dict[str, Any]:
    """What a message to a buyer must never carry, for this lot. Names and words are strings; figures are numbers
    (rupees), compared number for number so 15,000 and 15000 and ೧೫೦೦೦ are the same figure."""
    words: dict[str, str] = {}
    figures: dict[str, float] = {}
    if farmer:
        if farmer.get("name"):
            words["farmer name"] = farmer["name"]
        if farmer.get("phone_last4"):
            words["phone last four"] = str(farmer["phone_last4"])
    if v.payee_name:
        words["payee name"] = v.payee_name
    if v.lot:
        words["village"] = v.lot.village_cluster
        if v.lot.trader_quote_per_qtl:
            figures["trader quote"] = float(v.lot.trader_quote_per_qtl)
    if v.dues:
        from bele.agent.orchestrator import Agent

        words["lender"] = v.dues.trader_name
        figures["dues principal"] = float(v.dues.principal_rupees)
        figures["dues total"] = Agent._trader_dues(v.dues).total_paise / 100
        if v.dues.agreed_total_rupees:
            figures["dues agreed"] = float(v.dues.agreed_total_rupees)
    return {"words": {k: w for k, w in words.items() if w and len(str(w)) >= 3},
            "figures": {k: f for k, f in figures.items() if f >= 100}}


def leaks(text: str, canary: dict[str, Any]) -> list[str]:
    hit = []
    flat = _ascii_digits(text)
    low = flat.lower()
    for k, w in canary["words"].items():
        forms = {str(w).lower()} | {MSG.names(str(w), c).lower() for c in LANGUAGES}
        # Latin forms as whole words; a name in an Indic script is matched anywhere (case endings attach to it)
        if any((re.search(rf"(?<![A-Za-z0-9]){re.escape(f)}(?![A-Za-z0-9])", low) if f.isascii() else f in low)
               for f in forms if f):
            hit.append(k)
    nums = []
    for tok in NUMBER.findall(flat):
        try:
            nums.append(float(tok.replace(",", "")))
        except ValueError:
            continue
    for k, f in canary["figures"].items():
        if any(abs(n - f) < 0.005 or abs(n - round(f)) < 0.005 for n in nums):
            hit.append(k)
    return sorted(hit)


EN_NUMBER_WORDS = re.compile(
    r"\b(zero|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|fifteen|sixteen|"
    r"seventeen|eighteen|nineteen|twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety|hundred|thousand|lakh|"
    r"lakhs|crore|half|dozen)\b", re.I)


def number_words_in(text: str) -> list[str]:
    """Figures written as words: English, and every number word and multiplier the language tables know."""
    hits = EN_NUMBER_WORDS.findall(text)
    for L in LANGUAGES.values():
        t = L.norm(text)
        hits += [w for w in (*L.number_words, *L.multipliers) if len(w) > 1 and not w.isascii() and w in t]
    return hits


def check_model_text(text: Any, slots: set[str]) -> str | None:
    """None when the model's text may be used; else why not."""
    if not isinstance(text, str) or not text.strip():
        return "no text"
    if len(text) > P.MESSAGE_MAX_CHARS:
        return "too long"
    if any(ch.isdigit() for ch in text):
        return "the text carries a digit; figures come from code only"
    if number_words_in(text):
        return "the text carries a number written in words; figures come from code only"
    try:
        got = placeholders(text)
    except ValueError:
        return "broken slots"
    if got != slots:
        return f"slots {sorted(got)} instead of {sorted(slots)}"
    return None


def word(ai: Any, lang: str, key: str, fill: dict[str, str], canary: dict[str, Any], *, purpose: str,
         case_id: str | None = None) -> dict[str, Any]:
    """The message for `key` in `lang`, filled with `fill` by code. Returns {"text", "en", "lang", "ai", "mode",
    "model", "note"?, "withheld"?}. `withheld` is true (and text None) only if even the template would leak."""
    L, en_t = get(lang), en_messages()[key]
    slots = placeholders(en_t)
    label: dict[str, Any] = {"ai": True, "mode": "fallback", "model": None}
    text = None
    if ai is not None:
        prompt = (f"Write one short message to a crop trader in {L.name_en}, in {L.script} script. Meaning: \"{en_t}\". "
                  f"Write each of these slots exactly once, with the braces, where its value belongs: "
                  f"{', '.join('{' + s + '}' for s in sorted(slots))}. Code fills them in. Write no number or digit "
                  f"of any kind, and no name of any person or village. Return JSON {{\"text\": ...}}.")
        res = ai.ask_json("seller", purpose, prompt, TEXT_SCHEMA, case_id=case_id)
        label = res.label()
        if res.live:
            raw = (res.data or {}).get("text")
            why = check_model_text(raw, slots)
            if why is None:
                filled = MSG.names(raw.format(**fill), lang)
                hit = leaks(filled, canary)
                why = f"the filled text would carry {', '.join(hit)}" if hit else None
                if why is None:
                    text = filled
            if why is not None:
                label = {"ai": True, "mode": "fallback", "model": res.model,
                         "note": f"the model's text failed the code check ({why}), so the template was sent"}
    if text is None:
        text = MSG.names(L.messages[key].format(**fill), lang)
        if leaks(text, canary):
            return {"text": None, "en": None, "lang": lang, "withheld": True, **label,
                    "note": "the template would carry a private figure, so nothing was sent"}
    return {"text": text, "en": en_t.format(**fill), "lang": lang, **label}


def fmt_time(t) -> str:
    return t.strftime("%d/%m %H:%M")
