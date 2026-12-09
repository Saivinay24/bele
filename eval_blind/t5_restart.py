"""t5: restart survives. phase=before: park cases at several gates and snapshot. Kill + restart the server
outside this script. phase=after: same state, same pending, same bids/approvals, and the case can finish."""
from common import *

phase = sys.argv[1]
snap = RAW / "t5_snapshot.json"
if phase == "before":
    out = {}
    a = new_case("t5-draft", qty=20).json()["case_id"]
    b = new_case("t5-bidding", qty=20).json()["case_id"]; reply(b, "yes")
    d = new_case("t5-choose", qty=20).json()["case_id"]; reply(d, "yes")
    advance(300)
    e = new_case("t5-payout", qty=20).json()["case_id"]; reply(e, "yes")
    advance(300)
    reply(e, "choose", option=1)
    for _ in range(8):
        if (get(e)["pending"] or {}).get("kind") == "payout":
            break
        advance(120)
    for k, cid in {"draft": a, "bidding": b, "choose": d, "payout": e}.items():
        st = get(cid)
        out[k] = {"cid": cid, "state": st["state"], "pending": st["pending"], "n_events": len(st["events"]),
                  "bids": len(st["bids"]), "approvals": len(st["approvals"]), "settlement": st["settlement"]}
    out["health"] = c.get("/api/health").json()
    snap.write_text(json.dumps(out, indent=1, ensure_ascii=False))
    print(json.dumps({k: (v["state"] if isinstance(v, dict) and "state" in v else v) for k, v in out.items()}, indent=1))
else:
    before = json.loads(snap.read_text())
    h = c.get("/api/health").json()
    check("demo clock offset survives restart (else bid windows/approval expiry shift)",
          h["demo_offset_min"] == before["health"]["demo_offset_min"], f"before {before['health']['demo_offset_min']} after {h['demo_offset_min']}")
    for k in ("draft", "bidding", "choose", "payout"):
        b = before[k]
        st = get(b["cid"])
        check(f"{k}: same state", st["state"] == b["state"], f"{b['state']} -> {st['state']}")
        check(f"{k}: same pending", st["pending"] == b["pending"], f"{b['pending']} -> {st['pending']}")
        check(f"{k}: no events lost", len(st["events"]) >= b["n_events"], f"{b['n_events']} -> {len(st['events'])}")
        check(f"{k}: same bids/approvals", len(st["bids"]) == b["bids"] and len(st["approvals"]) == b["approvals"])
    e = before["payout"]["cid"]
    r = reply(e, "yes")
    check("payout case finishes after restart", r.status_code == 200 and r.json()["state"] == "paid", r.text[:200])
    st = get(e)
    check("exactly one paid_out after restart", sum(1 for x in st["events"] if x["type"] == "paid_out") == 1)
    d = before["choose"]["cid"]
    r = reply(d, "choose", option=1)
    check("choose case continues after restart", r.status_code == 200, r.text[:200])
    sys.exit(dump("t5_restart"))
