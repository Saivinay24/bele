# What happens in every case: scenario catalogue

Written from `evidence/S-scenarios_20261209-2039.json` (of record), produced by `eval/scenarios.py` on 9 Dec 2026 against the real agent and API after the jury-review fixes. The "What Bele did" column is the script's own output, not a summary.

How it runs: each scenario builds a fresh agent on its own SQLite file with seeded ids, a fixed clock, the same simulated buyers, lender, truck, weighbridge, warehouse and bank the harness uses, and fixed price ranges (so no model is loaded). HTTP scenarios use the real app with real keys. Time is moved forward the way it passes in life. A scenario that shows a real gap is recorded as a failure; the script does not change product code.

```bash
uv run python eval/scenarios.py
```

**49 of 53 scenarios behave as expected. 4 do not: S22, S48, S51, S52.** Those are things Bele cannot do, written as scenarios so they stay visible: a number misheard as another plausible number, a debt nobody declares, a buyers' ring, a coerced yes.

Every counterparty is simulated. "The lender disputes the figure" or "the buyer claims a bigger cut" is only as real as the adapter that plays him.


## A. Money paths

| | Scenario | Expected | What Bele did | Works |
|---|---|---|---|---|
| S01 | Farmer with no dues sells | Bids ranked by take-home, one yes to sell, one yes to release; farmer gets gross minus truck, no trader line | PAID; gross Rs 31,900, payouts [('farmer', 31900.0)] | Yes |
| S02 | Dues, trader refuses to match (release path) | Trader gets one last look, declines; winning buyer's money clears dues plus interest first, rest to farmer | seed 1: trader declined, path release, trader paid first Rs 16,200.00 (15,000 + 120 days at 24%), farmer Rs 16,017.00 | Yes |
| S03 | Dues, trader matches the best bid | Trader matches the best bid's take-home at the home mandi, nets his dues off openly; farmer keeps at least as much | seed 6: Manjunath (matched) at Rs 1680.0/qtl delivered at Davangere (15.0 km), take-home Rs 1,588 vs best open bid Davangere Maize Merchants Rs 1,583; path match, trader netted Rs 16,200.00, farmer Rs 15,917.00 | Yes |
| S04 | Dues bigger than the sale | Farmer is warned before he chooses; trader gets everything after the truck; farmer 0; the rest shown as still owed | warned before choice: True; trader Rs 32,200.00, farmer Rs 0, still owed Rs 32,534.00; said on the slip: True ('Total sale ₹33,700. Manjunath's dues with interest are ₹64,734. ₹32,200 goes to him from this sale; ₹32,534 is still owed. Truck ₹1,500. To your account ₹0. Shall I release the money?') | Yes |
| S05 | Store and borrow when the range is rising | Low end beats today after costs: offer store; operator witnesses after the farmer's yes; first loan payout clears trader | recommended store (even the low end after 28 days, after storage, loan interest and the same selling costs, beats today's best take-home by ₹77/qtl); farmer yes alone refused: True; loan Rs 22,330: trader Rs 16,200 first, farmer Rs 6,147 | Yes |
| S06 | Stored crop sold later (relist) | Fresh auction; bank loan plus interest repaid first; farmer gets the rest | after 30 days: bank repaid first Rs 22,559.00 (loan + interest), farmer Rs 8,341.00 | Yes |
| S07 | Dues bigger than the warehouse loan, then the stored crop is sold | Loan clears what it can; the trader's remaining dues stay on the books and come off the later sale | loan Rs 22,330 paid trader Rs 22,330; Rs 42,404 of his dues still unpaid. Later sale pays the bank and the farmer Rs 0; trader line on that slip: Rs 8,341; farmer told the rest is still owed: True | Yes |
| S08 | Farmer overrides a store recommendation and sells | Brief: the farmer makes the call. Selling must be allowed even when Bele recommends storing | recommended store; farmer chose sell; case paid | Yes |
| S09 | Farmer's minimum price is not met by any bid | Bele tells him no bid reaches his stated minimum before reading options | reserve Rs 2,200, best bid Rs 1,610: every option flagged below his minimum: True; said: ' can still pick one, or say no. Waiting does not look worth it; selling now is better. Which one? Say one, two or three.' | Yes |

## B. Failures

