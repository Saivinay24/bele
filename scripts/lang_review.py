"""Write docs/LANG_REVIEW.md: every Telugu and Hindi string for a native reader, in the order the farmer meets it.

The sheet is generated from the language tables (src/bele/lang/*.py), never edited by hand; tests/test_lang.py fails
if the committed sheet and this script's output differ. Run after changing a table:

    uv run python scripts/lang_review.py
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from bele.lang import LANGUAGES, en_messages, get

OUT = ROOT / "docs" / "LANG_REVIEW.md"
REVIEWED = ("te", "hi")
STATUS = "machine drafted, native check pending"

# where the farmer meets each message, in the order of a sale; a key belongs to the first stage whose prefix it has
STAGES = [
    ("1. His lot read back, and the yes to share it", ("consent_",)),
    ("2. Telling the lender first", ("ask_tell_trader", "last_look_", "trader_agreed", "dues_dispute")),
    ("3. Waiting for the bids", ("bids_open", "widened", "days_", "first_")),
    ("4. The offers", ("options_", "below_min", "village_load_", "quote_is_better", "dues_not_covered")),
    ("5. Choosing, and the yes to the sale", ("confirm_", "sale_agreed", "by_")),
    ("5b. Harvest day: both at the field, the weighbridge, the agreed weight (weigh first)", ("weigh_",)),
    ("6. The buyer's money, and when a sale falls through",
     ("funds_in", "payment_chased", "buyer_", "sale_cancelled", "offers_expired")),
    ("7. The truck", ("clock_", "truck_")),
    ("8. The weigh slip and his money", ("slip_", "payout_held", "paid_")),
    ("9. Storing in the warehouse instead", ("loan_", "stored_")),
    ("10. When Bele stops for a person", ("stopped", "need_approval")),
    ("11. Who needs his crop this week (said once, just before the question in 1)", ("demand_",)),

    ("12. On a phone call (Call Bele; the telephone line is simulated)", ("call_",)),
    ("13. The quality check of his lot (L3; AI suggested, not yet validated)", ("quality_",)),
    ("13. Before and after the sale: the agenda's alerts and the crop advisor (retention level)", ("ret_",)),
    ("13. The buyer's own screen (said to buyers and transporters, never to a farmer)", ("buyers_",)),
    ("13. The seller agent: messages to traders, the one counter-ask, the standby, his steps, the receipt and his "
     "questions (lang/more/seller.py; the seller_kw_ entries are words listened for, not sentences)", ("seller_",)),
]
TAP_EN = {"yes": "yes", "no": "no", "store": "keep it in the warehouse", "payout": "yes, send it",
          "cancel": "cancel the sale", "confirm": "yes, I confirm", "mine": "my figure", "his": "his figure"}
TAP_ORDER = list(TAP_EN)


def stage_of(key: str) -> str:
    for title, prefixes in STAGES:
        if key.startswith(prefixes):
            return title
    raise KeyError(f"message key {key!r} has no stage in scripts/lang_review.py")


def cell(text: str) -> str:
    """A table cell: pipes escaped, the leading and trailing spaces the templates join on made visible."""
    t = text.replace("|", "\\|").replace("\n", " ")
    return t.strip() if t.strip() == t else f"`{t}`" if "`" not in t else t.strip()


def check_notes(code: str) -> list[tuple[str, str, str]]:
    """(where, line text, note) for every `# check:` comment in a language module, read from its source."""
    lines = (ROOT / "src" / "bele" / "lang" / f"{code}.py").read_text(encoding="utf-8").splitlines()
    out = []
    for i, line in enumerate(lines):
        m = re.search(r"#\s*check:\s*(.*)$", line)
        if not m or i < 6:  # the module docstring explains the convention; it is not a note
            continue
        where = "?"
        for j in range(i, -1, -1):
            k = re.match(r'^\s{4}"([^"]+)":', lines[j])
            t = re.match(r"^([A-Z_]+) = ", lines[j])
            d = re.match(r"^def (\w+)", lines[j])
            if k:
                # a table is opened by `NAME = {` or extended by `NAME.update({` (the call channel block)
                table = next((re.match(r"^([A-Z_]+)(?: = |\.update\()", lines[n]).group(1) for n in range(j, -1, -1)
                              if re.match(r"^([A-Z_]+)(?: = |\.update\()", lines[n])), "")
                where = f"message `{k.group(1)}`" if table == "MESSAGES" else f"{table.lower()} `{k.group(1)}`"
                break
            if t:
                where = f"table {t.group(1).lower()}"
                break
            if d:
                where = "number table"
                break
        out.append((where, line[:m.start()].strip().rstrip(","), m.group(1).strip()))
    return out


def _store_names(code: str) -> dict[str, str]:
    """The stores added with the demand view, kept in each table module apart from NAMES."""
    import importlib

    return getattr(importlib.import_module(f"bele.lang.{code}"), "STORE_NAMES", {})


def number_rows(code: str) -> list[str]:
    by_value: dict[float, list[str]] = {}
    for w, v in get(code).number_words.items():
        by_value.setdefault(float(v), []).append(w)
    rows = []
    for v in sorted(by_value):
        shown = int(v) if v.is_integer() else v
        rows.append(f"| {shown} | {', '.join(sorted(by_value[v]))} |")
    return rows


def language_section(code: str) -> list[str]:
    L, en = get(code), en_messages()
    out = [f"## {L.name_en} ({L.name})", "",
           f"Status: **{STATUS}**. Voice: {L.voice} (other voice {L.alt_voice}), locale {L.speech_locale}.", ""]

    out += ["### The buttons he taps", "", "These words are also written to the case file as what he said.", "",
            "| button | English | draft |", "|---|---|---|"]
    for k in sorted(L.tap_words, key=lambda k: (TAP_ORDER.index(k) if k in TAP_ORDER else 99, k)):
        out.append(f"| `{k}` | {TAP_EN.get(k, k)} | {cell(L.tap_words[k])} |")
    out.append("")

    stage = None
    for key, text in en.items():
        s = stage_of(key)
        if s != stage:
            out += ["", f"### {s}", "", "| key | English meaning | draft |", "|---|---|---|"]
            stage = s
        out.append(f"| `{key}` | {cell(text)} | {cell(L.messages[key])} |")
    out.append("")

    out += ["### Crop names", "", "| crop | draft |", "|---|---|"]
    out += [f"| {c} | {L.crops[c]} |" for c in L.crops]
    out += ["", "### Buyer and lender names, as they are read out", "", "| name | draft |", "|---|---|"]
    out += [f"| {n} | {L.names[n]} |" for n in L.names]
    out += [f"| {n} | {local} |" for n, local in _store_names(code).items()]
    out += ["", "### Words Bele listens for", "",
            "Examples given to the hearing model, not a closed list.", "", "| meaning | draft |", "|---|---|"]
    out += [f"| {k} | {cell(v)} |" for k, v in L.listen.items()]
    out += ["", f"Words that mean he owes money: {', '.join(L.debt_words)}", ""]
    out += ["### Numbers Bele reads in what he says", "",
            ("Every spelling the grounding check accepts, by value. A missing everyday spelling means a figure he "
            "said would be asked back instead of trusted."), "", "| value | words |", "|---|---|"]
    out += number_rows(code)
    if L.modifiers:
        out += ["", "Words that change the next number: "
                + ", ".join(f"{w} ({'+' if v > 0 else ''}{v})" for w, v in L.modifiers.items())]
    out.append("")
    return out


def render() -> str:
    out = ["# Language review sheet", "",
           ("Generated by `scripts/lang_review.py` from the language tables in `src/bele/lang/`. Do not edit by hand: "
           "change the table, run the script, commit both."), "",
           ("Money is always written as digits (for example ₹15,000) and is never translated. A figure in "
           "`{braces}` is filled in by Bele. A leading or trailing space in a draft (shown in `code`) joins it to "
           "the sentence before or after."), "",
           "## Status", "", "| language | status | checked by | checked on |", "|---|---|---|---|"]
    for code, L in LANGUAGES.items():
        status = "not yet native-checked" if code not in REVIEWED else STATUS
        if L.native_checked:
            status = "native checked"
        out.append(f"| {L.name_en} ({L.name}) | {status} | {L.checked_by or '-'} | {L.checked_on or '-'} |")
    out += ["", ("Kannada strings are the originals Bele has used since the start; they are not listed here and have "
            "not been checked by a native reader either."), "",
            "## Least sure", "", "The drafter's own doubts, marked `# check:` in the source. Check these first.", "",
            "| language | where | draft | doubt |", "|---|---|---|---|"]
    for code in REVIEWED:
        for where, text, note in check_notes(code):
            out.append(f"| {get(code).name_en} | {where} | {cell(text)} | {cell(note)} |")
    out.append("")
    for code in REVIEWED:
        out += language_section(code)
    text = "\n".join(out).rstrip() + "\n"
    if "\u2014" in text:
        raise ValueError("an em dash reached the review sheet; rewrite the source string")
    return text


if __name__ == "__main__":
    OUT.write_text(render(), encoding="utf-8")
    print(f"wrote {OUT.relative_to(ROOT)}")
