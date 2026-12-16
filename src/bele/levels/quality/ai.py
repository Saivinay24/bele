"""What the model is asked, and the checks its answer must pass before code uses it. The model reads; it never grades
a price. Any field it adds beyond the schema is dropped here."""

from __future__ import annotations

from typing import Any

from bele.levels.quality import params as P

METER_PROMPT = (
    "This photo should show the display of a grain moisture meter used on a maize sample at a farm. Read the number "
    "on the display as the moisture percentage. If no meter display is clearly readable in the photo, set readable "
    "to false and moisture_pct to null. Do not guess and do not estimate moisture from the grain itself.")

METER_SCHEMA = {"type": "OBJECT", "properties": {"readable": {"type": "BOOLEAN"},
                                                  "moisture_pct": {"type": "NUMBER", "nullable": True}},
                "required": ["readable", "moisture_pct"]}

GRADE_PROMPT = (
    "These photos show maize grain drawn from bags of one farm lot, one photo per bag. Estimate, for the lot as a "
    "whole, what you can see: foreign_matter_pct (% by weight: husk, straw, weed seeds, stones, dirt), admixture_pct "
    "(% by weight: other edible grains or another maize variety), damaged_shrivelled_pct (% by weight: sprouted, "
    "heat, mould or insect damaged, immature or shrivelled kernels), weevilled_pct (% by count: kernels bored by "
    "insects), and fungus_seen (true if mould or fungus is visible). Give confidence low, medium or high and one "
    "short note. Estimate only from what is visible; if the photos do not show grain, set confidence low. "
    "Definitions follow the e-NAM tradable parameters for maize.")

GRADE_SCHEMA = {"type": "OBJECT", "properties": {
    "foreign_matter_pct": {"type": "NUMBER"}, "admixture_pct": {"type": "NUMBER"},
    "damaged_shrivelled_pct": {"type": "NUMBER"}, "weevilled_pct": {"type": "NUMBER"},
    "fungus_seen": {"type": "BOOLEAN"}, "confidence": {"type": "STRING", "enum": ["low", "medium", "high"]},
    "note": {"type": "STRING"}},
    "required": ["foreign_matter_pct", "admixture_pct", "damaged_shrivelled_pct", "weevilled_pct", "fungus_seen",
                 "confidence"]}

SEEN = ("foreign_matter_pct", "admixture_pct", "damaged_shrivelled_pct", "weevilled_pct")


def _num(x: Any) -> float | None:
    if isinstance(x, bool) or not isinstance(x, (int, float)):
        return None
    return float(x)


def check_meter(data: dict | None) -> float | None:
    """The model's meter reading when it passes the checks: readable, a number, inside the meter's range."""
    if not data or data.get("readable") is not True:
        return None
    v = _num(data.get("moisture_pct"))
    if v is None or not P.METER_MIN_PCT <= v <= P.METER_MAX_PCT:
        return None
    return round(v, 1)


def check_grade(data: dict | None) -> dict | None:
    """The model's visible estimates when every one is a number from 0 to 100 and fungus_seen is a boolean.
    Returns only the schema's fields: anything else the model said (a price, a grade name) is dropped."""
    if not data:
        return None
    seen = {k: _num(data.get(k)) for k in SEEN}
    if any(v is None or not 0 <= v <= 100 for v in seen.values()) or not isinstance(data.get("fungus_seen"), bool):
        return None
    conf = data.get("confidence") if data.get("confidence") in ("low", "medium", "high") else "low"
    note = data.get("note") if isinstance(data.get("note"), str) else ""
    return {"seen": {k: round(v, 2) for k, v in seen.items()}, "fungus_seen": data["fungus_seen"],
            "confidence": conf, "note": note[:200]}
