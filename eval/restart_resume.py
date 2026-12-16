"""R-restart: kill the server mid-sale with SIGKILL and check the sale resumes where it was, then finishes.

Protocol, per kill point (each on its own fresh SQLite file): start the real server (eval/_server.py, BELE_DEMO=1),
drive one lot over HTTP with the stage keys: list (acres and harvest date), yes to sharing, the demo buyer's sealed bid
(money one day later), close the round, the farmer names that offer and confirms, the farmer books the demo harvest
machine and its owner accepts; then the buyer's money comes in and the demo transporter accepts the truck job; then
the lot is loaded and its slip drafted; then the farmer releases the payout and the owner marks the harvest done.
At the kill point every screen is read (the farmer's case view with its full event list, the Cafe's view, the
transporter's schedule, the machine owner's bookings, the buyer's won lots), the process is killed by its PID with
SIGKILL (no shutdown handler runs), started again on the same file, and every screen is read again and compared.
HELD when the state and the event list (seq, type, actor, time, data) are identical, the transporter's schedule and
the machine booking are the same, and the lot then finishes to paid with the harvest booking done.
Usage: python eval/restart_resume.py [--port 8157]
"""
from __future__ import annotations

import argparse
import json
import sys
import tempfile
import time
from datetime import date, datetime, timedelta
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _server

KILL_POINTS = ["awaiting_funds_harvest_accepted", "truck_accepted_by_transporter", "slip_awaiting_payout_ok"]


def H(k: str) -> dict:
    return {"authorization": f"Bearer {k}"}


def diff(a, b, path="") -> list[str]:
    if isinstance(a, dict) and isinstance(b, dict):
        out = []
        for k in sorted(set(a) | set(b)):
            out += diff(a.get(k, "<missing>"), b.get(k, "<missing>"), f"{path}.{k}")
        return out
    if isinstance(a, list) and isinstance(b, list):
        if len(a) != len(b):
            return [f"{path}: {len(a)} items vs {len(b)}"]
        return [d for i, (x, y) in enumerate(zip(a, b)) for d in diff(x, y, f"{path}[{i}]")]
    return [] if a == b else [f"{path}: {json.dumps(a, default=str)[:80]} -> {json.dumps(b, default=str)[:80]}"]


