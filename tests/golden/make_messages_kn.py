"""Write tests/golden/messages_kn.json from the message functions as they are now.

Run ONCE, on the code before the language layer (HEAD 5f379b1). After that the file is the reference the
refactored messages must reproduce byte for byte; do not regenerate it to make a test pass.

    uv run python tests/golden/make_messages_kn.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from message_cases import CASES  # noqa: E402

from bele.agent import messages as MSG  # noqa: E402


def main() -> None:
    out = {}
    for name, fn, args, kw in CASES:
        kn, en = getattr(MSG, fn)(*args, **kw)
        out[name] = {"kn": kn, "en": en, "kn_named": MSG.kn_names(kn)}
    (HERE / "messages_kn.json").write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"{len(out)} cases written")


def tables() -> None:
    """The Kannada tables and prompts as they were before the language layer, so hearing and speaking in Kannada
    are proved unchanged too (written once, like messages_kn.json)."""
    from bele.api import app as A
    from bele.voice import gemini as G

    out = {"crops": MSG.CROP_KN, "names": MSG.NAMES_KN, "tap_words": A.TAP_WORDS,
           "number_words": G.KN_NUMBER_WORDS, "multipliers": G.MULTIPLIERS, "debt_words": list(G.DEBT_WORDS),
           "listing_prompt": G.LISTING_PROMPT, "intent_prompt": G.INTENT_PROMPT.format(question="Shall I go ahead?"),
           "style": G.STYLE}
    (HERE / "tables_kn.json").write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print("tables written")


if __name__ == "__main__":
    main()
    tables()