| | Scenario | Expected | What Bele did | Works |
|---|---|---|---|---|
| S10 | Winning buyer backs out | Agent goes back to the farmer with the next options; the old yes cannot be reused for a new buyer | back to farmer: True; old yes refused for the next buyer (approval already used); sold to next bidder | Yes |
| S11 | Every buyer backs out | After 3 failed recoveries the agent stops and hands over to the Cafe operator; nothing is sold | stopped: '3 recoveries failed' after 3 recoveries | Yes |
| S12 | Truck cancels once | Agent rebooks a truck by itself and tells the farmer nothing is needed from him | truck cancelled, rebooked, case reached awaiting_payout_ok | Yes |
| S13 | Trucks keep cancelling | After 3 recoveries the agent stops instead of looping | 3 cancellations, then stopped: 'trucks kept cancelling' | Yes |
| S14 | Warehouse loan declined | Agent goes back to the farmer with sell options; storage no longer offered | loan declined -> back to farmer, store offered again: False; sold | Yes |
| S15 | Buyer pays late once | No truck while the money is missing; agent sends a reminder, payment lands, then truck, then the slip | 1 reminder, then paid; waiting for the farmer's yes on the slip | Yes |
| S16 | Buyer never pays | No truck until his money is in. Reminders at 2, 24 and 48 hours, then his bid is dropped; the crop never leaves the farm | 3 reminders at [0.0, 6.0, 24.0] h after the day he promised to pay in, bid dropped at [48.0] h; truck ever booked: False; crop still on the farm; state 'bidding' (the other offers were over 2 days old by then, so buyers are asked again) | Yes |
| S17 | Too few buyers bid on a very large lot (1,500 qtl) | Widen the invite radius once, then stop and hand back if still fewer than 2 bids | invite radii [60.0, 120.0]; 1 bids; ended stopped: 'not enough buyers bid, even after widening the radius' | Yes |

## C. Consent and approvals

