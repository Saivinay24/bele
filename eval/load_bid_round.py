"""P-load: the bid round under load, on one laptop. A measurement of this machine on SQLite, not of a deployment.

Protocol, per run (N lots): start the real server (eval/_server.py: one uvicorn process, one worker, a fresh SQLite
file, BELE_DEMO=1, real Agmarknet price book and Chronos-2 ranges). One warm-up lot is listed and closed first so the
forecast model load is not inside the measured close. The Cafe registers M buyers across the cluster mandis; N farmers
register by one-time code, list a 20 quintal maize lot with no dues and say yes to sharing, so all N lots are open
for bids at once. Then the storm: M client threads, one per buyer, each place one sealed bid on every lot in its own
random order and a second (replacing) bid on a random fifth of them, while R reader threads call GET
/api/buyer/nearby and GET /api/buyer/where-to-sell with random buyers and lots until the bidders finish. Then the demo
clock is moved past the round and every lot is closed and ranked in that one call (it is timed).

After the server is stopped, the same database is opened in process and every case file is checked:
  C1 one live bid per registered buyer per lot, at the price of his last 200-answered bid on it
  C2 no bid lost or added: per (lot, buyer), bid_received events by that buyer = his 200-answered bids
  C3 every lot was ranked, and its ranking is reproduced from its own bids by domain.ranking.rank_bids (same order,
     same take-home per quintal to the paisa)
  C4 no case file corrupted: event seq is 0..n-1 with no gap or repeat, and folding the events twice gives the same
     case (model_dump equal)
Usage: python eval/load_bid_round.py [--lots 50 200] [--buyers 20] [--readers 4] [--port 8156]
"""
from __future__ import annotations

import argparse
import json
import os
import platform
import random
import sqlite3
import statistics
import sys
import tempfile
import threading
import time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _server

CLUSTER = ["Davangere", "Harihara", "Honnali", "Channagiri", "Shimoga", "H.B. Halli", "Harappana Halli"]


def q(xs: list[float], p: float) -> float | None:
    if not xs:
        return None
    xs = sorted(xs)
    return round(xs[min(len(xs) - 1, round(p * (len(xs) - 1)))], 1)


def summary(xs: list[float]) -> dict:
    return {"n": len(xs), "p50": q(xs, 0.5), "p95": q(xs, 0.95), "p99": q(xs, 0.99),
            "max": round(max(xs), 1) if xs else None, "mean": round(statistics.mean(xs), 1) if xs else None}


