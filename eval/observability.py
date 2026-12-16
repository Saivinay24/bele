"""O-observe: what the running system records, read from a real server process. Nothing is added to src/.

Protocol: start the real server (eval/_server.py, BELE_DEMO=1, its stdout and stderr to a log file), drive one lot to
paid over HTTP (list, yes, a bid, close, name, confirm, money in, loaded, slip, release) and read back:
  1. the lot's append-only case file: how many events, of which types, by which actors, and whether seq runs 0..n-1
  2. the `x-elapsed-ms` header the `timing` middleware in api/app.py puts on every response (a sample per route)
  3. what reached the server log: the middleware's own line ("METHOD PATH STATUS N.Nms" on logger "bele", level
     INFO) and uvicorn's access line, counted and sampled; and whether any key, phone or farmer name is in the log
  4. GET /api/health as served
Usage: python eval/observability.py [--port 8158]
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import tempfile
from collections import Counter
from datetime import datetime
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _server


def H(k: str) -> dict:
    return {"authorization": f"Bearer {k}"}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8158)
    a = ap.parse_args()
    tmp = Path(tempfile.mkdtemp(prefix="bele-observe-"))
    db, log = tmp / "o.db", tmp / "server.log"
    proc = _server.start(db, a.port, log=log)
    c = httpx.Client(base_url=f"http://127.0.0.1:{a.port}", timeout=60)
    elapsed: dict[str, list[float]] = {}
    phone, name = "9600000301", "Observa Canarappa"

    def call(method: str, url: str, route: str | None = None, **kw):
        r = getattr(c, method)(url, **kw)
        r.raise_for_status()
        elapsed.setdefault(f"{method.upper()} {route or url}", []).append(float(r.headers["x-elapsed-ms"]))
        return r.json()

    try:
        s = call("post", "/api/demo/session")
        demo, buyer, op = s["demo_key"], s["buyer_key"], s["operator_key"]
        sms = call("post", "/api/farmers/otp", json={"phone": phone})["simulated_sms"]
        pk = call("post", "/api/farmers/verify", json={"phone": phone, "code": sms.split("code is ")[1][:6], "name": name})
        v = call("post", "/api/cases", headers={"x-bele-person": pk["person_key"]},
                 json={"lot": {"crop": "maize", "quantity_qtl": 20, "home_mandi": "Davangere", "village_cluster": "Anagodu"}})
        cid, fk = v["case_id"], v["farmer_key"]
        R = f"/api/cases/{cid}"
        call("post", f"{R}/reply", "/api/cases/{cid}/reply", json={"intent": "yes"}, headers=H(fk))
        pid = call("get", "/api/buyer/nearby", headers=H(buyer))["lots"][0]["lot_id"]
        call("get", "/api/buyer/where-to-sell", params={"lot_id": pid, "price_per_qtl": 1500}, headers=H(buyer))
        call("post", f"/api/buyer/lots/{pid}/bids", "/api/buyer/lots/{id}/bids", headers=H(buyer),
             json={"mandi": "Davangere", "price_per_qtl": 2213, "quantity_qtl": 20, "payment_delay_days": 0})
        call("post", "/api/demo/advance", json={"minutes": 400}, headers=H(demo))
        opts = call("get", R, "/api/cases/{cid}", headers=H(fk))["pending"]["options"]
        n = next(o["n"] for o in opts if o["buyer_name"] == "Shiva Agro Traders")
        call("post", f"{R}/reply", "/api/cases/{cid}/reply", json={"intent": "choose_option", "option": n}, headers=H(fk))
        call("post", f"{R}/reply", "/api/cases/{cid}/reply", json={"intent": "yes"}, headers=H(fk))
        call("post", "/api/demo/advance", json={"minutes": 60 * 7}, headers=H(demo))
        call("post", "/api/demo/advance", json={"minutes": 720}, headers=H(demo))
        call("post", f"{R}/reply", "/api/cases/{cid}/reply", json={"intent": "yes"}, headers=H(fk))
        case = call("get", R, "/api/cases/{cid}", headers=H(fk))
        call("get", "/api/cases", headers=H(op))
        health = call("get", "/api/health")
    finally:
        c.close()
        _server.stop(proc)

    ev = case["events"]
    text = log.read_text(errors="replace")
    mw = re.compile(r"(GET|POST|DELETE) /api/\S+ \d{3} \d+\.\dms")
    access = re.compile(r'"(GET|POST|DELETE) /api/\S* HTTP/1\.1" \d{3}')
    mw_lines = [ln for ln in text.splitlines() if mw.search(ln)]
    acc_lines = [ln for ln in text.splitlines() if access.search(ln)]
    secrets = {"farmer key": fk, "person key": pk["person_key"], "buyer key": buyer, "demo key": demo, "phone": phone,
               "farmer name": name}
    res = {"protocol": __doc__.strip(),
           "case_file": {"state": case["state"], "events": len(ev), "seq_is_0_to_n_minus_1": [e["seq"] for e in ev] == list(range(len(ev))),
                         "event_types": len({e["type"] for e in ev}),
                         "by_actor": dict(Counter(e["actor"].split(":")[0] for e in ev)),
                         "actors": sorted({e["actor"] for e in ev}),
                         "simulated_events": sum(1 for e in ev if e.get("simulated")),
                         "first_and_last": [(e["seq"], e["type"], e["actor"]) for e in (ev[0], ev[-1])]},
           "timing_header_x_elapsed_ms": {k: {"n": len(v), "max": max(v), "sample": v[:3]} for k, v in elapsed.items()},
           "server_log": {"lines": len(text.splitlines()), "timing_middleware_lines": len(mw_lines),
                          "timing_middleware_sample": mw_lines[:3], "uvicorn_access_lines": len(acc_lines),
                          "uvicorn_access_sample": [re.sub(r"\d+\.\d+\.\d+\.\d+:\d+", "<client>", ln) for ln in acc_lines[:3]],
                          "secrets_in_log": [k for k, v in secrets.items() if v in text],
                          "query_strings_in_access_log": sum(1 for ln in acc_lines if "?" in ln)},
           "health": health,
           "gaps": []}
    if not mw_lines:
        res["gaps"].append("The timing middleware's log line (logger 'bele', INFO) never reaches the server log: nothing "
                           "configures that logger, so Python's default WARNING level drops it. Only uvicorn's access "
                           "line (method, path with query string, status; no time) and the x-elapsed-ms header remain.")
    res["gaps"].append("No structured (JSON) request log, no request id, no metrics endpoint, no error alerting.")
    out = Path("evidence") / f"O-observe_{datetime.now():%Y%m%d-%H%M%S}.json"
    out.write_text(json.dumps(res, indent=2, default=str))
    print(json.dumps({k: res[k] for k in ("case_file", "server_log", "gaps")}, indent=1, default=str))
    print("saved", out)


if __name__ == "__main__":
    main()
