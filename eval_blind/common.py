"""Shared helpers for the blind eval. Black-box only: talks to the HTTP API."""
import json
import os
import pathlib
import sys
import time

import httpx

BASE = os.environ.get("BELE_URL", "http://127.0.0.1:8123")
HERE = pathlib.Path(__file__).parent
RAW = HERE / "raw"
RAW.mkdir(exist_ok=True)
APP_ROOT = HERE.parent

c = httpx.Client(base_url=BASE, timeout=60)

RESULTS = []


def check(name, ok, detail=""):
    RESULTS.append({"check": name, "pass": bool(ok), "detail": detail})
    print(("PASS " if ok else "FAIL ") + name + (f"  :: {detail}" if detail else ""))
    return ok


def dump(test_name):
    out = RAW / f"{test_name}.json"
    out.write_text(json.dumps(RESULTS, indent=1, ensure_ascii=False, default=str))
    n_fail = sum(1 for r in RESULTS if not r["pass"])
    print(f"\n{test_name}: {len(RESULTS) - n_fail}/{len(RESULTS)} pass -> {out}")
    return n_fail


def new_case(farmer_id="blind-f", crop="maize", qty=20, dues=True, principal=30000, extra=None, lot_extra=None, reserve=None):
    body = {
        "farmer_id": farmer_id,
        "lot": {"crop": crop, "quantity_qtl": qty, "home_mandi": "Davangere", "village_cluster": "Mayakonda"},
    }
    if reserve is not None:
        body["lot"]["reserve_price_per_qtl"] = reserve
    if dues:
        body["dues"] = {"trader_id": "T01", "trader_name": "Manjunath", "principal_rupees": principal, "days_outstanding": 90}
    if extra:
        body.update(extra)
    if lot_extra:
        body["lot"].update(lot_extra)
    r = c.post("/api/cases", json=body)
    return r


def get(cid):
    return c.get(f"/api/cases/{cid}").json()


def reply(cid, intent, option=None, utterance=""):
    body = {"intent": intent}
    if option is not None:
        body["option"] = option
    if utterance:
        body["utterance"] = utterance
    return c.post(f"/api/cases/{cid}/reply", json=body)


def advance(minutes):
    return c.post("/api/demo/advance", json={"minutes": minutes})


def drive(cid, max_steps=40, choose_option=0, prefer="sell", log=None):
    """Drive a case to a terminal state by answering every pending gate yes.
    prefer: 'sell' or 'store' when the pending gate offers a choice."""
    trace = []
    for _ in range(max_steps):
        st = get(cid)
        trace.append({"state": st.get("state"), "pending": st.get("pending"), "msg": st.get("last_message_en")})
        if st.get("terminal"):
            return st, trace
        p = st.get("pending")
        if p is None:
            advance(60 * 6)
            continue
        kind = p.get("kind")
        gates = p.get("gates") or []
        if "cosign" in json.dumps(p).lower() or kind == "operator_cosign":
            c.post(f"/api/cases/{cid}/operator/cosign", json={})
        if kind == "choose" or "choose" in json.dumps(p):
            r = reply(cid, "choose", option=choose_option)
            if r.status_code >= 400:
                r = reply(cid, "yes", option=choose_option)
        elif kind in ("sell_or_store", "store_offer") or "store" in json.dumps(p):
            r = reply(cid, "store" if prefer == "store" else "sell")
            if r.status_code >= 400:
                r = reply(cid, "yes" if prefer == "store" else "no")
        else:
            r = reply(cid, "yes")
        trace.append({"reply": r.status_code, "body": r.text[:300]})
        if r.status_code >= 400:
            advance(60 * 6)
    return get(cid), trace
