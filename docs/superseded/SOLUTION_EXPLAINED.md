# Bele: what we were asked, what we built, and why it is different

The whole project in plain words. Read it once top to bottom and you can explain every part to a judge. Rewritten 9 Dec 2026 after a blind juror's review (`../../docs/JURY_REVIEW_FABLE.md`); the version before that is in `superseded/SOLUTION_EXPLAINED_2026-12-08.md`. Every number here is copied from `CLAIMS.md` or a file marked "of record" in `evidence/README.md`.

---

## 1. The whole thing in one paragraph

A small farmer near Davangere has 20 quintal of maize and owes ₹15,000 to the man who advanced his seed and fertiliser. Today he sells where that debt points. Bele is an agent that sells the harvest **for the farmer**. He speaks one Kannada voice note. Bele reads the lot and the debt back to him in full, asks his permission to share the lot (without his name, village, phone or debt), asks separately whether his lender may be told, collects sealed bids from buyers within 60 km, and tells him what each offer puts in his hand after the lender and the truck. He names an offer and confirms it. The buyer pays into settlement before any truck is booked. The crop is weighed and its moisture read at his own gate. The lender is paid first, on a figure he confirmed, and gives a receipt. The farmer hears the slip and the money moves only on his yes. For a storable crop Bele also says honestly whether waiting is worth it, and can arrange a warehouse loan whose first payout clears the lender.

Everything outside the agent is simulated and labelled. No farmer, lender or buyer has used it.

## 2. Who "the trader" is

PS 6.1 says "the local commission agent or trader, often the same person who advanced inputs on credit". Those are two different people and Bele has to work for both.

| | Commission agent in a regulated yard | Village trader at the farm gate |
|---|---|---|
| Does he set the price? | No. The lot is put up at his shop and buyers tender for it (in Karnataka, through the ReMS electronic platform) | Yes. He buys it himself |
| What the debt gives him | Where the farmer sells, the deductions, the payment day, next season's custom | The price as well |
| What Bele does | The same for both: treats him as a **lender**. He is asked to confirm what he is owed, is paid first from the sale, gives a receipt, and may match the best offer once if the farmer allows it |

The price comes from other buyers' bids in both cases. Which of the two is more common around Davangere is a question for real farmers (`HUMAN_TODO.md` H2, H3).

## 3. What the brief asked, and what we built for it

Source: `../../research/problem-statements.txt` lines 526 to 554, plus the rules every Agentic AI entry must follow. Status: **Done** = built and tested with evidence. **Partial** = some of it built, the rest stated. **Not shown** = we have no evidence.

