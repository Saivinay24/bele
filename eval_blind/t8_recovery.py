"""t8: recovers from failure (Agentic bar) without moving money or committing the farmer to a new buyer
without a fresh yes. Each failure injected via the public demo control."""
from common import *


def to_choose(tag, qty=20, principal=30000):
    cid = new_case(tag, qty=qty, principal=principal).json()["case_id"]
    reply(cid, "yes"); advance(300)
    return cid


def settle(cid, steps=14):
    st = get(cid)
    for _ in range(steps):
        st = get(cid)
        if st["terminal"] or (st["pending"] and st["pending"]["kind"] in ("payout", "choose", "loan_payout")):
            break
        advance(180)
    return st


for kind in ("buyer_backout", "truck_cancel", "payment_late"):
    cid = to_choose(f"t8-{kind}")
    st0 = get(cid)
    first_bid = st0["pending"]["options"][0]["bid_id"]
    r = c.post("/api/demo/fail-next", json={"kind": kind})
    check(f"{kind}: injection accepted", r.status_code == 200, r.text[:120])
    reply(cid, "choose", option=1)
    st = settle(cid)
    types = [e["type"] for e in st["events"]]
    fail_ev = [e for e in st["events"] if "fail" in e["type"] or "backout" in e["type"] or "cancel" in e["type"] or "late" in e["type"]]
    check(f"{kind}: failure visible in case file", bool(fail_ev), str(types[-15:]))
    rec = [e for e in st["events"] if "recover" in e["type"] or "chase" in e["type"] or "reoffer" in e["type"] or "rebook" in e["type"]]
    check(f"{kind}: a recovery step follows", bool(rec) or st["terminal"], str(types[-15:]))
    paid = [e for e in st["events"] if e["type"] == "paid_out"]
    check(f"{kind}: no money paid out without payout yes", not paid, str(len(paid)))
    if kind == "buyer_backout":
        chose = [e for e in st["events"] if e["type"] == "farmer_chose"]
        appr = [a for a in st["approvals"] if a["gate"] in ("accept_sale", "store_and_pledge")]
        moved_to = (st["chosen"] or {}).get("bid_id")
        if moved_to and moved_to != first_bid:
            check("buyer_backout: switching to another buyer needed a NEW farmer approval", len(appr) >= 2,
                  f"chosen moved {first_bid} -> {moved_to} with {len(appr)} sale approval(s); events: {types[-12:]}")
        else:
            check("buyer_backout: farmer asked again", st["pending"] and st["pending"]["kind"] == "choose", str(st["pending"])[:200])
    (RAW / f"t8_{kind}_case.json").write_text(json.dumps(st, indent=1, ensure_ascii=False, default=str))

# loan reject on store path
cid = to_choose("t8-loan", qty=50, principal=20000)
c.post("/api/demo/fail-next", json={"kind": "loan_reject"})
reply(cid, "store")
r = c.post(f"/api/cases/{cid}/operator/cosign", json={})
st = settle(cid)
types = [e["type"] for e in st["events"]]
check("loan_reject: farmer not left in storage without money; offered sale or another lender", st["state"] != "stored" and (st["pending"] or st["terminal"]), f"{st['state']} {st['pending']} {types[-10:]}")
check("loan_reject: crop not in warehouse with no loan", not (st.get("warehouse") and not st.get("loan")) or st["pending"], f"warehouse={bool(st.get('warehouse'))} loan={st.get('loan')}")
(RAW / "t8_loan_reject_case.json").write_text(json.dumps(st, indent=1, ensure_ascii=False, default=str))

# every bidder backs out: hand back, no guessing
cid = to_choose("t8-allback")
for i in range(6):
    c.post("/api/demo/fail-next", json={"kind": "buyer_backout"})
    st = get(cid)
    if st["pending"] and st["pending"]["kind"] == "choose":
        reply(cid, "choose", option=1)
    st = settle(cid)
    if st["terminal"]:
        break
check("all buyers back out -> stops with a reason (no hang)", st["terminal"] or st["pending"] is not None, f"{st['state']} {st['stop_reason']}")
sys.exit(dump("t8_recovery"))
