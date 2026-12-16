"""The rules of the quality level, in code. The model only reads a meter display and estimates what it sees in the
sample photos; every Range, every match, band, dispute and human review is decided here, and nothing here touches a
price, the settlement slip or who wins.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import math
import random
from typing import Any

from bele.levels.quality import params as P


def bags_to_sample(bags_total: int) -> int:
    """How many bags are photographed: 5% rounded up, at least one (STANDARD section 5), at most SAMPLE_MAX_BAGS."""
    if not 1 <= bags_total <= P.BAGS_MAX:
        raise ValueError(f"bags_total: 1 to {P.BAGS_MAX}")
    return min(bags_total, P.SAMPLE_MAX_BAGS, max(P.SAMPLE_MIN_BAGS, math.ceil(bags_total * P.SAMPLE_SHARE)))


def pick_bags(bags_total: int, rng: random.Random | None = None) -> list[int]:
    """The bag numbers (1-based) to photograph, drawn by the server. `rng` is for tests; the default is the operating
    system's random source, which a caller cannot seed."""
    n = bags_to_sample(bags_total)
    r = rng or random.SystemRandom()
    return sorted(r.sample(range(1, bags_total + 1), n))


def range_of(parameter: str, value: float) -> int:
    """0, 1 or 2 for Range-1/2/3, 3 when above every Range-3 limit."""
    for i, limit in enumerate(P.RANGES[parameter]):
        if value <= limit:
            return i
    return 3


def grade(moisture_pct: float, seen: dict[str, float], fungus_seen: bool) -> dict[str, Any]:
    """The Range a lot is in by the table: the worst parameter decides. `seen` holds the model's estimates of the
    visible parameters (foreign matter, admixture, damaged and shrivelled, weevilled). Fungus seen puts it outside the
    table (the standard: free from fungus infestation)."""
    values = {"moisture_pct": float(moisture_pct), **{k: float(v) for k, v in seen.items() if k in P.RANGES}}
    by = {k: range_of(k, v) for k, v in values.items()}
    worst = 3 if fungus_seen else max(by.values())
    name = P.RANGE_NAMES[worst] if worst < 3 else P.OUTSIDE
    return {"range": name, "by_parameter": {k: (P.RANGE_NAMES[i] if i < 3 else P.OUTSIDE) for k, i in by.items()},
            "deciding": sorted(k for k, i in by.items() if i == worst) + (["fungus_seen"] if fungus_seen else []),
            "values": values, "decided_by": "code (the table in params.RANGES)"}


def meter_check(typed: float | None, ai: float | None) -> dict[str, Any]:
    """Which moisture figure the inspection carries, and whether a person must look (F4).
    Both present and further apart than the published tolerance: human_review, decided here."""
    if typed is None and ai is None:
        return {"status": "no_reading", "moisture_pct": None, "source": None, "difference_points": None}
    if typed is not None and ai is not None:
        d = round(abs(typed - ai), 2)
        if d > P.TOLERANCE_POINTS:
            return {"status": "human_review", "moisture_pct": None, "source": None, "difference_points": d}
        return {"status": "agreed", "moisture_pct": typed, "source": "typed_and_ai_agree", "difference_points": d}
    if typed is not None:
        return {"status": "typed_only", "moisture_pct": typed, "source": "typed", "difference_points": None}
    return {"status": "ai_only", "moisture_pct": ai, "source": "ai_read", "difference_points": None}


def compare(sealed: float, rescan: float) -> dict[str, Any]:
    """The rescan at pickup against the sealed reading, by the published band. An edge the band does not cover (the
    two readings fall on either side of the no-load line) is human_review."""
    d = round(abs(rescan - sealed), 2)
    reject = P.REJECT_PCT["maize"]
    if (sealed > reject) != (rescan > reject):
        result, decision = "human_review", (f"the two readings fall on either side of the no-load line ({reject}%); "
                                            "the band does not decide this, a person at the Cafe does")
    elif d <= P.MATCH_POINTS:
        result, decision = "match", "the sealed reading stands"
    elif d <= P.TOLERANCE_POINTS:
        result, decision = "within_band", "inside the published tolerance: the sealed reading stands"
    else:
        result, decision = "dispute", ("beyond the published tolerance: the sealed sample goes to the yard laboratory "
                                       "through the Cafe; the slip still pays on the farm-gate reading meanwhile")
    return {"result": result, "difference_points": d, "tolerance_points": P.TOLERANCE_POINTS,
            "match_points": P.MATCH_POINTS, "decision": decision, "decided_by": "code"}


# ------------------------------------------------------------------ the seal (QR payload)

SEAL_FIELDS = ("v", "lot", "sample", "moisture", "grade", "photos", "at")


def photos_hash(sha256s: list[str]) -> str:
    """One hash over the photo hashes of the inspection, in sorted order."""
    return hashlib.sha256("\n".join(sorted(sha256s)).encode()).hexdigest()


def _canonical(body: dict) -> bytes:
    return json.dumps({k: body[k] for k in SEAL_FIELDS}, sort_keys=True, separators=(",", ":")).encode()


def sign(secret: bytes, body: dict) -> str:
    return hmac.new(secret + b"|quality-seal", _canonical(body), hashlib.sha256).hexdigest()[:32]


def seal_payload(secret: bytes, body: dict) -> str:
    """The QR text: compact JSON with the HMAC as `sig`."""
    return json.dumps({**{k: body[k] for k in SEAL_FIELDS}, "sig": sign(secret, body)}, sort_keys=True,
                      separators=(",", ":"))


def read_payload(secret: bytes, text: str) -> tuple[dict | None, bool]:
    """(body, signature good). A payload that is not JSON or lacks a field gives (None, False)."""
    try:
        d = json.loads(text)
        if not isinstance(d, dict) or not all(k in d for k in (*SEAL_FIELDS, "sig")) or not isinstance(d["sig"], str):
            return None, False
        return d, hmac.compare_digest(d["sig"], sign(secret, d))
    except (ValueError, TypeError):
        return None, False
