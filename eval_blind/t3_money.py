"""t3: money conserves in settlement, trader paid first, farmer never negative, and what the farmer is TOLD
matches what is paid (amounts read aloud vs ledger)."""
import random
import re
from common import *

rng = random.Random(61)
N = int(os.environ.get("T3_N", "36"))
rows = []


def rupees_in(text):
    return [int(x.replace(",", "")) for x in re.findall(r"₹([\d,]+)", text or "")]


for i in range(N):
    qty = rng.choice([5, 10, 20, 35, 60, 120])
    principal = rng.choice([0, 5000, 15000, 30000, 60000, 90000])
    path = rng.choice(["sell", "sell", "store"])
    opt = rng.choice([1, 1, 2, 3])
    r = new_case(f"t3-{i}", qty=qty, dues=principal > 0, principal=max(principal, 1))
    cid = r.json()["case_id"]
    reply(cid, "yes")
    advance(300)
    st = get(cid)
    if not st["pending"] or st["pending"]["kind"] != "choose":
        rows.append({"cid": cid, "skip": st["state"]})
        continue
    choose_msg = st["last_message_en"]
    opts = st["pending"]["options"]
    if path == "store" and st["pending"].get("store"):
        reply(cid, "store")
        c.post(f"/api/cases/{cid}/operator/cosign", json={})
        st = get(cid)
        if st["pending"] and st["pending"]["kind"] == "loan_payout":
            lp = st["pending"]
            loan = st["loan"]
            check(f"{cid} loan split conserves", lp["to_trader_paise"] + lp["to_farmer_paise"] == lp["amount_paise"], str(lp))
            dues_paise = ((st["recommendation"] or {}).get("dues_check") or {}).get("dues_paise")
            if dues_paise is not None and lp["amount_paise"] >= dues_paise:
                check(f"{cid} loan clears full dues", lp["to_trader_paise"] == dues_paise, f"{lp['to_trader_paise']} vs dues {dues_paise}")
            msg = st["last_message_en"]
            check(f"{cid} loan message amounts match gate", lp["to_farmer_paise"] // 100 in [x for x in rupees_in(msg)] or round(lp["to_farmer_paise"] / 100) in rupees_in(msg), msg)
            reply(cid, "yes")
        rows.append({"cid": cid, "path": "store", "state": get(cid)["state"]})
        continue
    opt = min(opt, len(opts))
    reply(cid, "choose", option=opt)
    for _ in range(12):
        st = get(cid)
        if st["pending"] and st["pending"]["kind"] == "payout" or st["terminal"]:
            break
        advance(120)
    s = st.get("settlement")
    if not s:
        rows.append({"cid": cid, "skip": st["state"]})
        continue
    total = sum(p["paise"] for p in s["payouts"])
    check(f"{cid} payouts sum == gross", total == s["gross_paise"], f"{total} vs {s['gross_paise']}")
    check(f"{cid} farmer >= 0", s["farmer_paise"] >= 0, str(s["farmer_paise"]))
    if principal > 0 and s["path"] == "release":
        check(f"{cid} trader paid first", s["payouts"][0]["to"].startswith("trader"), str([p["to"] for p in s["payouts"]]))
    # what the farmer was told at choose time vs what happened
    m = re.search(r"about ₹([\d,]+) stays owed", choose_msg)
    told_owed = int(m.group(1).replace(",", "")) if m else 0
    actual_cf = s.get("dues_carried_forward_paise", 0) // 100
    chosen_n = opt
    # only compare when the farmer picked option 1 (the message computes against the best bid)
    if chosen_n == 1 and principal > 0:
        check(f"{cid} 'stays owed' told at choice ~ actual carried forward (option 1)", abs(told_owed - actual_cf) <= 1,
              f"told owed ₹{told_owed}, actual carried forward ₹{actual_cf}, farmer gets ₹{s['farmer_paise']//100}")
    pay_msg = st["last_message_en"]
    if s.get("dues_carried_forward_paise", 0) > 0:
        check(f"{cid} payout slip tells farmer dues remain", "owe" in pay_msg.lower() or "still" in pay_msg.lower(),
              f"carried forward ₹{s['dues_carried_forward_paise']//100} but slip says: {pay_msg}")
        m2 = re.search(r"dues with interest, ₹([\d,]+)", pay_msg)
        if m2:
            stated = int(m2.group(1).replace(",", ""))
            true_dues = ((st["recommendation"] or {}).get("dues_check") or {}).get("dues_paise", 0) // 100
            check(f"{cid} slip states true dues", abs(stated - true_dues) <= 1, f"slip says dues ₹{stated}, true dues ₹{true_dues}")
    farmer_msg_amounts = rupees_in(pay_msg)
    check(f"{cid} slip 'to your account' == farmer_paise", round(s["farmer_paise"] / 100) in farmer_msg_amounts or s["farmer_paise"] // 100 in farmer_msg_amounts,
          f"{s['farmer_paise']} vs {pay_msg}")
    # take-home shown vs realised
    chosen_bid = next((o for o in opts if o["n"] == chosen_n), None)
    if chosen_bid:
        shown_take_home = chosen_bid["net_per_qtl"] * qty
        realised_for_farmer_plus_dues = (s["gross_paise"] - sum(p["paise"] for p in s["payouts"] if p["to"] in ("transporter",) or "commission" in p["to"])) / 100
        rows.append({"cid": cid, "qty": qty, "opt": chosen_n, "shown_take_home_rs": round(shown_take_home), "realised_after_truck_commission_rs": round(realised_for_farmer_plus_dues), "gap_rs": round(realised_for_farmer_plus_dues - shown_take_home)})
    reply(cid, "yes")
    st = get(cid)
    check(f"{cid} paid", st["state"] == "paid", st["state"])

(RAW / "t3_rows.json").write_text(json.dumps(rows, indent=1, ensure_ascii=False))
gaps = [r["gap_rs"] for r in rows if "gap_rs" in r]
if gaps:
    print("take-home shown vs realised (Rs, + means farmer side got more than shown):", gaps)
sys.exit(dump("t3_money"))