| # | The brief says | What we built | Evidence | Status |
|---|---|---|---|---|
| B1 | "sell at local mandi rates without knowing better nearby prices" | Sealed bids from buyers within 60 km (120 km once if fewer than 2 bid), ranked by take-home, not headline price | Replay on real maize prices 2015 to 2017, 910 farmer-weeks: **₹16.4 to ₹36.8 a quintal** on realistic assumptions, median ₹0; ₹71.9 as a hindsight upper bound (`R-where-when_maize_20261209-2031.json`) | Done, buyers simulated |
| B2 | "losing ₹5,000 to 20,000 per cycle" | Not reached. ₹327 to ₹736 on a 20 quintal lot from mandi choice. The part the debt costs him is not measured | same file | Stated as measured |
| B3 | "20 to 30% post-harvest losses from poor storage and timing" | Spoilage is a cost in every offer (on the road, and on the farm while a slow payer's money is awaited). Sell-or-store advice from a calibrated range | `test_tomato_spoils_...`; S30, S31; 0 waits advised in 427 held-out decisions | Partial: no timing gain shown |
| B4 | "little storage of their own and an urgent need for cash" | Pay day on every offer and priced in the ranking. Warehouse receipt plus a loan at 70% of today's best price | `test_store_path_...`; S05 | Partial: same-day cash not solved; loan on 20 quintal untested with a lender |
| B5 | "the same person who advanced inputs on credit, at whatever price is quoted" | The lender is asked, paid and receipted; the price comes from competing bids. The farmer is asked what his lender quoted, and the gap is logged per lot | S02, S03, S36 to S38; `quote_gap_logged` | Done, lender simulated |
| B6 | "stay tied to a trader through debt" | The debt is cleared inside the sale on a figure both sides see. Next season's credit is **not** solved | `GAPS.md` | Partial |
| B7 | Parties: commission agents and traders, mandis and e-NAM, warehouses, FPOs, banks | One adapter per party; each response says `simulated: true` | `tests/test_adapters.py` | Done, all simulated |
| B8 | "price data is sparse" | Chronos-2 zero-shot on weekly Agmarknet prices, with conformal calibration | Coverage 84.7 / 82.0 / 81.1 / 82.9% at 1 / 2 / 4 / 8 weeks for an 80% range; raw model 79.6 / 78.3 / 76.7 / 76.5% | Done for maize |
| B8 | "perishability is hard to model" | Per-crop spoilage per day, shrink per month in store, "not storable" for tomato | S30, S31 | Done on illustrative prices for 5 crops |
| B8 | "coordinating many parties" | Buyer, lender, transporter, weighbridge, warehouse, bank and the Cafe in one case file; shared trucks re-split by weight | Harness, 200 lots; S32 | Done, simulated |
| B9 | "The farmer makes the call on when and where to sell" | Six gates, each his own yes. Choose then confirm. Cancel until loading. A no at the slip holds the money | Harness rules I1 to I11, 0 violations; 557/557 bad approvals refused; 84/84 HTTP attacks held | Done |
| B10 | "every forecast states its uncertainty" | Every forecast is a range with its measured coverage; Bele advises waiting only on the low end | Forecast file above | Done |
| B11 | Six field questions | Not answered. They need people | `HUMAN_TODO.md` | Not shown |
| B12 | "The gap ... is somebody's income today" | The lender keeps his money and may match. What he loses is the tied sale, which may be the reason he lends at all | `BUSINESS.md` | Design argument, untested |
| B13 | Agent: plans, acts, remembers, recovers, asks | State machine over an event log; each state writes its plan; 175 injected failures recovered, control 0; restart resumes at the same step | Harness; `test_restart_resumes_same_case`; S28, S29 | Done |
| B14 | Simulated integrations disclosed | Flag on every event, badge in the UI, footer on every slide and film frame | `tests/test_adapters.py` | Done |
| B15 | Voice-first, vernacular, low literacy | Farmer's phone is in Kannada; Bele's replies are spoken by themselves; one question per turn | UI; `messages.py` | Partial: synthetic test audio only, no phone-call channel |
| B15 | Assisted path through a JanAI Cafe | Lots listed at the Cafe are flagged; every yes still needs the farmer's verified number; the operator is a witness on loans and sees no debts or bids | S46; API tests | Done, SMS simulated |
| B15 | Explicit consent, data limited to the task | Buyers get crop, quantity, area and the rules. The Cafe gets a need-to-know view. Bids are sealed for everyone while the round is open | Canary test; 8 HTTP probes | Done |

## 4. One lot, start to finish (the sample farmer in the app)

Lot: 20 quintal maize near Davangere. Owes Manjunath ₹15,000 at 2 rupees per hundred per month for 4 months. Manjunath quoted him ₹1,480 a quintal.

1. **Hear.** The voice note becomes a draft. Each field is checked against the words said (`voice/gemini.py`). On the stage demo a typed sample stands in for the voice note.
2. **Read back.** "20 quintal maize. Your trader quoted you ₹1,480 a quintal. You owe Manjunath ₹15,000, at 2 rupees per hundred per month, for 4 months. With interest that is ₹16,183 today. Is this what Manjunath's book will say? If this is right, shall I ask nearby buyers for prices? They will not get your name, village, phone number or what you owe." His yes becomes two approvals (share the lot, note the dues).
3. **The lender question.** "May I tell Manjunath that you are taking prices from other buyers?" Yes: Manjunath confirms ₹16,183 (or disputes it, and then only the farmer decides which figure is paid). No: nobody contacts him.
4. **Bids.** Buyers within 60 km get crop, quantity, area and the rules. The round lasts 4 hours. Nobody, the Cafe and the farmer included, sees a price until it closes.
5. **Rank.** Each bid becomes take-home per quintal: price minus truck, 1% weighing loss, the cost of waiting for the buyer's money at 36% a year, and spoilage (`domain/ranking.py`).
6. **Last look,** if he allowed it: Manjunath may match what the best offer leaves the farmer.
7. **Offer.** "Best offer: Davangere Maize Merchants, ₹1,585 a quintal. Manjunath gets ₹16,183 first. Truck ₹1,500. ₹14,017 reaches you, the same day." Then the others in one line each, and one sentence on waiting.
8. **Confirm.** He says "one". Bele reads back the buyer, ₹14,017, and the two rules (money before the truck; weighing at his gate), and asks "Shall I confirm this sale?".
9. **Money, then truck.** The buyer pays ₹31,700 into settlement. Only then is the truck booked for the next loading slot, which neighbours can share.
10. **Weigh.** 20 quintal, moisture within 14%: no change. Had it weighed 19.85 at 16.5%, the slip would have been recomputed by the table and read to him with the old figure beside it (S40).
11. **Slip and payout.** ₹31,700 = Manjunath ₹16,183 + truck ₹1,500 + farmer ₹14,017. Read aloud; paid on his yes; Manjunath's receipt recorded; a written copy sent by SMS.

Every step is an event in the case file. Kill the server at any point and a new process resumes at the same step.

## 5. What we promised in the idea round, and what happened

| Promise | Now |
|---|---|
| Kannada voice listing | Built (Gemini). Synthetic test audio only |
| "on WhatsApp or a phone call" | **Not built.** A web app. Needs a telephony or WhatsApp number (`GAPS.md`) |
| Sealed bids, take-home ranking | Built, buyers simulated |
| Match or release | Built, lender simulated, and now only with the farmer's own yes |
| Chronos-2 range on Agmarknet | Built for maize; other crops on illustrative prices |
| Warehouse loan, first payout clears the trader | Built, simulated lender; never advised on held-out data |
| Shared truck | Built |
| "chases the payment until it lands" | Changed: the payment is collected before the truck, and a buyer who does not pay loses the lot |
| Lyzr agents; Sarvam and AI4Bharat speech | **Not used.** Our own state machine; Gemini for speech. Said so in the prototype form |
| Field test with farmers | **Not done** |

## 6. Why it is different

1. **It deals with the debt inside the sale.** Price apps assume he can take the best price. Bele clears the lender from the buyer's money on a figure both sides see, so the sale is free. None of the 7 public PS 6.1 repos we read on 20 Nov had this (`../../research/DEEP_6_1.md`).
2. **It ends on what reaches his hand.** Not the headline rate, and not the cash before his debt. A far buyer quoting ₹50 more can lose to a near one (`test_far_higher_price_can_lose_to_near_lower_price`).
3. **The crop does not move before the money.** The order is money, truck, weighing, slip.
4. **Quality is settled at his gate, under a table fixed before bidding.** The usual hold-up at the buyer's gate has nothing to hold.
5. **The uncertainty is measured.** The raw model's 80% band held 76 to 80% on years it never saw; ours holds 81 to 85%. We do not claim a better point forecast.
6. **The LLM never touches money.** It turns speech into fields and a reply into yes, no or an option. Amounts are computed by tested code and spoken from Kannada templates.
7. **A yes is bound, and it is his.** One case, one action, one exact amount, 60 minutes, single use, from a key issued to his verified number.

Sealed bidding itself is not new: Karnataka's yards have had it through ReMS since 2014. What is new is doing it at the farm gate, with the debt and the take-home inside it.

## 7. What is weak, said before a judge says it

- **Nobody has used it or been asked.** Not a farmer, not a lender, not a buyer.
- **The gain we can measure is small.** ₹16 to ₹37 a quintal, median zero. The debt discount, where the thesis says the money is, is unmeasured.
- **Timing shows no gain.** On held-out years Bele never advised waiting.
- **Four situations are not handled:** a plausible mishearing (S22), a debt nobody declares (S48), a buyers' ring (S51), a coerced yes (S52).
- **Voice is tested on synthetic speech only.** The last completed run is partial (8 of 30 notes ran); a rerun on 9 Dec hit the speech quota again.
- **Next-season credit, who holds the money, the licences, same-day cash:** open (`GAPS.md`, `BUSINESS.md`).
- **Two numbers in the flow are assumptions:** the moisture cut per point and the tractor cost to the home mandi.
- Price data ends June 2017. Five crops beyond maize use illustrative prices.
