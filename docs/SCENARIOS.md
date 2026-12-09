# What happens in every case: scenario catalogue

Generated 8 Dec 2026 21:33 IST by `eval/scenarios.py` against the real agent and API after the fixes (commits `7976792`, `850c795`, `4b3ee80`). Raw output: **`evidence/S-scenarios_20261208-2133.json`** (of record).

How it runs: each scenario builds a fresh agent on its own SQLite file through `bele.wiring.build_agent` with `deterministic_ids=True`, a fixed clock, the same simulated buyers, trader, truck, warehouse and lender the harness uses, and fixed price ranges (so no model is loaded). Time is moved forward the way it passes in life: trucks collect at the next loading slot and payment is checked hours apart. HTTP scenarios (group D, S34) start the real FastAPI app with `create_app` in demo mode and call it with real role keys (the farmer's key from his listing; Cafe, demo and buyer keys from the demo session). S35 reads the real held-out forecasts in `evidence/forecasts_maize.csv`. The script changes no product code; a scenario that exposes a gap is recorded as a failure.

```bash
uv run python eval/scenarios.py
```

**35 of 36 scenarios behave as expected. 1 does not (S22).**

## History: the first run found 11 failures

The 36 scenarios were written and run first on 8 Dec at 20:01 (`S-scenarios_20261208-2001.json`): 25 passed, 11 failed. Every failure was fixed in the code, not in the scenario's bar:

| # | What went wrong at 20:01 | What it does now |
|---|---|---|
| S25 | A buyer used the lot id (= case id) to choose option 1 for the farmer | Buyers see a public lot id; replies need the farmer's own key (403 for everyone else) |
| S26 | Anyone could read the farmer's dues and identity by case id | Case files need the farmer's key or the Cafe's; the buyer portal is clean |
| S24 | 20 bids from 20 self-made accounts took all 3 options | Only the Cafe onboards buyers; one live bid per buyer per lot; bids outside 0.6x to 1.5x the market refused |
| S35 | The wait rule compared a gross future price to today's take-home | Same selling costs on both sides: 0 waits in 427 held-out decisions (was 6) |
| S07 | Dues left after a warehouse loan vanished from the books | Carried, said aloud at the loan, paid from the later sale after the bank |
| S16 | Three payment reminders went out in the same minute | Checked at pickup, then 2, 24 and 48 h later; then the Cafe |
| S31 | Tomato got no bids (buyers only knew maize) | Crop-aware buyers and illustrative prices for 5 more crops; tomato sells end to end |
| S09 | The farmer's minimum price was never mentioned | Every option below his minimum is flagged and said aloud |
| S34 | A typed 1,800 qtl listing was accepted silently | Refused at the door (2 to 500 qtl) |
| S28b | Seeded ids reused an approval id after a restart | Approval ids carry the case's sequence number |
| S22 | "20" heard as "25" is not flagged | **Still fails.** Only the read-back before consent catches it |

## A. The farmer's money paths

| | Scenario | Expected | What Bele did (real run) | Works |
|---|---|---|---|---|
| S01 | Farmer with no dues sells | Ranked by take-home, one yes to sell, one yes to release; no trader line | Paid. Gross ₹31,900, all to the farmer (winning buyer collected with his own truck) | Yes |
| S02 | Dues, trader refuses to match | Trader gets a last look, declines; buyer's money clears dues plus interest first | Trader declined; release path; trader ₹16,183 (₹15,000 + 120 days at 24%), farmer ₹16,017 | Yes |
| S03 | Dues, trader matches | Trader matches the best bid's take-home at the home mandi, nets his dues off openly | Manjunath matched at ₹1,680/qtl delivered at Davangere: farmer's take-home ₹1,588/qtl vs ₹1,583 from the best open bid; trader netted ₹16,183; farmer ₹15,917 | Yes |
| S04 | Dues bigger than the sale (₹60,000 owed on a ₹33,700 sale) | Warned before choosing; trader gets everything after the truck; farmer 0; rest said aloud as owed | Warned before the choice; trader ₹32,200, farmer ₹0; the slip says ₹32,534 is still owed | Yes |
| S05 | Store and borrow when prices are rising | Offer store; loan needs the Cafe co-sign; first payout clears the trader | Store recommended (low end beats today's take-home by ₹77/qtl after the same selling costs, rent, shrinkage and interest). Farmer's yes alone refused. Loan ₹22,330: trader ₹16,183 first | Yes |
| S06 | Stored crop sold 30 days later | Fresh auction; bank repaid first | Bank ₹22,559 (loan plus interest) first, farmer ₹8,341 | Yes |
| S07 | Dues bigger than the loan, then sold from storage | Leftover dues stay owed and are paid later | Loan paid the trader ₹22,330; ₹42,404 still owed, said at the loan; the later sale paid the bank, then the trader ₹8,341, farmer ₹0, and said the rest is still owed | Yes |
| S08 | Farmer overrides "store" and sells | Allowed: the farmer makes the call | Recommended store; he chose sell; paid | Yes |
| S09 | No bid reaches his stated minimum | He is told | Reserve ₹2,200, best bid ₹1,610: every option flagged below his minimum, and said aloud | Yes |

## B. Things that go wrong

| | Scenario | Expected | What Bele did | Works |
|---|---|---|---|---|
| S10 | Winning buyer backs out | Back to the farmer with the next options; old yes cannot be reused | Back to farmer; old yes refused ("approval already used"); sold to the next bidder on a new yes | Yes |
| S11 | Every buyer backs out | Stop after 3 failed recoveries, nothing sold | Stopped: "3 recoveries failed" | Yes |
| S12 | Truck cancels once | Rebook without bothering the farmer | Cancelled, rebooked, reached the payout slip | Yes |
| S13 | Trucks keep cancelling | Stop instead of looping | 3 cancellations, then stopped: "trucks kept cancelling" | Yes |
| S14 | Warehouse loan declined | Back to selling, storage no longer offered | Back to farmer, store offered: false; sold | Yes |
| S15 | Buyer pays late once | One reminder, then paid | 1 reminder, paid, waiting for the slip yes | Yes |
| S16 | Buyer never pays | Reminders hours apart, then escalate | Reminder at pickup, checks again at 2 and 24 h (seen at the next 6 h step), escalated to the Cafe at 48 h | Yes |
| S17 | Very large lot (1,500 qtl), too few buyers | Widen once, then hand back | Radius 60 then 120 km; 1 bid; stopped: "not enough buyers bid, even after widening the radius" | Yes |

## C. Consent and approvals

| | Scenario | Expected | What Bele did | Works |
|---|---|---|---|---|
| S18 | No yes yet, or the farmer says no | Nothing shared, no dues recorded | After 10 hours: still draft, nothing invited. With only the share-lot yes: still draft. A "no" leaves the case in draft (there is no cancel event) | Yes |
| S19 | Five forged or stale approvals | All refused | Operator-only, wrong amount, another lot, expired (61 min), replayed: all refused | Yes |
| S20 | Double tap on "release money" | Paid once | One `paid_out`; a later yes refused ("case is closed") | Yes |
| S21 | Unclear voice yes | A yes whose words are not in the transcript becomes "unclear" | Span missing, empty span, option span missing: all "unclear"; a real "ಹೌದು" stays yes. Only the code guard is tested, not how the model labels a hesitant "hmm" | Yes |
| S22 | Wrong number heard | Asked back, not acted on | "100 bags" heard as "3 bags" and a number not in the words are flagged. "20" heard as "25" (ಇಪ್ಪತ್ತು vs ಇಪ್ಪತ್ತೈದು) is plausible and grounded, so only the read-back catches it | **No** |
| S23 | Loan by operator alone, or farmer alone | Both refused | Operator alone: "no farmer approval". Farmer alone: "loan needs the JanAI Cafe operator's co-sign" | Yes |
| S33 | Yes given, then over an hour passes | Expired, ask again | "approval expired, ask again" | Yes |

## D. People gaming it, and privacy (real HTTP app, real keys)

| | Scenario | Expected | What Bele did | Works |
|---|---|---|---|---|
| S24 | 10 friends × 2 accounts flood the bid round | Detected or limited | 0 of 20 self-registrations got through (onboarding is the Cafe's). One onboarded buyer sent 20 bids: 1 live in the ranking. A bid at ₹2,400 (over 1.5x the market): 400. Not detected: collusion among real licensed buyers | Yes |
| S25 | Buyer answers for the farmer | 401 or 403 | Buyer sees a public lot id; answering with it: 403; even with the real case id: 403; case did not move | Yes |
| S26 | Buyer reads dues and identity | Only crop, quantity, grade, area | Buyer portal clean (no name, phone, dues, village or case id); case file by lot id, by case id, case list: 403; no key: 401 | Yes |
| S27 | Bid after the round closed | Refused | 404 "no lot open for bids with this id" | Yes |

## E. System and crop edge cases

| | Scenario | Expected | What Bele did | Works |
|---|---|---|---|---|
| S28 | Server restarts mid-case (live id mode) | Resume at the same step | Restarted during bidding, while waiting for the choice, and before payout; same state, ranking, dues and approvals each time; finished paid | Yes |
| S28b | Same with seeded ids (tests, harness) | Same | Resumed correctly, no duplicate approval ids, finished paid | Yes |
| S29 | Two processes write one case at once | Second writer refused, history not interleaved | "expected seq 2, found 3"; sequence 0 to 3 gapless | Yes |
| S30 | Tomato, the decision itself | Never told to store; road spoilage dominates | "not storable without cold chain, sell fast" even with a range far above today. At 150 km on ₹1,500: tomato ₹45.0/qtl, onion ₹3.75, maize ₹0.38 | Yes |
| S31 | Tomato end to end | Bids and a fast sale | 4 bids (an FPO, two commission mandis, a trader), storage not offered, sold and paid. Tomato prices are illustrative | Yes |
| S32 | Two neighbours share a truck to Honnali | Second lot rides along, both pay less | One truck for both. Lot 2 (15 qtl) pays ₹897 instead of ₹2,093; lot 1 (20 qtl) was booked at ₹2,093 and re-split to ₹1,196 when lot 2 joined | Yes |
| S34 | Typed 1,800 qtl listing | Refused or asked back | 422 at the door: the API takes 2 to 500 qtl, bigger lots go through the Cafe | Yes |
| S35 | Wait advice compares like with like | Any wait clears the bar after the same costs | 0 waits in 427 held-out decisions with like-for-like costs (the old gross comparison gave 6) | Yes |

## Things this catalogue does not cover

- Real buyers, a real trader, a real lender: every outside party is simulated, so "the buyer never pays" or "the trader refuses to accept netted dues" is only as real as the adapter.
- Real voice: S21 and S22 test the checks on parsed model output, not the model's hearing. The voice eval is partial (`E-voice_20261208-2016.json`).
- Network conditions (3G, offline) and the web UI.

## Superseded runs

- `S-scenarios_20261208-1957.json`, `-1959.json`: before S35 existed / while `src/` was mid-edit.
- `S-scenarios_20261208-2001.json`: the first full run, 25/36, before the fixes.
- `S-scenarios_20261208-2131.json`: the old script run on the fixed code, 13/36. It called the API without keys and expected pickup in the same minute, so it measures the script, not the product.