def one(kill_at: str, port: int, n: int, tmp_root: str | None = None) -> dict:
    if tmp_root:  # one reused folder (disk is tight), one database file per kill point
        tmp = Path(tmp_root)
        tmp.mkdir(parents=True, exist_ok=True)
        db = tmp / f"restart-{n}.db"
        for old in tmp.glob(f"restart-{n}.db*"):
            old.replace(tmp / f"previous-{old.name}")
    else:
        tmp = Path(tempfile.mkdtemp(prefix="bele-restart-"))
        db = tmp / "r.db"
    base = f"http://127.0.0.1:{port}"
    steps: list[dict] = []
    proc = _server.start(db, port)
    c = httpx.Client(base_url=base, timeout=60)

    def step(name: str, r=None) -> None:
        if r is not None:
            r.raise_for_status()
        steps.append({"step": name, "state": state()})

    s = c.post("/api/demo/session").json()
    op, demo, buyer, T, MK = (s[k] for k in ("operator_key", "demo_key", "buyer_key", "transporter_key", "machine_key"))
    phone = f"96000002{n:02d}"
    sms = c.post("/api/farmers/otp", json={"phone": phone}).json()["simulated_sms"]
    pk = c.post("/api/farmers/verify", json={"phone": phone, "code": sms.split("code is ")[1][:6],
                                             "name": "Restart Farmer"}).json()["person_key"]
    today = date.fromisoformat(c.get("/api/health").json()["now"][:10])
    harvest_day = (today + timedelta(days=2)).isoformat()
    v = c.post("/api/cases", headers={"x-bele-person": pk},
               json={"lot": {"crop": "maize", "quantity_qtl": 20, "home_mandi": "Davangere", "village_cluster": "Anagodu",
                             "acres": 5, "ready_date": harvest_day}}).json()
    cid, fk = v["case_id"], v["farmer_key"]

    def state() -> str:
        return c.get(f"/api/cases/{cid}", headers=H(fk)).json()["state"]

    step("listed")
    step("yes to sharing", c.post(f"/api/cases/{cid}/reply", json={"intent": "yes"}, headers=H(fk)))
    pid = next(x["lot_id"] for x in c.get("/api/buyer/nearby", headers=H(buyer)).json()["lots"])
    step("demo buyer's sealed bid", c.post(f"/api/buyer/lots/{pid}/bids", headers=H(buyer),
                                           json={"mandi": "Davangere", "price_per_qtl": 2213, "quantity_qtl": 20,
                                                 "payment_delay_days": 1, "pickup_by_buyer": False}))
    step("round closed", c.post("/api/demo/advance", json={"minutes": 400}, headers=H(demo)))
    if state() == "bidding":
        step("round closed (second move)", c.post("/api/demo/advance", json={"minutes": 400}, headers=H(demo)))
    opts = c.get(f"/api/cases/{cid}", headers=H(fk)).json()["pending"]["options"]
    n_opt = next(o["n"] for o in opts if o["buyer_name"] == "Shiva Agro Traders")
    step("farmer names the offer", c.post(f"/api/cases/{cid}/reply", json={"intent": "choose_option", "option": n_opt},
                                          headers=H(fk)))
    step("farmer confirms", c.post(f"/api/cases/{cid}/reply", json={"intent": "yes"}, headers=H(fk)))
    bk = c.post("/api/harvest/bookings", headers=H(fk),
                json={"lot": cid, "machine_id": "MDEMO001", "date": harvest_day, "acres": 5})
    step("farmer books the harvest machine", bk)
    booking = bk.json()["booking_id"]
    step("machine owner accepts", c.post(f"/api/machine/bookings/{booking}/accept", headers=H(MK)))

    def screens() -> dict:
        case = c.get(f"/api/cases/{cid}", headers=H(fk)).json()
        return {"state": case["state"],
                "events": [(e["seq"], e["type"], e["actor"], e["at"], e["data"]) for e in case["events"]],
                "farmer_view": case, "operator_view": c.get(f"/api/cases/{cid}", headers=H(op)).json(),
                "transporter_schedule": c.get("/api/transporter/schedule", headers=H(T)).json(),
                "machine_bookings": c.get("/api/machine/bookings", headers=H(MK)).json(),
                "buyer_won": c.get("/api/buyer/won", headers=H(buyer)).json(),
                "clock": c.get("/api/health").json()["demo_offset_min"]}

    def kill_and_restart() -> dict:
        nonlocal proc, c
        before = screens()
        code = _server.crash(proc)
        c.close()
        t0 = time.perf_counter()
        proc = _server.start(db, port)
        back_s = time.perf_counter() - t0
        c = httpx.Client(base_url=base, timeout=60)
        after = screens()
        parts = {k: diff(before[k], after[k]) for k in before}
        return {"killed_at": kill_at, "state_before": before["state"], "state_after": after["state"],
                "events_before": len(before["events"]), "events_after": len(after["events"]),
                "exit_code_after_sigkill": code, "seconds_to_answer_again": round(back_s, 2),
                "identical": {k: not d for k, d in parts.items()}, "differences": {k: d[:10] for k, d in parts.items() if d},
                "transporter_jobs_before": [(j.get("job_id"), j.get("status")) for j in before["transporter_schedule"]["jobs"]],
                "machine_bookings_before": [(b["booking_id"], b["status"]) for b in before["machine_bookings"]["bookings"]]}

    result = None
    try:
        if kill_at == KILL_POINTS[0]:
            result = kill_and_restart()
        step("buyer's money in, truck booked", c.post("/api/demo/advance", json={"minutes": 60 * 24 + 1}, headers=H(demo)))
        jobs = c.get("/api/transporter/jobs", headers=H(T)).json()["jobs"]
        job = next(j["job_id"] for j in jobs if j["pickup"]["village_cluster"] == "Anagodu")
        step("transporter accepts the job", c.post(f"/api/transporter/jobs/{job}/accept", headers=H(T)))
        if kill_at == KILL_POINTS[1]:
            result = kill_and_restart()
        step("loaded at the farm gate", c.post("/api/demo/advance", json={"minutes": 60 * 7}, headers=H(demo)))
        step("slip drafted", c.post("/api/demo/advance", json={"minutes": 720}, headers=H(demo)))
        if kill_at == KILL_POINTS[2]:
            result = kill_and_restart()
        step("farmer releases the payout", c.post(f"/api/cases/{cid}/reply", json={"intent": "yes"}, headers=H(fk)))
        step("machine owner marks the harvest done", c.post(f"/api/machine/bookings/{booking}/done", headers=H(MK)))
        final = c.get(f"/api/cases/{cid}", headers=H(fk)).json()
        sched = c.get("/api/transporter/schedule", headers=H(T)).json()["jobs"]
        result.update({"final_state": final["state"], "harvest_after": final.get("harvest", {}).get("status"),
                       "transporter_payout_seen": [j.get("payout") for j in sched],
                       "held": (result["state_before"] == result["state_after"] and all(result["identical"].values())
                                and final["state"] == "paid" and final.get("harvest", {}).get("status") == "done")})
    finally:
        c.close()
        _server.stop(proc)
    return {**result, "steps": steps}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8157)
    ap.add_argument("--tmp", default=None, help="reuse this folder for the databases instead of new temp dirs")
    a = ap.parse_args()
    runs = [one(k, a.port, i, a.tmp) for i, k in enumerate(KILL_POINTS)]
    res = {"protocol": __doc__.strip(), "kill_points": len(runs), "held": sum(r["held"] for r in runs), "runs": runs}
    out = Path("evidence") / f"R-restart_{datetime.now():%Y%m%d-%H%M%S}.json"
    out.write_text(json.dumps(res, indent=2, default=str))
    for r in runs:
        print(r["killed_at"], r["state_before"], "->", r["state_after"], r["events_before"], r["events_after"],
              r["identical"], r.get("final_state"), r.get("harvest_after"), "held" if r["held"] else "NOT HELD",
              r["differences"])
    print("saved", out)


if __name__ == "__main__":
    main()
