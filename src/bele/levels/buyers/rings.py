"""Ring-pattern flags over closed bid rounds: rows for the Cafe's human review. Pure functions over the case files.

A flag never blocks a bid, never drops a buyer, never changes a ranking and never touches an account. Nothing in the
bid path reads this module. The thresholds are in params.py, each marked assumed.

Patterns (params.RING_RULES says each in one sentence):
  tight_band_under_research  the same group of buyers, on several closed rounds, every member's bid under the
                             research price at his own mandi by about the same margin (a taluk that agrees to shade
                             every yard's rate by Rs 30 is scenario S51)
  fixed_step_winner          one buyer tops round after round by the same step over the next price
  shared_identity            a registration refused as a duplicate, or two buyers whose bank account and licence end
                             in the same four characters

Research price: from the research level's price store (`price_obs`, its contract in docs/FINAL_SPEC_CONTRACT.md L1)
when that level is installed and the table exists, else the committed Agmarknet snapshot (bele/market.py). Which one
was used is written on every flag.

What a flag carries: the pattern, the buyers (id and name; the Cafe onboards buyers), the public lot ids, the rule
with its thresholds, and measures in percent or a step in rupees. Never a bid price, a farmer, a case id or a debt.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
from datetime import date
from itertools import combinations
from statistics import median
from typing import Any, Callable, Iterable

from sqlalchemy import inspect, text

from bele.levels.buyers import params as P
from bele.market import load_snapshot


class ResearchPrices:
    """Modal price per quintal for (crop, mandi, day): the research level if present, else the snapshot."""

    def __init__(self, engine=None) -> None:
        self.engine = engine
        self.level = bool(engine is not None and importlib.util.find_spec("bele.levels.research") is not None
                          and "price_obs" in inspect(engine).get_table_names())
        if self.level:  # the store exists but may not have been run yet on this database: then the snapshot answers
            with engine.connect() as c:
                self.level = c.execute(text("SELECT 1 FROM price_obs LIMIT 1")).first() is not None
        self._snap: dict[str, dict | None] = {}

    @property
    def source(self) -> str:
        return P.RESEARCH_SOURCE_LEVEL if self.level else P.RESEARCH_SOURCE_SNAPSHOT

    def price(self, crop: str, mandi: str, day: date | None = None) -> float | None:
        if self.level:
            with self.engine.connect() as c:
                r = c.execute(text("SELECT modal FROM price_obs WHERE crop = :c AND market = :m "
                                   "AND (:d IS NULL OR obs_date <= :d) ORDER BY obs_date DESC LIMIT 1"),
                              {"c": crop, "m": mandi, "d": day.isoformat() if day else None}).first()
            if r and r[0]:
                return float(r[0])
            return None
        if crop not in self._snap:
            self._snap[crop] = load_snapshot(crop)
        snap = self._snap[crop]
        if not snap:
            return None
        return next((float(m["modal_price_per_qtl"]) for m in snap["markets"] if m["market"] == mandi), None)


def closed_rounds(views: Iterable, public_id: Callable[[str], str]) -> list[dict]:
    """Every bid round that was ranked, with the live bid of each buyer at that moment (the case file's own rule:
    one live bid per buyer, a later one replaces his earlier; a stored-crop sale or a re-auction starts afresh)."""
    out, seen = [], set()
    for v in views:
        bids: dict[str, dict] = {}
        for e in v.events:
            t, d = e.type, e.data
            if t == "bids_invited" and (d.get("from_storage") or d.get("reauction")):
                bids = {}
            elif t == "bid_received":
                bids[d["buyer_id"]] = d
            elif t == "bid_withdrawn":
                bids = {b: x for b, x in bids.items() if x["bid_id"] != d.get("bid_id")}
            elif t == "ranked" and d.get("ranking") and v.lot:
                key = (v.case_id, tuple(sorted((b, x["bid_id"]) for b, x in bids.items())))
                if key in seen:
                    continue
                seen.add(key)
                out.append({"lot_id": public_id(v.case_id), "crop": v.lot.crop, "day": e.at.date(),
                            "bids": dict(bids), "top": d["ranking"][0]["buyer_id"]})
    return out


def _key(pattern: str, buyers: Iterable[str], lots: Iterable[str]) -> str:
    return hashlib.sha256(json.dumps([pattern, sorted(buyers), sorted(lots)]).encode()).hexdigest()[:32]


def _names(rounds: list[dict], names: dict[str, str]) -> dict[str, str]:
    out = dict(names)
    for r in rounds:
        for b, x in r["bids"].items():
            out.setdefault(b, x.get("buyer_name") or b)
    return out


def tight_band(rounds: list[dict], research: ResearchPrices, names: dict[str, str]) -> list[dict]:
    windows: list[tuple[dict, list[frozenset]]] = []  # each round with its tight under-research groups
    gaps: dict[tuple[str, str], float] = {}
    for r in rounds:
        under = []
        for b, x in r["bids"].items():
            ref = research.price(r["crop"], x["mandi"], r["day"])
            if not ref:
                continue
            g = (ref - float(x["price_per_qtl"])) / ref * 100
            gaps[(r["lot_id"], b)] = g
            if g >= P.RING_UNDER_PCT:
                under.append((g, b))
        under.sort()
        groups = []
        for i in range(len(under)):  # maximal windows of gaps within the band
            j = i
            while j + 1 < len(under) and under[j + 1][0] - under[i][0] <= P.RING_BAND_PCT:
                j += 1
            if j - i + 1 >= P.RING_MIN_GROUP:
                groups.append(frozenset(b for _g, b in under[i:j + 1]))
        windows.append((r, groups))

    def rounds_with(group: frozenset) -> list[dict]:
        return [r for r, gs in windows if any(group <= g for g in gs)]

    every = sorted({b for _r, gs in windows for g in gs for b in g})
    found: dict[frozenset, list[dict]] = {}
    for trio in combinations(every, P.RING_MIN_GROUP):
        g = frozenset(trio)
        if len(rounds_with(g)) < P.RING_MIN_LOTS:
            continue
        for b in every:  # grow it while it still holds on enough rounds
            if b not in g and len(rounds_with(g | {b})) >= P.RING_MIN_LOTS:
                g = g | {b}
        found.setdefault(g, rounds_with(g))
    groups = [g for g in found if not any(g < o for o in found)]  # only the largest groups
    nm = _names(rounds, names)
    flags = []
    for g in sorted(groups, key=sorted):
        rs = found[g]
        lots = [r["lot_id"] for r in rs]
        per = [[gaps[(r["lot_id"], b)] for b in g] for r in rs]
        flags.append({"flag_key": _key("tight_band_under_research", g, lots), "pattern": "tight_band_under_research",
                      "buyers": [{"buyer_id": b, "name": nm.get(b, b)} for b in sorted(g)], "lots": lots,
                      "rule": P.RING_RULES["tight_band_under_research"],
                      "evidence": {"rounds": len(rs), "group_size": len(g),
                                   "median_under_research_pct": round(median(x for row in per for x in row), 2),
                                   "widest_band_pct": round(max(max(row) - min(row) for row in per), 2),
                                   "research_source": research.source}})
    return flags


def fixed_step(rounds: list[dict], names: dict[str, str]) -> list[dict]:
    wins: dict[str, list[tuple[str, float]]] = {}
    for r in rounds:
        top = r["bids"].get(r["top"])
        others = [float(x["price_per_qtl"]) for b, x in r["bids"].items() if b != r["top"]]
        if top is None or not others:
            continue
        wins.setdefault(r["top"], []).append((r["lot_id"], round(float(top["price_per_qtl"]) - max(others), 2)))
    nm = _names(rounds, names)
    flags = []
    for b, ws in sorted(wins.items()):
        steps = [s for _l, s in ws]
        if len(ws) >= P.STEP_MIN_WINS and min(steps) > 0 and max(steps) - min(steps) <= P.STEP_TOLERANCE_RUPEES:
            lots = [lot for lot, _s in ws]
            flags.append({"flag_key": _key("fixed_step_winner", [b], lots), "pattern": "fixed_step_winner",
                          "buyers": [{"buyer_id": b, "name": nm.get(b, b)}], "lots": lots,
                          "rule": P.RING_RULES["fixed_step_winner"],
                          "evidence": {"rounds_topped": len(ws), "step_per_qtl_rupees": round(median(steps), 2)}})
    return flags


def shared_identity(identities: list[dict], refusals: list[dict], names: dict[str, str]) -> list[dict]:
    flags = []
    for r in refusals:
        flags.append({"flag_key": _key("shared_identity", [r["existing_buyer_id"]], [f"refusal-{r['id']}"]),
                      "pattern": "shared_identity",
                      "buyers": [{"buyer_id": r["existing_buyer_id"], "name": names.get(r["existing_buyer_id"],
                                                                                        r["existing_buyer_id"])}],
                      "lots": [], "rule": P.RING_RULES["shared_identity"],
                      "evidence": {"kind": "registration refused as a duplicate", "field": r["field"],
                                   "attempt_phone_last4": r["attempt_phone_last4"], "at": r["at"]}})
    by: dict[str, dict[str, dict]] = {}
    for row in identities:
        by.setdefault(row["buyer_id"], {})[row["field"]] = row
    for a, b in combinations(sorted(by), 2):
        fa, fb = by[a], by[b]
        if all(f in fa and f in fb and fa[f]["last4"] == fb[f]["last4"] and fa[f]["hash"] != fb[f]["hash"]
               for f in P.SHARED_LAST_FIELDS):
            flags.append({"flag_key": _key("shared_identity", [a, b], []), "pattern": "shared_identity",
                          "buyers": [{"buyer_id": x, "name": names.get(x, x)} for x in (a, b)], "lots": [],
                          "rule": P.RING_RULES["shared_identity"],
                          "evidence": {"kind": "bank account and licence end in the same 4 characters",
                                       "fields": list(P.SHARED_LAST_FIELDS)}})
    return flags


def detect(views: Iterable, public_id: Callable[[str], str], research: ResearchPrices, *, names: dict[str, str],
           identities: list[dict] | None = None, refusals: list[dict] | None = None) -> list[dict[str, Any]]:
    rounds = closed_rounds(views, public_id)
    return (tight_band(rounds, research, names) + fixed_step(rounds, names)
            + shared_identity(identities or [], refusals or [], names))
