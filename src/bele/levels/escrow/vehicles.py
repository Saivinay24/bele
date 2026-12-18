"""A transporter's vehicles: by form, or by voice (audio or text to a draft, read back, he confirms).

The language model only turns his words into a draft (kind, capacity, base mandi, rate per km, minimum fare, free
dates). Code then checks every figure against the words he said: a number that is not in his words is dropped and
asked back, never kept. With no key (the labelled fallback) a typed sentence is read by the rule parser below; audio
with no key cannot be heard, and he is asked to type it or use the form. Nothing is saved until he confirms the
read-back. His posted rate never sets a price: it only filters which jobs he is shown (decision F6).
"""

from __future__ import annotations

import re
from datetime import date

from pydantic import BaseModel, Field, field_validator, model_validator

from bele.geo import MANDIS
from bele.levels.escrow import params as P

FIELDS = ("kind", "capacity_qtl", "mandi", "rate_per_km_rupees", "min_fare_rupees", "free_from", "free_to")


class VehicleIn(BaseModel):
    kind: str
    capacity_qtl: float = Field(gt=0, le=P.VEHICLE_MAX_CAPACITY_QTL)
    mandi: str
    rate_per_km_rupees: float = Field(gt=0, le=P.RATE_PER_KM_MAX_RUPEES)
    min_fare_rupees: float = Field(ge=0, le=P.MIN_FARE_MAX_RUPEES)
    free_from: date
    free_to: date

    @field_validator("kind")
    @classmethod
    def _kind(cls, v: str) -> str:
        if v not in P.VEHICLE_KINDS:
            raise ValueError(f"one of: {', '.join(P.VEHICLE_KINDS)}")
        return v

    @field_validator("mandi")
    @classmethod
    def _mandi(cls, v: str) -> str:
        if v not in MANDIS:
            raise ValueError("unknown mandi")
        return v

    @model_validator(mode="after")
    def _dates(self):
        if self.free_to < self.free_from:
            raise ValueError("free_to is before free_from")
        if (self.free_to - self.free_from).days > 366:
            raise ValueError("a free window is at most a year; list it again next season")
        return self

    def stored(self) -> dict:
        return {"kind": self.kind, "capacity_qtl": self.capacity_qtl, "mandi": self.mandi,
                "rate_per_km_paise": int(round(self.rate_per_km_rupees * 100)),
                "min_fare_paise": int(round(self.min_fare_rupees * 100)), "free_from": self.free_from,
                "free_to": self.free_to}


SCHEMA = {"type": "OBJECT", "properties": {
    "transcript": {"type": "STRING"},
    "kind": {"type": "STRING", "enum": list(P.VEHICLE_KINDS), "nullable": True},
    "capacity_qtl": {"type": "NUMBER", "nullable": True},
    "mandi": {"type": "STRING", "enum": sorted(MANDIS), "nullable": True},
    "rate_per_km_rupees": {"type": "NUMBER", "nullable": True},
    "min_fare_rupees": {"type": "NUMBER", "nullable": True},
    "free_from": {"type": "STRING", "nullable": True, "description": "YYYY-MM-DD"},
    "free_to": {"type": "STRING", "nullable": True, "description": "YYYY-MM-DD"}},
    "required": ["transcript"]}


def prompt(today: date) -> str:
    return ("A truck owner in Karnataka describes one vehicle he offers for hire, in Kannada, Telugu, Hindi or English. "
            "Write what he said in 'transcript' in the script he spoke, then fill only what he actually said: vehicle "
            f"type (one of {', '.join(P.VEHICLE_KINDS)}), capacity in quintal (1 tonne = 10 quintal), base mandi, rate "
            "in rupees per km, minimum fare in rupees, and the dates he is free (YYYY-MM-DD; today is "
            f"{today.isoformat()}). Leave a field null if he did not say it. Never guess a number.")


KIND_WORDS = {"tractor trolley": ("tractor", "trolley"), "pickup": ("pickup", "pick-up", "pick up"),
              "tempo": ("tempo",), "LCV": ("lcv", "light"), "truck": ("truck", "lorry")}
MONTHS = {m: i + 1 for i, m in enumerate(("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov",
                                          "dec"))}


def _num(s: str) -> float:
    return float(s.replace(",", ""))


