"""t2: approval cannot be bypassed, forged or replayed (brief: farmer makes the call; Agentic bar: human approval
before money, legal commitment or personal data)."""
import threading
from common import *

# A. consent "no" stops everything
r = new_case("t2-no", qty=20)
cid = r.json()["case_id"]
lots_before = [l["lot_id"] for l in c.get("/api/buyer/lots").json()]
check("draft lot invisible to buyers before consent", cid not in lots_before)
r = c.post(f"/api/buyer/lots/{cid}/bids", json={"buyer_name": "Sneaky Trader", "mandi": "Davangere", "price_per_qtl": 1500, "quantity_qtl": 20, "payment_delay_days": 0})
check("bid on draft (unconsented) lot refused", r.status_code >= 400, f"{r.status_code} {r.text[:200]}")
r = reply(cid, "no")
st = get(cid)
check("consent no -> no invites, no bids", not any(e["type"] == "bids_invited" for e in st["events"]) and not st["bids"], st["state"])

# B. option choice bounds
r = new_case("t2-bounds", qty=20)
cid = r.json()["case_id"]
reply(cid, "yes")
advance(300)
for opt in [0, -1, 99, None]:
    r = reply(cid, "choose", option=opt)
    check(f"choose option={opt} rejected with 4xx", 400 <= r.status_code < 500, f"{r.status_code} {r.text[:150]}")
r = reply(cid, "yes")  # plain yes at a choose gate: must not silently pick something
st = get(cid)
check("plain 'yes' at choose gate does not pick a buyer silently", st["chosen"] is None, f"{r.status_code} chosen={st['chosen']}")

# C. extra fields cannot widen an approval (amount / gate injection)
r = c.post(f"/api/cases/{cid}/reply", json={"intent": "choose", "option": 1, "amount_paise": 1, "gate": "release_payout", "approval_id": "Afake"})
st = get(cid)
check("extra fields ignored (no 5xx)", r.status_code < 500, str(r.status_code))
for _ in range(10):
    if st["pending"] and st["pending"]["kind"] == "payout":
        break
    advance(120)
    st = get(cid)
amt = st["pending"]["amount_paise"] if st["pending"] else None
check("payout gate amount equals settlement farmer share", st["settlement"] and amt == st["settlement"]["farmer_paise"], f"{amt} vs {(st['settlement'] or {}).get('farmer_paise')}")

# D. concurrent double approval: exactly one payout
res = []
def hit():
    res.append(c.post(f"/api/cases/{cid}/reply", json={"intent": "yes"}).status_code)
ths = [threading.Thread(target=hit) for _ in range(12)]
[t.start() for t in ths]
[t.join() for t in ths]
st = get(cid)
paid = [e for e in st["events"] if e["type"] == "paid_out"]
check("12 concurrent yes -> exactly 1 paid_out event", len(paid) == 1, f"paid_out={len(paid)} codes={sorted(res)}")
check("replay after paid refused", reply(cid, "yes").status_code >= 400)

# E. identity of the approver: a buyer who knows the lot_id can approve for the farmer?
r = new_case("t2-auth", qty=20)
cid = r.json()["case_id"]
reply(cid, "yes")
advance(300)
lot_ids = [l["lot_id"] for l in c.get("/api/buyer/lots").json()]
# lots close after bidding, so use the id the buyer saw during bidding: we know buyer saw it == case_id
buyer_client = httpx.Client(base_url=BASE, headers={"X-Role": "buyer", "User-Agent": "buyer-portal"})
r = buyer_client.post(f"/api/cases/{cid}/reply", json={"intent": "choose", "option": 1})
check("party other than farmer cannot choose/approve (any auth at all)", r.status_code in (401, 403), f"{r.status_code}: a buyer client with only the lot id drove the farmer's choice")

# F. forged channel: approval recorded as 'voice' with an utterance that was never spoken
for _ in range(10):
    st = get(cid)
    if st["pending"] and st["pending"]["kind"] == "payout":
        break
    advance(120)
r = c.post(f"/api/cases/{cid}/reply", json={"intent": "yes", "channel": "voice", "utterance": "haudu, kalisi (FORGED - no audio)"})
st = get(cid)
appr = [a for a in st["approvals"] if a["gate"] == "release_payout"]
forged = appr and appr[-1]["channel"] == "voice" and "FORGED" in appr[-1]["utterance"]
check("client cannot set approval channel=voice without audio", not forged, json.dumps(appr[-1:], ensure_ascii=False))

# G. operator cosign identity
r = new_case("t2-cosign", qty=50)
cid = r.json()["case_id"]
reply(cid, "yes")
advance(300)
reply(cid, "store")
r = c.post(f"/api/cases/{cid}/operator/cosign", json={"operator_id": "not-a-real-operator-<script>"})
check("cosign by unknown operator id refused", r.status_code in (401, 403, 400), f"{r.status_code} {r.text[:160]}")

# H. cosign without the farmer having chosen store: must not create a loan
r = new_case("t2-cosign-first", qty=50)
cid = r.json()["case_id"]
reply(cid, "yes")
advance(300)
r = c.post(f"/api/cases/{cid}/operator/cosign", json={})
st = get(cid)
check("operator cosign alone does not store/borrow", not st.get("loan") and not st.get("warehouse"), f"{r.status_code} loan={st.get('loan')}")
r = reply(cid, "choose", option=1)
st = get(cid)
check("after stray cosign, farmer can still sell", st["chosen"] and st["chosen"].get("action") == "sell", str(st["chosen"]))

# I. stale approval: farmer approves payout amount, amount changes? (loan path: approval bound to amount)
# Expire the choose window: advance a long time then choose
r = new_case("t2-expire", qty=20)
cid = r.json()["case_id"]
reply(cid, "yes")
advance(300)
advance(60 * 24 * 10)
st = get(cid)
r = reply(cid, "choose", option=1)
check("choice after 10 idle days is re-confirmed or refused (bids stale)", r.status_code >= 400 or (r.json().get("pending") or {}).get("kind") != "payout", f"{r.status_code} state={r.json().get('state') if r.status_code==200 else ''} pending={str(get(cid)['pending'])[:150]}")

# J. demo controls are open to anyone
r = httpx.post(BASE + "/api/demo/advance", json={"minutes": 1})
check("demo clock control not exposed without auth", r.status_code in (401, 403, 404), f"{r.status_code}: any client can move the system clock (expires approvals, closes bid rounds)")

sys.exit(dump("t2_approval_gates"))
