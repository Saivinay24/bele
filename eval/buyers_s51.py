"""R-buyers: scenario S51 (buyers in one taluk agree to bid Rs 30 under the yard rate) against the ring detector, and
how often the detector flags ORDINARY simulated rounds (its false-flag rate on this simulator).

Setup: the real agent, deterministic ids, a fixed clock, the same simulated adapters as the harness, fixed price
ranges (no model), and a price book equal to the committed Agmarknet snapshot (bele/market.py), so the simulated
buyers anchor on the same yard rate the detector reads as the research price (as in the live app with data present).
No HTTP, no key, no network. The detector is levels/buyers/rings.py with the thresholds in levels/buyers/params.py.

S51: 4 lots near Davangere. On each, the same four simulated buyers (B01, B02, B03, B08) bid their own yard's
research price minus Rs 30. The other simulated buyers bid as they always do.
Ordinary rounds: N lots (default 100) with no ring, seeds 2026 onward; every flag raised on them is a false flag.

A flag is a row for a human at the JanAI Cafe. It never blocks a bid; this script checks that each round still
ranked the same buyers it received.

Usage: uv run python eval/buyers_s51.py [--ordinary 100]   (writes evidence/R-buyers_<YYYYMMDD-HHMM>.json)
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from datetime import datetime
from pathlib import Path

from bele.adapters.simulated import BUYERS, FailurePlan, PriceBook
from bele.agent.case import Lot
from bele.agent.orchestrator import Clock
from bele.domain.approvals import Gate
from bele.domain.decision import PriceRange
from bele.forecast.service import FixedRanges
from bele.geo import farm_to_mandi_km
from bele.lang import get as get_lang
from bele.levels.buyers import params as P
from bele.levels.buyers import rings as R
from bele.market import load_snapshot
from bele.wiring import DEMO_PRICES, build_agent

ROOT = Path(__file__).resolve().parents[1]
FLAT = FixedRanges({("maize", "Davangere"): [PriceRange(28, 1400, 1550, 1700, 0.81),
                                             PriceRange(56, 1380, 1560, 1750, 0.83)]})
SNAP = {m["market"]: m["modal_price_per_qtl"] for m in load_snapshot("maize")["markets"]}
PB = PriceBook({"maize": dict(SNAP)}, {"maize": "committed Agmarknet snapshot"}).merged(PriceBook(DEMO_PRICES, {}))
RING = ("B01", "B02", "B03", "B08")
UNDER = 30.0
YES = get_lang("kn").tap_words["yes"]


def agent(seed: int):
    db = Path(tempfile.mkdtemp(prefix="bele-r51-")) / "r.db"
    return build_agent(f"sqlite:///{db}", seed, FailurePlan(), PB, FLAT, Clock(), deterministic_ids=True)


def one_lot(a, fid: str, ring: bool) -> str:
    cid = a.new_case(fid, Lot(crop="maize", quantity_qtl=20, home_mandi="Davangere", village_cluster="Mayakonda"), None)
    a.approve(cid, Gate.SHARE_LOT, None, "farmer", "voice", YES)
    v = a.run(cid)
    if ring:
        for b in (x for x in BUYERS if x.buyer_id in RING):
            bid = {"bid_id": f"{cid}-ring-{b.buyer_id}", "buyer_id": b.buyer_id, "buyer_name": b.name,
                   "buyer_kind": b.kind, "mandi": b.mandi, "price_per_qtl": SNAP[b.mandi] - UNDER, "quantity_qtl": 20.0,
                   "distance_km": round(farm_to_mandi_km("Davangere", b.mandi), 1),
                   "payment_delay_days": b.payment_delay_days, "pickup_by_buyer": b.pickup, "firm": True}
            v = a._emit(v, ("bid_received", f"buyer:{b.buyer_id}", bid, True))
    for _ in range(2):  # close the round (a thin one widens once)
        a.clock.advance(300)
        v = a.run(cid)
    return cid


def ranked_as_received(a, cid: str) -> bool:
    v = a.view(cid)
    return bool(v.ranking) and {r["buyer_id"] for r in v.ranking} <= {b["buyer_id"] for b in v.bids}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--ordinary", type=int, default=100)
    args = ap.parse_args()
    research = R.ResearchPrices()  # no engine: the committed snapshot, as the app uses when L1 is not installed

    a = agent(2026)
    ring_cids = [one_lot(a, f"F-ring-{i}", ring=True) for i in range(4)]
    flags = R.detect([a.view(c) for c in ring_cids], lambda c: c, research, names={})
    band = [f for f in flags if f["pattern"] == "tight_band_under_research"]
    s51 = {"lots": len(ring_cids), "ring": list(RING), "under_rupees": UNDER,
           "raised": bool(band) and set(RING) <= {b["buyer_id"] for b in band[0]["buyers"]},
           "flags": flags, "rounds_still_ranked": all(ranked_as_received(a, c) for c in ring_cids)}

    ordinary_flags, lots = [], 0
    per_agent = 20
    for k in range((args.ordinary + per_agent - 1) // per_agent):
        b = agent(2026 + k)
        cids = [one_lot(b, f"F-{k}-{i}", ring=False) for i in range(min(per_agent, args.ordinary - lots))]
        lots += len(cids)
        ordinary_flags += R.detect([b.view(c) for c in cids], lambda c: c, research, names={})
    by_pattern: dict[str, int] = {}
    for f in ordinary_flags:
        by_pattern[f["pattern"]] = by_pattern.get(f["pattern"], 0) + 1

    out = {"protocol": __doc__.strip(), "thresholds": {k: getattr(P, k) for k in (
               "RING_UNDER_PCT", "RING_BAND_PCT", "RING_MIN_GROUP", "RING_MIN_LOTS", "STEP_MIN_WINS",
               "STEP_TOLERANCE_RUPEES")},
           "research_source": research.source, "s51": s51,
           "ordinary": {"lots": lots, "lots_per_database": per_agent, "flags": len(ordinary_flags),
                        "by_pattern": by_pattern, "detail": ordinary_flags},
           "run_at": datetime.now().isoformat(timespec="seconds")}
    path = ROOT / "evidence" / f"R-buyers_{datetime.now().strftime('%Y%m%d-%H%M')}.json"
    path.write_text(json.dumps(out, indent=2, default=str))
    print(f"S51 raised as a flag: {s51['raised']} ({len(band)} band flag(s); rounds still ranked: "
          f"{s51['rounds_still_ranked']})")
    print(f"ordinary rounds: {lots} lots, {len(ordinary_flags)} flag(s) {by_pattern}")
    print(f"wrote {path.relative_to(ROOT)}")
    sys.exit(0 if s51["raised"] and s51["rounds_still_ranked"] else 1)


if __name__ == "__main__":
    main()