def _dates(text: str, today: date) -> list[date]:
    out: list[date] = []
    for y, m, d in re.findall(r"\b(20\d\d)-(\d\d)-(\d\d)\b", text):
        out.append(date(int(y), int(m), int(d)))
    for d, mon in re.findall(r"\b(\d{1,2})\s*(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\b", text):
        try:
            x = date(today.year, MONTHS[mon], int(d))
        except ValueError:
            continue
        out.append(x if x >= today else date(today.year + 1, x.month, x.day))
    return out


def parse_text(text: str, today: date) -> dict:
    """The fallback reader for a typed sentence (no model): digits and English words only. What it cannot find stays
    null and is asked back."""
    # Parse dates separately so their hyphens and day numbers cannot become amounts.
    ds = _dates(text.lower(), today)
    t = re.sub(r"\b20\d\d-\d\d-\d\d\b", " ", text.lower())
    t = re.sub(r"[-−]\s*\d[\d,]*(?:\.\d+)?|\d+(?:\.\d+)?e[+-]?\d+", " ", t)
    out: dict = dict.fromkeys(FIELDS)
    for kind, words in KIND_WORDS.items():
        if any(w in t for w in words):
            out["kind"] = kind
            break
    m = re.search(r"(\d[\d,]*(?:\.\d+)?)\s*(quintal|qtl|q\b|tonne|ton\b|tons\b|t\b)", t)
    if m:
        out["capacity_qtl"] = _num(m.group(1)) * (10 if m.group(2).startswith("t") else 1)
    for mandi in sorted(MANDIS, key=len, reverse=True):
        if mandi.lower() in t:
            out["mandi"] = mandi
            break
    m = re.search(r"(?:rs\.?|₹)?\s*(\d[\d,]*(?:\.\d+)?)\s*(?:rs|rupees)?\s*(?:a|per|/)\s*km", t)
    if m:
        out["rate_per_km_rupees"] = _num(m.group(1))
    m = re.search(r"(?:minimum|min)(?:\s+fare)?\s*(?:of)?\s*(?:rs\.?|₹)?\s*(\d[\d,]*(?:\.\d+)?)", t)
    if m:
        out["min_fare_rupees"] = _num(m.group(1))
    if ds:
        out["free_from"], out["free_to"] = min(ds), max(ds)
    return out


def _numbers_in(words: str) -> set[float]:
    return {_num(x) for x in re.findall(r"\d[\d,]*(?:\.\d+)?", words)}


def check_against_words(draft: dict, words: str) -> tuple[dict, list[str]]:
    """Keep a figure only if it is in his words (capacity may also be said in tonnes). Returns the checked draft and
    the fields dropped because they were not in the words."""
    nums = _numbers_in(words)
    out, dropped = dict(draft), []
    for f in ("rate_per_km_rupees", "min_fare_rupees"):
        if out.get(f) is not None and float(out[f]) not in nums:
            out[f] = None
            dropped.append(f)
    c = out.get("capacity_qtl")
    if c is not None and float(c) not in nums and float(c) / 10 not in nums:
        out["capacity_qtl"] = None
        dropped.append("capacity_qtl")
    for f in ("free_from", "free_to"):
        if out.get(f) is not None:
            try:
                d = date.fromisoformat(str(out[f]))
            except ValueError:
                out[f] = None
                dropped.append(f)
                continue
            if float(d.day) not in nums:
                out[f] = None
                dropped.append(f)
            else:
                out[f] = d
    return out, dropped


def out_of_range(draft: dict) -> tuple[dict, list[str]]:
    """Leave out a figure no vehicle can have (a 5000 quintal LCV, Rs 999 a km): it is asked for again instead of
    failing at confirm. Same limits as VehicleIn."""
    lim = {"capacity_qtl": (0, P.VEHICLE_MAX_CAPACITY_QTL, False), "rate_per_km_rupees": (0, P.RATE_PER_KM_MAX_RUPEES, False),
           "min_fare_rupees": (0, P.MIN_FARE_MAX_RUPEES, True)}
    out, bad = dict(draft), []
    for f, (lo, hi, zero_ok) in lim.items():
        v = out.get(f)
        if v is None:
            continue
        try:
            x = float(v)
        except (TypeError, ValueError):
            out[f] = None
            bad.append(f)
            continue
        if x > hi or x < lo or (x == lo and not zero_ok):
            out[f] = None
            bad.append(f)
    return out, bad


def missing(draft: dict) -> list[str]:
    return [f for f in FIELDS if draft.get(f) in (None, "")]
