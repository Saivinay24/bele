"""The one line the farmer hears before he lists: who needs his crop this week, by kind.

Filled from the language tables (the `# --- demand view ---` block of each), like every other line Bele says. It
says how many buyers and of what kind, never who and never a price: needs are counts, and prices arrive only in the
sealed bid round. Kept out of agent/messages.py, whose functions are held to the frozen Kannada snapshot.
"""

from __future__ import annotations

from bele.agent.messages import _e, _s, crop_name
from bele.domain.demand import KIND_ORDER


def demand_line(summary: dict, lang: str = "kn") -> tuple[str, str]:
    """(his language, English) for a summary from bele.domain.demand.summarize."""
    crop, km, n = summary["crop"], f"{summary['within_km']:g}", summary["buyers"]
    if n == 0:
        return (_s(lang, "demand_none", km=km, crop=crop_name(crop, lang)),
                _e("demand_none", km=km, crop=crop))
    parts_s, parts_e = [], []
    for kind in KIND_ORDER:
        k = summary["by_kind"].get(kind, 0)
        if k:
            key = f"demand_{kind}_{'1' if k == 1 else 'n'}"
            parts_s.append(_s(lang, key, n=k))
            parts_e.append(_e(key, n=k))
    key = "demand_line_1" if n == 1 else "demand_line_n"
    return (_s(lang, key, n=n, km=km, crop=crop_name(crop, lang), kinds=", ".join(parts_s)),
            _e(key, n=n, km=km, crop=crop, kinds=", ".join(parts_e)))