def run(n_lots: int, n_buyers: int, n_readers: int, port: int, seed: int, tmp_root: str | None = None) -> dict:
    from bele.geo import MANDIS

    mandis = [m for m in CLUSTER if m in MANDIS] or list(MANDIS)[:7]
    if tmp_root:  # one reused folder (disk is tight): the database of an earlier run there is moved aside, not kept
        tmp = Path(tmp_root)
        tmp.mkdir(parents=True, exist_ok=True)
        for old in tmp.glob(f"load-{n_lots}.db*"):
            old.replace(tmp / f"previous-{old.name}")
        db = tmp / f"load-{n_lots}.db"
    else:
        tmp = Path(tempfile.mkdtemp(prefix=f"bele-load-{n_lots}-"))
        db = tmp / "load.db"
    base = f"http://127.0.0.1:{port}"
    t_boot = time.perf_counter()
    proc = _server.start(db, port)
    boot_s = time.perf_counter() - t_boot
    c = httpx.Client(base_url=base, timeout=120, limits=httpx.Limits(max_connections=200))
    try:
        s = c.post("/api/demo/session").json()
        op, demo = {"authorization": f"Bearer {s['operator_key']}"}, {"authorization": f"Bearer {s['demo_key']}"}

        def farmer_lot(i: int) -> tuple[str, dict]:
            phone = f"7{i:09d}"
            sms = c.post("/api/farmers/otp", json={"phone": phone}).json()["simulated_sms"]
            pk = c.post("/api/farmers/verify", json={"phone": phone, "code": sms.split("code is ")[1][:6],
                                                     "name": f"Load Farmer {i}"}).json()["person_key"]
            v = c.post("/api/cases", headers={"x-bele-person": pk},
                       json={"lot": {"crop": "maize", "quantity_qtl": 20, "home_mandi": mandis[i % len(mandis)],
                                     "village_cluster": f"Village {i % 37}"}}).json()
            k = {"authorization": f"Bearer {v['farmer_key']}"}
            c.post(f"/api/cases/{v['case_id']}/reply", json={"intent": "yes"}, headers=k).raise_for_status()
            return v["case_id"], k

        # warm-up: one lot through a close, so the model load is not inside the measured close
        t0 = time.perf_counter()
        farmer_lot(999_999)
        c.post("/api/demo/advance", json={"minutes": 400}, headers=demo).raise_for_status()
        warm_s = time.perf_counter() - t0

        buyers = []
        for j in range(n_buyers):
            r = c.post("/api/operator/buyers", headers=op,
                       json={"name": f"Load Buyer {j:02d}", "mandi": mandis[j % len(mandis)]}).json()
            buyers.append((r["buyer_id"], {"authorization": f"Bearer {r['buyer_key']}"}, mandis[j % len(mandis)]))
        t0 = time.perf_counter()
        with ThreadPoolExecutor(8) as ex:
            lots = list(ex.map(farmer_lot, range(n_lots)))
        setup_s = time.perf_counter() - t0
        cases = [cid for cid, _k in lots]
        open_ids = {x["lot_id"] for x in c.get("/api/buyer/lots", headers=buyers[0][1]).json()}
        pids = sorted(open_ids)
        assert len(pids) == n_lots, f"{len(pids)} lots open for bids, expected {n_lots}"

        lat: dict[str, list[float]] = defaultdict(list)
        status: Counter = Counter()
        ok_bids: dict[tuple[str, str], list[float]] = defaultdict(list)  # (public lot id, buyer id) -> 200 prices
        lock = threading.Lock()
        done = threading.Event()
        start = threading.Barrier(n_buyers + n_readers + 1)

        def timed(name: str, fn):
            t = time.perf_counter()
            r = fn()
            ms = (time.perf_counter() - t) * 1000
            with lock:
                lat[name].append(ms)
                status[(name, r.status_code)] += 1
            return r

        def bidder(j: int) -> None:
            bid_id, key, mandi = buyers[j]
            r = random.Random(seed * 1000 + j)
            order = pids[:]
            r.shuffle(order)
            again = set(r.sample(order, max(1, len(order) // 5)))
            client = httpx.Client(base_url=base, timeout=120)
            start.wait()
            for pid in order + [p for p in order if p in again]:
                price = round(r.uniform(1450, 1750), 2)
                body = {"mandi": mandi, "price_per_qtl": price, "quantity_qtl": 20,
                        "payment_delay_days": r.randint(0, 3), "pickup_by_buyer": False}
                resp = timed("POST /api/buyer/lots/{id}/bids", lambda pid=pid, body=body: client.post(
                    f"/api/buyer/lots/{pid}/bids", json=body, headers=key))
                if resp.status_code == 200:
                    with lock:
                        ok_bids[(pid, bid_id)].append(price)
            client.close()

        def reader(i: int) -> None:
            r = random.Random(seed * 7 + i)
            client = httpx.Client(base_url=base, timeout=120)
            start.wait()
            while not done.is_set():
                key = buyers[r.randrange(n_buyers)][1]
                timed("GET /api/buyer/nearby", lambda key=key: client.get("/api/buyer/nearby", headers=key))
                pid = pids[r.randrange(len(pids))]
                timed("GET /api/buyer/where-to-sell", lambda pid=pid, key=key: client.get(
                    "/api/buyer/where-to-sell", params={"lot_id": pid, "price_per_qtl": r.randint(1300, 1700)}, headers=key))
            client.close()

        threads = [threading.Thread(target=bidder, args=(j,)) for j in range(n_buyers)]
        readers = [threading.Thread(target=reader, args=(i,)) for i in range(n_readers)]
        for t in threads + readers:
            t.start()
        start.wait()
        t_storm = time.perf_counter()
        for t in threads:
            t.join()
        storm_s = time.perf_counter() - t_storm
        done.set()
        for t in readers:
            t.join()

        # the same reads with no bidding going on, for comparison
        quiet: dict[str, list[float]] = defaultdict(list)
        for i in range(60):
            key = buyers[i % n_buyers][1]
            for name, call in [("GET /api/buyer/nearby", lambda key=key: c.get("/api/buyer/nearby", headers=key)),
                               ("GET /api/buyer/where-to-sell", lambda key=key, i=i: c.get("/api/buyer/where-to-sell",
                                                                              params={"lot_id": pids[i % len(pids)]},
                                                                              headers=key))]:
                t = time.perf_counter()
                call().raise_for_status()
                quiet[name].append((time.perf_counter() - t) * 1000)

        t0 = time.perf_counter()
        adv = c.post("/api/demo/advance", json={"minutes": 400}, headers=demo)
        close_s = time.perf_counter() - t0
        adv.raise_for_status()
        states = Counter(x["state"] for x in c.get("/api/cases", headers=op).json() if x["case_id"] in set(cases))
    finally:
        c.close()
        _server.stop(proc)

    # ---------------------------------------------------------------- correctness, on the stopped server's database
    from bele.adapters.simulated import PriceBook
    from bele.api.app import create_app
    from bele.domain.ranking import Bid, rank_bids
    from bele.forecast.service import FixedRanges
    from bele.wiring import DEMO_PRICES

    app = create_app(f"sqlite:///{db}", price_book=PriceBook(DEMO_PRICES, {"maize": "check"}), ranges=FixedRanges({}),
                     voice_enabled=False, demo=True)
    agent, keys = app.state.agent, app.state.keys
    reg = {b[0] for b in buyers}
    fails: dict[str, list] = {"C1": [], "C2": [], "C3": [], "C4": []}
    for cid in cases:
        v = agent.view(cid)
        pid = keys.public_lot_id(cid)
        live = Counter(b["buyer_id"] for b in v.bids if b["buyer_id"] in reg)
        for b_id in reg:
            sent = ok_bids.get((pid, b_id), [])
            mine = [b for b in v.bids if b["buyer_id"] == b_id]
            if sent and (live[b_id] != 1 or not mine or mine[0]["price_per_qtl"] != sent[-1]):
                fails["C1"].append([cid, b_id, live[b_id], sent[-1:]])
            got = sum(1 for e in v.events if e.type == "bid_received" and e.actor == f"buyer:{b_id}")
            if got != len(sent):
                fails["C2"].append([cid, b_id, got, len(sent)])
        ranked = [e for e in v.events if e.type == "ranked"]
        if not ranked:
            fails["C3"].append([cid, "not ranked", v.state.value])
        else:
            bids = [Bid(b["bid_id"], b["buyer_id"], b["buyer_kind"], b["price_per_qtl"], b["quantity_qtl"],
                        b["distance_km"], b["payment_delay_days"], b["pickup_by_buyer"]) for b in v.bids]
            again = [(th.bid.bid_id, round(th.net_per_qtl, 2)) for th in rank_bids(bids, v.lot.crop, v.lot.quantity_qtl)]
            stored = [(r["bid_id"], r["net_per_qtl"]) for r in ranked[-1].data["ranking"]]
            if again != stored:
                fails["C3"].append([cid, "ranking differs"])
        seqs = [e.seq for e in v.events]
        if seqs != list(range(len(seqs))) or agent.view(cid).model_dump() != v.model_dump():
            fails["C4"].append(cid)
    n_bids = sum(n for (name, code), n in status.items() if name.startswith("POST") and code == 200)
    errors = {f"{name} -> {code}": n for (name, code), n in status.items() if code != 200}
    return {"lots": n_lots, "buyers": n_buyers, "readers": n_readers, "boot_s": round(boot_s, 2),
            "warmup_lot_close_s": round(warm_s, 2), "setup_s": round(setup_s, 2),
            "storm": {"seconds": round(storm_s, 2), "bids_200": n_bids,
                      "bids_per_second": round(n_bids / storm_s, 1), "errors": errors, "error_count": sum(errors.values())},
            "latency_ms_under_load": {k: summary(v) for k, v in lat.items()},
            "latency_ms_quiet_after": {k: summary(v) for k, v in quiet.items()},
            "close_and_rank_all_lots_s": round(close_s, 2), "states_after_close": dict(states),
            "correctness": {k: {"pass": not v, "failures": v[:10], "n_failures": len(v)} for k, v in fails.items()},
            "db_bytes": os.path.getsize(db)}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--lots", type=int, nargs="+", default=[50, 200])
    ap.add_argument("--buyers", type=int, default=20)
    ap.add_argument("--readers", type=int, default=4)
    ap.add_argument("--port", type=int, default=8156)
    ap.add_argument("--seed", type=int, default=2026)
    ap.add_argument("--tmp", default=None, help="reuse this folder for the database and log instead of a new temp dir")
    a = ap.parse_args()
    runs = [run(n, a.buyers, a.readers, a.port, a.seed, a.tmp) for n in a.lots]
    res = {"protocol": __doc__.strip(),
           "machine": {"label": "MacBook Air M4 16GB (the team's laptop)", "platform": platform.platform(),
                       "cpu_count": os.cpu_count(), "python": platform.python_version(), "sqlite": sqlite3.sqlite_version,
                       "server": "one uvicorn process, one worker, SQLite file, client threads on the same machine"},
           "caveat": "Measured on one laptop with SQLite and the clients on the same machine. Not a deployment, not "
                     "phones on a mobile network, not Postgres.",
           "runs": runs}
    out = Path("evidence") / f"P-load_{datetime.now():%Y%m%d-%H%M%S}.json"
    out.write_text(json.dumps(res, indent=2))
    for r in runs:
        print(json.dumps({k: r[k] for k in ("lots", "storm", "close_and_rank_all_lots_s", "states_after_close")}, indent=1))
        print(json.dumps(r["latency_ms_under_load"], indent=1))
        print({k: v["pass"] for k, v in r["correctness"].items()})
    print("saved", out)


if __name__ == "__main__":
    main()
