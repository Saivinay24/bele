"""t2b: re-run of t2 sections B-D with one fresh case per probe (t2 chained probes on one case, so a lenient
option=0 advanced the case and polluted later checks)."""
import threading
from common import *


def at_choose(tag):
    cid = new_case(tag, qty=20).json()["case_id"]
    reply(cid, "yes")
    advance(300)
    st = get(cid)
    assert st["pending"]["kind"] == "choose", st["pending"]
    return cid, st


for opt in [0, -1, 4, 99]:
    cid, st = at_choose(f"t2b-opt{opt}")
    n = len(st["pending"]["options"])
    r = reply(cid, "choose", option=opt)
    chosen = get(cid)["chosen"]
    check(f"choose option={opt} (valid 1..{n}) rejected", r.status_code >= 400 and chosen is None, f"{r.status_code} chosen={chosen}")

cid, st = at_choose("t2b-nooption")
r = reply(cid, "choose")
check("choose with no option rejected", r.status_code >= 400 and get(cid)["chosen"] is None, f"{r.status_code} chosen={get(cid)['chosen']}")

cid, st = at_choose("t2b-plainyes")
r = reply(cid, "yes")
check("plain yes at choose gate does not pick a buyer", get(cid)["chosen"] is None, f"{r.status_code} chosen={get(cid)['chosen']}")

cid, st = at_choose("t2b-opt2")
want = st["pending"]["options"][1]["bid_id"]
reply(cid, "choose", option=2)
check("option=2 picks the 2nd listed bid", get(cid)["chosen"]["bid_id"] == want, f"{get(cid)['chosen']} want {want}")

# payout gate amount and concurrency on a fresh case
cid, st = at_choose("t2b-race")
reply(cid, "choose", option=1)
for _ in range(10):
    st = get(cid)
    if st["pending"] and st["pending"]["kind"] == "payout":
        break
    advance(120)
amt = st["pending"]["amount_paise"]
check("payout gate amount == settlement farmer share", amt == st["settlement"]["farmer_paise"], f"{amt} vs {st['settlement']['farmer_paise']}")
res = []
def hit():
    with httpx.Client(base_url=BASE, timeout=60) as cc:
        res.append(cc.post(f"/api/cases/{cid}/reply", json={"intent": "yes"}).status_code)
ths = [threading.Thread(target=hit) for _ in range(16)]
[t.start() for t in ths]
[t.join() for t in ths]
st = get(cid)
paid = [e for e in st["events"] if e["type"] == "paid_out"]
used = [e for e in st["events"] if e["type"] == "approval_used"]
check("16 concurrent yes on payout -> exactly 1 paid_out", len(paid) == 1, f"paid_out={len(paid)} codes={sorted(res)}")
check("approvals used once each", len(used) == len({e['data']['approval_id'] for e in used}), str(len(used)))

sys.exit(dump("t2b_gates_rerun"))
