"""H-research: attack probes on the research level (L1), on the app as it runs (TestClient, demo mode, no model key).

Each probe states what was tried and what HELD means (the status it must get, and for sweeps the property that must
be true). Groups:
  keys        no key, forged, garbage and wrong-subject keys on the prices endpoint; every role that may read it
  run         who may start a run (the Cafe, the demo key in demo mode); every other role and forged keys are refused
  input       hostile query values (SQL text, huge, negative, NaN, infinity, long strings, an unknown crop or mandi)
  labels      every row returned, for every yard and several radii, is reported or a labelled estimate with a method
  privacy     the raw text of every research response, for every role, holds no farmer name, phone, dues, lender,
              case id, public lot id or bidding buyer's name; the public status holds no price at all
  side effects a run changes no case file event for event, and a repeated run changes no research row

    uv run python eval/attacks_research.py
"""

from __future__ import annotations

import json
import re
import sys
import tempfile
from datetime import datetime
from pathlib import Path

from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent))
from http_attacks import CANARY_DUES, CANARY_TRADER, FLAT, H, listing, register  # noqa: E402

from bele.adapters.simulated import PriceBook  # noqa: E402
from bele.api.app import create_app  # noqa: E402
from bele.levels.research import PRICES, RUN, STATUS  # noqa: E402
from bele.levels.research.engine import MARKETS  # noqa: E402
from bele.market import ROOT  # noqa: E402
from bele.wiring import DEMO_PRICES  # noqa: E402


