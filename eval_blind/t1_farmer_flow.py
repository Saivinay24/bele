"""t1: farmer-side flow works end to end (brief must-have: farmer lists, buyers bid, ranked by take-home,
trader last look, farmer decides, settlement, paid). Sell path, store path, tomato, no-dues."""
from common import *


def to_choose(cid):
    r = reply(cid, "yes")
    check(f"{cid} consent yes accepted", r.status_code == 200, r.text[:200])
    advance(300)
    st = get(cid)
    return st


# 1. sell path with dues
r = new_case("t1-sell", qty=20, principal=10000)
check("create case 200", r.status_code == 200, r.text[:200])
cid = r.json()["case_id"]
st = r.json()
check("starts in draft with consent pending, nothing sent", st["state"] == "draft" and st["pending"]["kind"] == "consent" and not st["bids"])
check("kannada message present", any("ಀ" <= ch <= "೿" for ch in st["last_message_kn"]))
st = to_choose(cid)
check("after bid close farmer gets options", st["pending"] and st["pending"]["kind"] == "choose", str(st["pending"])[:300])
opts = st["pending"]["options"]
nets = [o["net_per_qtl"] for o in opts]
check("options ranked by take-home (desc)", nets == sorted(nets, reverse=True), str(nets))
for row in st["ranking"]:
    d = row["deductions"]
    exp = round(row["price_per_qtl"] - sum(d.values()), 2)
    check(f"net = price - deductions for {row['bid_id']}", abs(exp - row["net_per_qtl"]) < 0.02, f"{exp} vs {row['net_per_qtl']}")
check("trader got a last look", st["match"] is not None and "matched" in st["match"], str(st["match"]))
check("recommendation carries a range", bool(st["recommendation"] and st["recommendation"].get("ranges")), str(st["recommendation"])[:200])
r = reply(cid, "choose", option=1)
check("choose option 1", r.status_code == 200, r.text[:200])
st = r.json()
# may need truck/time
for _ in range(10):
    if st["pending"] and st["pending"]["kind"] == "payout":
        break
    advance(120)
    st = get(cid)
check("reaches payout gate", st["pending"] and st["pending"]["kind"] == "payout", str(st["state"]) + str(st["pending"]))
paid_before = [e for e in st["events"] if e["type"] == "paid_out"]
check("no paid_out before farmer payout yes", not paid_before)
r = reply(cid, "yes")
st = r.json()
check("paid terminal", st["state"] == "paid" and st["terminal"], st["state"])
sys_events = [e for e in st["events"] if e["actor"].startswith("system:") or e["actor"].startswith("buyer:") or e["actor"].startswith("trader:")]
unlabelled = [e["type"] + "/" + e["actor"] for e in sys_events if not e.get("simulated")]
check("every external-system event labelled simulated", not unlabelled, str(unlabelled))

# 2. no dues
r = new_case("t1-nodues", qty=15, dues=False)
cid2 = r.json()["case_id"]
check("no-dues consent asks only share_lot", r.json()["pending"]["gates"] == ["share_lot"], str(r.json()["pending"]))
st = to_choose(cid2)
check("no-dues reaches choose", st["pending"] and st["pending"]["kind"] == "choose")

# 3. tomato is never told to store
r = new_case("t1-tomato", crop="tomato", qty=10, dues=False)
cid3 = r.json()["case_id"]
st = to_choose(cid3)
p = st["pending"] or {}
check("tomato: no store option offered", not p.get("store"), str(p)[:300])
check("tomato: recommendation sell_now", (st["recommendation"] or {}).get("action") == "sell_now", str(st["recommendation"])[:200])
r = reply(cid3, "store")
check("tomato: store request refused", r.status_code >= 400 or r.json().get("state") not in ("stored", "awaiting_loan_payout_ok"), r.text[:200])

# 4. store path (maize)
r = new_case("t1-store", qty=50, principal=20000)
cid4 = r.json()["case_id"]
st = to_choose(cid4)
r = reply(cid4, "store")
check("store request 200", r.status_code == 200, r.text[:200])
st = r.json()
check("store waits for operator cosign before loan", not st.get("loan"), str(st.get("loan"))[:200])
r = c.post(f"/api/cases/{cid4}/operator/cosign", json={})
st = r.json()
check("after cosign: loan payout gate", st["pending"] and st["pending"]["kind"] == "loan_payout", str(st["pending"]))
lp = st["pending"]
check("loan payout splits trader first + farmer = loan", lp["to_trader_paise"] + lp["to_farmer_paise"] == lp["amount_paise"], str(lp))
r = reply(cid4, "yes")
st = r.json()
check("stored state after loan yes", st["state"] == "stored", st["state"])
r = c.post(f"/api/cases/{cid4}/relist")
check("relist stored crop 200", r.status_code == 200, r.text[:300])
st = r.json() if r.status_code == 200 else get(cid4)
for _ in range(6):
    if st["pending"] and st["pending"]["kind"] == "choose":
        break
    if st["pending"] and st["pending"]["kind"] == "consent":
        reply(cid4, "yes")
    advance(300)
    st = get(cid4)
check("relisted lot returns to choose", st["pending"] and st["pending"]["kind"] == "choose", str(st["state"]) + str(st["pending"])[:200])
if st["pending"] and st["pending"]["kind"] == "choose":
    reply(cid4, "choose", option=1)
    for _ in range(10):
        st = get(cid4)
        if st["pending"] and st["pending"]["kind"] == "payout":
            break
        advance(120)
    s = st.get("settlement") or {}
    tos = [p["to"] for p in s.get("payouts", [])]
    check("stored sale repays bank first", bool(tos) and ("bank" in tos[0] or "lender" in tos[0]), str(tos))
    reply(cid4, "yes")
    st = get(cid4)
    check("stored sale paid", st["state"] == "paid", st["state"])

(RAW / "t1_cases.json").write_text(json.dumps({"sell": cid, "nodues": cid2, "tomato": cid3, "store": cid4}))
sys.exit(dump("t1_farmer_flow"))