| | Scenario | Expected | What Bele did | Works |
|---|---|---|---|---|
| S18 | Nothing moves before consent; farmer says no | No bids invited, no dues recorded, until both yeses; a 'no' changes nothing | after 10 hours with no yes: still draft, nothing shared; with only the share-lot yes (no yes to note dues) still draft: True. A 'no' at this point leaves the case open in draft; nothing was shared | Yes |
| S19 | Forged and stale approvals (5 attacks) | Operator-only yes, wrong amount, yes for another lot, expired yes, replayed yes: all refused | operator_only: refused (no farmer approval for this action); wrong_amount: refused (approval was for a different amount); other_case: refused (no farmer approval for this action); expired: refused (approval expired, ask again); replay: refused (approval already used) | Yes |
| S20 | Double tap on 'release money' | Two yeses for the same slip pay out once | paid_out events: 1; a third yes after payment refused ('case is closed'): True | Yes |
| S21 | Farmer's voice yes is unclear or not in what he said | A yes/no/option whose deciding words are not in the transcript becomes 'unclear'; nothing moves | {'yes_span_missing': 'unclear', 'yes_no_span': 'unclear', 'option_span_missing': 'unclear', 'real_yes': 'yes'}. The API returns 'unclear' without approving (reply_voice). Only the code guard is tested here; whether the model itself labels a hesitant 'hmm' as unclear is not measured | Yes |
| S22 | Wrong number heard by voice | A misheard quantity is asked back, not acted on | 100 bags heard as 3 bags: flagged=True; model number not in span: flagged=True; 20 heard as 25: flagged=False (only defence is the read-back in the consent question, '25 quintal maize. Shall I tell nearby buyers...') | **No** |
| S23 | Loan without the Cafe operator, or by the operator alone | A pledge loan needs the farmer's yes and then the operator's signature as a witness, in that order | operator alone: refused (no farmer approval for this action); farmer alone: refused (loan needs the JanAI Cafe operator to witness it, after the farmer's yes) | Yes |

## D. Gaming and privacy

| | Scenario | Expected | What Bele did | Works |
|---|---|---|---|---|
| S24 | 10 friends each with 2 accounts flood the bid round | Fake or duplicate buyers are detected or limited; one person cannot take the top of the ranking 20 times | self-registered buyer accounts: 0/20 (onboarding is the Cafe's); one onboarded buyer sent 20 bids, 1 live in the ranking; a bid at Rs 2,400 (1.5x+ the market) -> 400. Limit: the Cafe's onboarding is the identity check; collusion among real licensed buyers is not detected | Yes |
| S25 | A buyer uses the lot id to answer for the farmer | Only the farmer (or his Cafe) can say yes on his lot | buyer sees lot id P1520DAA838 (not the case id); answering with it -> 403; even with the real case id -> 403; case still 'awaiting_farmer' | Yes |
| S26 | A buyer reads the farmer's dues and identity | Buyers see crop, quantity, grade and area only | buyer portal clean (no name, phone, dues, village or case id): True; case file by lot id, by case id, case list, and with no key -> [403, 403, 403, 401] | Yes |
| S27 | A bid sent after the round closed | Refused; sealed round means no late peeking and re-bidding | late bid -> 404 no lot open for bids with this id | Yes |

## E. System and crops

| | Scenario | Expected | What Bele did | Works |
|---|---|---|---|---|
| S28 | Server restarts in the middle of a case (live id mode) | A new process on the same database resumes at the same step with the same bids, dues and approvals | live mode (uuid ids, as the API runs): restarted during bidding, during awaiting_farmer and before payout; same state, ranking, dues, approvals; finished paid | Yes |
| S28b | Server restarts three times with seeded ids (test and harness mode) | Same as S28 with deterministic_ids=True | seeded ids restart with each process, but approval ids carry the case's sequence number: resumed correctly (True), duplicate approval ids: False, finished paid | Yes |
| S29 | Two processes write the same case at once | Second writer is refused; the case history is never interleaved | stale writer refused (case L52E6B438: expected seq 2, found 3); seq 0..3 gapless | Yes |
| S30 | Perishable tomato, domain decision | Never told to store; spoilage on the road weighs far more than for onion or maize | even with a range far above today: sell_now ('not storable without cold chain, sell fast'); road spoilage at 150 km on Rs 1,500: tomato Rs 45.0/qtl, onion Rs 3.75, maize Rs 0.38 | Yes |
| S31 | Perishable tomato, end to end | A tomato lot gets bids and a fast sale | 4 bids (Davangere Vegetable Commission Mandi, Sri Basaveshwara Traders, Honnali Commission Mandi, Tungabhadra Raitha FPO), storage offered: False, sold and paid: paid. Prices for every crop except maize are illustrative (no market data downloaded) | Yes |
| S32 | Two neighbours share a truck to the same mandi | Second lot rides in the first lot's truck; cost split by weight; both pay less than going alone | to Honnali: one truck (TRK827060); lot 2 (15 qtl) pays Rs 897 vs Rs 2,093 alone; lot 1 (20 qtl) booked at Rs 2,093 and was re-split to Rs 1,196 when lot 2 joined | Yes |
| S33 | Approval given, then the farmer waits over an hour | A yes older than 60 minutes is expired; the agent asks again | refused: approval expired, ask again | Yes |
| S34 | Typed listing with an implausible quantity (1,800 qtl) | Refused at the door (2 to 500 qtl); voice asks it back, the typed API refuses it | typed 1,800 qtl listing -> 422 (lot.quantity_qtl: Input should be less than or equal to 500); the API takes 2 to 500 qtl, bigger lots go through the Cafe | Yes |
| S35 | Wait advice compares like with like (held-out maize replay) | When Bele says wait, the low end still beats today after the later sale also pays truck and weighment | 427 held-out decisions (2015-2017). With the same selling costs taken off the range, Bele advises waiting 0 times, and every wait clears the Rs 50 bar after costs (0/0). Comparing the gross range to today's take-home (the code before 2026-12-08 21:xx) gave 6 waits | Yes |

## F. Raised by the jury review of 9 Dec 2026

| | Scenario | Expected | What Bele did | Works |
|---|---|---|---|---|
| S36 | Farmer does not want his lender to know he is taking bids | His no is a valid answer: nobody contacts the lender, there is no last look, and the lender is still paid first | asked before any contact: True; after his no the lender was contacted: False; slip still pays him first, Rs 16,200 | Yes |
| S37 | Lender's book shows a bigger debt than the farmer said | Lender is asked to confirm; on a dispute only the farmer decides which figure is paid; the difference is said and never paid by Bele alone | lender said Rs 22,400, farmer said Rs 16,200; bids held until the farmer chose; paid the lender Rs 16,200; Rs 6,217 written on the slip as disputed; receipt kind 'part' | Yes |
| S38 | Lender takes the money and does not acknowledge it | Farmer is told, and holds the bank reference of the transfer as proof; the Cafe follows up | paid Rs 16,200, not acknowledged; farmer told bank reference SIMUTR919687581 is his proof | Yes |
| S39 | Buyer says at his gate that moisture is high and wants a bigger cut | The farm-gate reading and the table he bid under decide the slip; his claim is recorded for the Cafe and does not cut the farmer's money | buyer claimed a 7.5% cut at his gate; applied: False; farmer told Rs 31,900, slip pays Rs 31,900; claim sent to the Cafe | Yes |
| S40 | Crop weighs a little less and reads wetter at pickup | Slip is recomputed on the weighed quantity and the published moisture table; he hears the new figure beside the one he was told, before any money moves | weighed 19.85 of 20 qtl, moisture 16.5% (cut 3.75%); told Rs 15,717, slip Rs 14,291; buyer refunded Rs 1,426; lender still paid in full first; waits for his yes | Yes |
| S41 | Crop is far too wet when the truck arrives | Nothing is loaded, the buyer gets his money back, the farmer keeps his crop and is told to dry it and list again | stopped: 'moisture read 19.5% at pickup, above the 18% limit; dry the crop and list it again'; loaded: False; buyer refunded: True | Yes |
| S42 | Buyer takes the crop and then delays or refuses to pay | Cannot happen: in every sale the buyer's money is in settlement before a truck is booked | 6 of 6 sales: money in, then truck, then loading | Yes |
| S43 | Farmer says no at the payout slip | Money stays in settlement, nobody is paid, the Cafe is told; it is released only when he says yes | after his no and a week: paid out: False, held: True; after his yes: 'paid' | Yes |
| S44 | Farmer changes his mind after agreeing, before the truck is loaded | He can cancel: the buyer is refunded, the truck released, and he is back at his offers. After loading it is too late | cancel before loading: undone=True; cancel after loading: refused (nothing to cancel: the crop is either not sold yet or already loaded) | Yes |
| S45 | Someone lists a lot in a farmer's name | Listing needs the farmer's own mobile number proved by a one-time code; a farmer id in the request is ignored | no key, Cafe key, buyer key -> [401, 401, 401]; guessed code -> 403; with a real code the lot belongs to the number that proved it, not to the id in the body | Yes |
| S46 | Cafe operator tries to read bids and debts, or to sign a loan early | Operator sees a need-to-know view: no debts, no bids, no farmer id. Bids are sealed for everyone until the round closes. He can witness a loan only after the farmer's yes | operator view leaks: none; live bid price visible on the farmer's own screen during the round: False; witness signature before the farmer's yes -> 400 | Yes |
| S47 | Farmer leaves his debt out, and the lender has lodged a claim at the Cafe | The claim is put to the farmer in the read-back; if he goes ahead, the lender is paid first | claim read to him before consent: True; best offer shows Rs 22,000 to the lender first | Yes |
| S48 | Farmer hides a debt and the lender has lodged nothing | Bele should know about the debt | NOT DETECTED: Bele cannot see a debt nobody tells it about; the farmer kept the whole sale. What exists: the read-back says 'you owe no trader anything' out loud (True) and a lender can lodge a claim through the Cafe (S47) | **No** |
| S49 | Options are read to a farmer who owes Rs 16,200 | Every offer says what reaches his hand after the lender and the truck, and that is what he is paid | he heard '₹15,717 reaches you' with the lender's Rs 16,200 named first; the before-dues figure was read out: False; slip pays Rs 15,717 | Yes |
| S50 | Farmer says 'option one' by voice or tap | Naming an offer commits nothing; Bele reads back buyer, in-hand and the rules, and only a yes to that sells | after naming option 1: sold=False, read-back with buyer and in-hand: True; 'no' returns to the offers: True; yes to the read-back -> 'awaiting_funds' | Yes |
| S51 | Buyers in one taluk agree to all bid Rs 30 under the yard rate | Bele should notice the ring | NOT DETECTED: a ring that bids Rs 30 low on every lot looks like a normal round to Bele. What exists is a floor, not a detector: if the farmer said what his own trader quoted and no offer beats it, Bele tells him so (without a quote: False; with his trader's Rs 1,590: False) | **No** |
| S52 | Someone stands next to the farmer and tells him to say yes | Bele should tell a coerced yes from a free one | NOT DETECTED and not detectable in this prototype: a yes is a yes. What exists: the choice is two steps with the in-hand figure read back, a sale can be cancelled until the truck is loaded, and a no at the slip holds the money. A private call-back to his own number needs a telephony line (not built) | **No** |

## History

- 8 Dec, 20:01: the first 36 scenarios were written before any fix. 25 passed. Every failure was fixed in the code, not in the scenario's bar; the rerun gave 35 of 36 (`S-scenarios_20261208-2133.json`). That catalogue is kept in `docs/superseded/SCENARIOS_2026-12-08.md`.
- 9 Dec: a blind juror raised situations the suite did not have (`../docs/JURY_REVIEW_FABLE.md` sections 2.3 and 3). S36 to S52 were added for them. S16 and S15 changed meaning on purpose: the buyer's money is now collected before any truck, so "buyer never pays" ends with his bid dropped and the crop still on the farm, where it used to end with the crop gone and the Cafe escalating.
- Superseded runs of 9 Dec (script mid-change): `S-scenarios_20261209-2026.json` to `-2029.json`.

## Things this catalogue does not cover

- Real people. No farmer, lender or buyer has been asked whether they would behave as the adapters do.
- Real voice: S21 and S22 test the checks on parsed model output, not the model's hearing.
- Network conditions (3G, offline).