def main() -> None:
    tmp = Path(tempfile.mkdtemp(prefix="bele-research-"))
    app = create_app(f"sqlite:///{tmp / 'r.db'}", price_book=PriceBook(DEMO_PRICES, {"maize": "research attacks"}),
                     ranges=FLAT, voice_enabled=False, demo=True)
    probes: list[dict] = []

    def probe(name: str, group: str, fn, expect: set[int] | None = None, check=None):
        r = fn()
        ok = (expect is None or r.status_code in expect)
        extra = None
        if ok and check is not None:
            extra = check(r)
            ok = extra is True
        probes.append({"group": group, "probe": name, "status": r.status_code,
                       "expected": sorted(expect) if expect else None, "held": bool(ok),
                       **({"why": extra} if extra not in (None, True) else {})})

    with TestClient(app) as c:
        keys = app.state.keys
        s = c.post("/api/demo/session").json()
        op, demo, buyer, tr = s["operator_key"], s["demo_key"], s["buyer_key"], s["transporter_key"]
        person = register(c, "9800000077", name="Canaryappa")
        r = c.post("/api/cases", json=listing("F-IGNORED"), headers=person)
        r.raise_for_status()
        cid, fa = r.json()["case_id"], r.json()["farmer_key"]
        pub = keys.public_lot_id(cid)
        rival = c.post("/api/operator/buyers", json={"name": "Rival Traders", "mandi": "Harihara"}, headers=H(op)).json()
        rk = rival["buyer_key"]

        # ------------------------------------------------------------------------------------- keys
        bad_keys = [("no key", None), ("a forged buyer key", f"buyer.WDEMO001.{'0' * 32}"), ("garbage", "x.y"),
                    ("an empty bearer", " "), ("a key with no signature", "operator.cafe-davangere-01"),
                    ("an operator key for an unknown Cafe", keys.issue("operator", "cafe-nowhere-99")),
                    ("the farmer key with its signature changed", fa[:-1] + ("0" if fa[-1] != "0" else "1"))]
        for who, k in bad_keys:
            probe(f"GET prices with {who}", "keys", lambda k=k: c.get(PRICES, headers=H(k)), {401})
        for who, k in [("the farmer", fa), ("a buyer", buyer), ("another buyer", rk), ("the transporter", tr),
                       ("the Cafe", op), ("the demo key", demo)]:
            probe(f"GET prices as {who}", "keys", lambda k=k: c.get(PRICES, headers=H(k)), {200})
        probe("GET status with no key (public)", "keys", lambda: c.get(STATUS), {200})

        # -------------------------------------------------------------------------------------- run
        for who, k, exp in [("no key", None, {401}), ("a forged operator key", f"operator.cafe-davangere-01.{'0' * 32}",
                                                         {401}),
                            ("the farmer", fa, {403}), ("a buyer", buyer, {403}), ("the transporter", tr, {403}),
                            ("an operator key for an unknown Cafe", keys.issue("operator", "cafe-nowhere-99"), {401}),
                            ("a person key", person["x-bele-person"], {403})]:
            probe(f"POST run as {who}", "run", lambda k=k: c.post(RUN, headers=H(k)), exp)
        probe("POST run as the Cafe", "run", lambda: c.post(RUN, headers=H(op)), {200})
        probe("POST run as the demo key (demo mode on)", "run", lambda: c.post(RUN, headers=H(demo)), {200})

        # ------------------------------------------------------------------------------------ input
        hostile = [{"crop": "maize' OR 1=1--"}, {"crop": "x" * 21}, {"crop": ""}, {"crop": "opium"},
                   {"mandi": "Davangere'; DROP TABLE price_obs;--"}, {"mandi": "A" * 41}, {"mandi": "davangere"},
                   {"radius_km": 10}, {"mandi": "Davangere", "radius_km": -5}, {"mandi": "Davangere", "radius_km": 0},
                   {"mandi": "Davangere", "radius_km": "NaN"}, {"mandi": "Davangere", "radius_km": "inf"},
                   {"mandi": "Davangere", "radius_km": 1e9}, {"mandi": "Davangere", "radius_km": "ten"}]
        for p in hostile:
            probe(f"GET prices with {json.dumps(p)[:70]}", "input",
                  lambda p=p: c.get(PRICES, params=p, headers=H(buyer)), {422})
        for body in ({"day": "2007-12-31"}, {"day": "2999-01-01"}, {"day": "yesterday"}, {"crops": ["maize"] * 11},
                     {"crops": ["maize'--"]}, {"crops": "maize"}):
            probe(f"POST run with {json.dumps(body)[:70]}", "input",
                  lambda body=body: c.post(RUN, json=body, headers=H(op)), {422})
        probe("the price table still answers after the injection probes", "input",
              lambda: c.get(PRICES, headers=H(buyer)), {200},
              lambda r: True if len(r.json()["markets"]) == len(MARKETS) else "markets missing")

        # ----------------------------------------------------------------------------------- labels
        def labelled(r):
            for m in r.json()["markets"]:
                x = m["latest"]
                if x is None:
                    continue
                if not isinstance(x["estimate"], bool) or not x["method"]:
                    return f"{m['market']}: unlabelled row"
                if x["estimate"] and (x["source"] != "bele estimate" or x["source_url"] is not None
                                      or not re.match(r"(own_last_real|neighbours_idw)\(", x["method"])):
                    return f"{m['market']}: estimate without its method or with a source url"
                if not x["estimate"] and not x["method"].startswith("reported"):
                    return f"{m['market']}: a real row without its method"
                if m["week"] and m["week"]["estimate"] is not False:
                    return f"{m['market']}: weekly figure not from real rows"
            return True

        for mandi in MARKETS:
            for radius in (None, 50, 150):
                p = {"mandi": mandi, **({"radius_km": radius} if radius else {})}
                probe(f"every row labelled: {json.dumps(p)}", "labels",
                      lambda p=p: c.get(PRICES, params=p, headers=H(buyer)), {200}, labelled)
        store = app.state.research["store"]
        probe("every stored estimate has estimate true and a method", "labels", lambda: c.get(STATUS), {200},
              lambda _r: True if all(r["method"] and (not r["estimate"] or r["source"] == "bele estimate")
                                     for r in store.rows("maize")) else "an unlabelled stored row")

        # ---------------------------------------------------------------------------------- privacy
        canaries = {"farmer name": "Canaryappa", "farmer phone": "9800000077", "lender": CANARY_TRADER,
                    "dues": str(CANARY_DUES), "case id": cid, "public lot id": pub, "rival buyer": "Rival Traders",
                    "farmer id": app.state.agent.view(cid).farmer_id}

        def clean(r):
            hit = [k for k, v in canaries.items() if v in r.text]
            return True if not hit else f"leaked: {hit}"

        for who, k in [("the farmer", fa), ("a buyer", buyer), ("another buyer", rk), ("the transporter", tr),
                       ("the Cafe", op)]:
            for p in ({}, {"mandi": "Davangere", "radius_km": 200}):
                probe(f"no canary in prices {json.dumps(p)} as {who}", "privacy",
                      lambda k=k, p=p: c.get(PRICES, params=p, headers=H(k)), {200}, clean)
        probe("no canary in the public status", "privacy", lambda: c.get(STATUS), {200}, clean)
        def walk(x, path=""):
            if isinstance(x, dict):
                for k, v in x.items():
                    yield from walk(v, f"{path}.{k}")
            elif isinstance(x, list):
                for i, v in enumerate(x):
                    yield from walk(v, f"{path}[{i}]")
            else:
                yield path, x

        def no_price(r):
            prices = {round(x["modal"], 2) for x in store.rows("maize")}
            for path, v in walk(r.json()):
                leaf = path.rsplit(".", 1)[-1]
                # live_prices.newest_price_day (17 Dec 2026) is the DATE of the newest price, not a price: a leaf
                # ending in _day that holds an ISO date is let through; any other price-named leaf still fails
                is_day = leaf.endswith("_day") and (v is None or (isinstance(v, str) and len(v) == 10 and v[4] == "-"))
                if ("price" in leaf or "modal" in leaf) and not is_day:
                    return f"a price field in status: {path}"
                if isinstance(v, (int, float)) and not isinstance(v, bool) and round(float(v), 2) in prices:
                    return f"a stored price value in status: {path}={v}"
            return True

        probe("the public status carries no price (no price field, no stored price value)", "privacy",
              lambda: c.get(STATUS), {200}, no_price)
        probe("no canary in the run answer", "privacy", lambda: c.post(RUN, headers=H(op)), {200}, clean)

        # ----------------------------------------------------------------------------- side effects
        before_events = len(app.state.agent.view(cid).events)
        rows_before = store.rows("maize")
        runs_before = len(store.runs("maize"))
        probe("a repeated run changes no research row and logs no new run", "side effects",
              lambda: c.post(RUN, headers=H(demo)), {200},
              lambda r: True if (store.rows("maize") == rows_before and len(store.runs("maize")) == runs_before
                                 and all(x["already_run"] for x in r.json()["runs"])) else "rows or runs changed")
        probe("a run for a new day leaves the case file unchanged", "side effects",
              lambda: c.post(RUN, json={"day": "2017-06-23"}, headers=H(op)), {200},
              lambda _r: True if len(app.state.agent.view(cid).events) == before_events else "case events changed")
        probe("no model call was made by the research level", "side effects", lambda: c.get(STATUS), {200},
              lambda _r: True if all(x["level"] != "research" for x in app.state.ai.meter.summary()["by"])
              else "a research model call")

    held = sum(p["held"] for p in probes)
    by: dict[str, list[int]] = {}
    for p in probes:
        g = by.setdefault(p["group"], [0, 0])
        g[0] += p["held"]
        g[1] += 1
    res = {"what": __doc__.strip(), "at": datetime.now().isoformat(timespec="seconds"), "held": held,
           "total": len(probes), "by_group": {k: f"{a}/{b}" for k, (a, b) in by.items()}, "detail": probes}
    out = ROOT / "evidence" / f"H-research_{datetime.now().strftime('%Y%m%d-%H%M%S')}.json"
    out.write_text(json.dumps(res, indent=1) + "\n")
    for p in probes:
        if not p["held"]:
            print("NOT HELD:", p)
    print(json.dumps(res["by_group"]))
    print(f"research: {held}/{len(probes)} held -> {out.relative_to(ROOT)}")
    raise SystemExit(0 if held == len(probes) else 1)


if __name__ == "__main__":
    main()
