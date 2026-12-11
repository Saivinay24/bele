# Jury Q&A (prepared answers)

Grouped by the judging rows in the brief: technical (architecture, quality of AI, working prototype, innovation) and entrepreneurial (problem relevance, market, business model, scalability, job creation). Every number here is in `evidence/` (index: `evidence/README.md`). A **Careful** line marks where a judge can still push and what the honest answer is. Rewritten 9 Dec after a blind juror scored the prototype 45.5 out of 70 (`../../docs/JURY_REVIEW_FABLE.md`); the first section is the questions that review raised.

---

## The hard questions (from the 9 Dec review)

**Has any farmer, trader or buyer used this or been asked?**
No. Not one. The idea comes from a farming family's own experience of how selling works; that is background, not field work. The six field questions in the brief are still unanswered by us, and `docs/HUMAN_TODO.md` lists exactly who we will ask and what. Every counterparty in the prototype is simulated and labelled.

**Your crop leaves before the buyer pays?**
Not any more. The buyer pays into settlement first; only then is a truck booked. If his money is not in on the day he promised, he gets reminders 2, 24 and 48 hours later and then his bid is dropped. The crop never left the farm, and the farmer can cancel until it is loaded. The harness checks this on every lot (rule I10, 0 violations in 200), and a scenario where the buyer never pays ends with the farmer back at his offers (S16, S42).

> **Careful:** settlement is simulated. Holding a buyer's money needs a bank or a licensed escrow partner, and we have none. A buyer who pays in 7 days means a farmer who waits 7 days with his crop at home; the ranking prices that wait, but it does not put cash in his hand today.

**The buyer will cut the price at his gate. "17% moisture, Rs 120 less."**
Weight and moisture are read at the farm gate before loading, with the farmer present, and the slip is computed from that reading and a table every buyer saw before he bid (for maize: priced for 14%, 1.5% off per point above, not loaded above 18%). A bigger cut claimed later at the buyer's gate is recorded as a dispute for the Cafe and does not change the farmer's money (S39). If the crop reads short or wet at his own gate, the slip changes, he hears the new figure beside the one he was told, and nothing is paid until he says yes (S40).

> **Careful:** the 1.5% a point is our assumption, the weighbridge and meter are simulated, and no real buyer has agreed to bid this way. If buyers will only bid on what they have assayed themselves, this rule does not survive and pooling to a truckload with one assay comes first.

**The trader never agreed to any of this. He will say Rs 9,000 is still due.**
He is a party now. If the farmer allows it, Bele shows him the figure and he confirms it or answers with his own. If his book says more, only the farmer decides which figure the sale pays; the difference is written on the slip as disputed and Bele does not pay it (S37). After payment he acknowledges it, in full or in part; if he does not, the farmer holds the bank reference as proof (S38).

> **Careful:** a receipt does not make him lend seed next June. Next-season credit is not solved. And all of this is a simulated lender: nobody has asked a real one.

**You tell his lender he is shopping around.**
Only if he says yes, to a question asked on its own: "May I tell Manjunath that you are taking prices from other buyers?" If he says no, nobody contacts the lender, there is no last look, and the lender is still paid first from the sale (S36, harness rule I9).

**A last look means nobody sends their best bid.**
That is the known flaw of a right of first refusal and we do not have data to size it. What we did: buyers are told before bidding whether a last look applies to that lot, the lender must match on what reaches the farmer's hand, not on a headline price, and the farmer can switch it off. Our simulated buyers do not shade their bids under a last look, because inventing that effect would be a guess.

**The farmer just says he has no debt and keeps the money.**
He can, and Bele cannot see a debt nobody tells it about; that is scenario S48 and it is recorded as a failure. Two things exist: when he mentions no debt, Bele says "I have noted that you owe no trader anything" aloud, and a lender can lodge a claim through the Cafe, which is then put to the farmer before he can list (S47).

**Does he hear what he will actually get before he says yes?**
Yes. Every offer ends on the figure that reaches his hand after his lender and the truck: "Manjunath gets ₹16,183 first. Truck ₹1,500. ₹14,017 reaches you, the same day." Naming an offer sells nothing; Bele reads back the buyer and that figure and asks "Shall I confirm this sale?". The debt itself is read back in full before anything starts: amount, rate as rupees per hundred per month, months, and today's total. The harness checks that what he was told is what he was paid, less only a weighed shortfall or the published moisture cut (rule I8).

**Is the Cafe operator the new commission agent?**
He is paid per lot, so the design keeps him away from the two things he could trade on. His view of a lot has no debts, no bids and no farmer id; bids are sealed for everyone until the round closes; he cannot answer for a farmer; and on a loan he signs as a witness after the farmer's own yes, not as a guarantor (S46, 8 HTTP probes).

**Why is Karnataka's own platform not in your pitch?**
It is now. ReMS has run sealed e-tendering in Karnataka's yards since 2014, so sealed bids are not our novelty. Ours is three things ReMS does not do: bids at the farm gate before the crop moves, the lender cleared inside the sale, and offers ranked by what reaches the farmer. Where the yard tender would pay him more, that is where the lot should go.

**Commission agent or village trader: which one is "the trader"?**
Both exist. In a regulated yard the commission agent who lent the money does not quote a price; the lot is tendered at his shop and his hold is on where the farmer sells, the deductions and the payment day. At the farm gate the village trader who lent the money also buys, and he does set the price. Bele treats both the same way, as a lender to be confirmed, paid and receipted, and the price comes from other buyers' bids either way. We have not yet asked which of the two is more common around Davangere.

**Is paying an informal lender's interest through a platform legal?**
We do not know. Karnataka has a Money Lenders Act, a law against exorbitant interest, and a 2025 Act against coercive recovery by unregistered lenders. Bele pays only what the farmer himself states and confirms and recovers nothing by itself, but whether that is acceptable needs counsel. It is the biggest open question in `docs/BUSINESS.md`.

**So what have you not solved?**
Next-season credit. Who holds the money. The licences. Same-day cash. The size of the debt discount. A buyers' ring. A coerced yes. A phone-call channel for the farmer without a smartphone. All in `GAPS.md`.

---

## Technical: architecture

**Is this really agentic, or a chatbot with buttons?**
It runs a goal across days: hears the lot, reads it back, asks about the lender, runs a bid round, gives the lender a last look if allowed, decides sell or store, waits for the buyer's money, books the truck, weighs, settles. Each step is a state in a state machine over an append-only case file. When offers go stale it asks buyers again; when too few bid it widens the radius once; when a truck cancels it rebooks; when a loan is declined it falls back to selling; when the buyer's money is late it reminds him 2, 24 and 48 hours on and then drops his bid. 200 harness lots with 175 injected failures, 0 violations of 11 rules.

> **Careful:** after a buyer backs out, Bele goes back to the farmer with the remaining options and needs a fresh yes (S10). It never sells to the next bidder on his old yes. That is on purpose.

**What stops it from selling without the farmer?**
Two locks. First, who: a farmer proves his mobile number with a one-time code before he can list (SMS simulated), and the lot gets its own signed key; only that key can say yes on it. The Cafe operator's key can witness a loan after the farmer's yes but cannot say yes for him. Buyers see a public lot id that opens nothing. Second, what: every yes is bound to that case, that action and that exact amount, used once, within 60 minutes. Choosing a buyer is two steps: name the offer, then confirm the read-back. 557 of 557 replayed, expired, wrong-amount, other-lot and operator-only approvals were refused inside the agent, and 84 of 84 attacks on the live HTTP API were held.

> **Careful:** the key is bound to a phone number, not to a person's voice. A son who holds the phone can answer. The payee name registered with the number is read on the slip, and that is all.

**Can anyone call your API and say yes for the farmer?** *(new)*
No. Without his key the server answers 401; with a buyer's, the Cafe's, another farmer's or a forged key, 403, and the case does not move (`evidence/H-http_20261209-203936.json`). Listing a lot in someone else's name fails the same way: the farmer id comes from a key issued against a one-time code, never from the request. The blind evaluation found this hole on the first version and it is the first thing we fixed (HONEST_LOG 17).

> **Careful:** in demo mode (`BELE_DEMO=1`) the one demo screen is handed the Cafe and a buyer key so the whole story fits on one laptop. Anywhere real it runs without that flag.

**What happens if the server dies in the middle of a sale?** *(new)*
Nothing is lost. Every step is an event in an append-only log and the state is rebuilt from it (`agent/case.py`, `fold`). We restarted the server during the bid round, while waiting for his choice, and before payout, and it finished the sale (S28). Two processes writing one case at once: the second is refused, the history is never interleaved (S29). The demo clock offset is persisted too, so a restart does not reopen expired offers.

**Why your own state machine and not Lyzr, as the idea form said?** *(new)*
Because the thing that must be provable is "no money moves without a bound yes", and a plain state machine lets a harness check eight invariants on every case (`eval/agent_harness.py`, I1 to I11), including that what he was told reaches his hand is what he was paid, that the lender was never contacted without his yes, and that no truck moved before the buyer's money: 0 violations over 200 lots.

## Technical: quality of AI

**Where is the LLM, and why not let it decide?**
Only in perception: turning a Kannada voice note into fields, and a reply into yes / no / option. Money decisions are deterministic code with tests, and every message about money comes from a Kannada template with the exact numbers. An LLM never writes an amount the farmer hears.

**Your forecast barely beats "same as last week."**
Worse than that at short horizons, and we say so: "same as last week" is slightly better at 1 and 2 weeks, they tie at 4, the model wins at 8. We do not sell a point forecast. We sell an honest range: the raw model's 80% band held only 76 to 80% of the time, ours holds 81 to 85% on years it never saw.

**So does "wait" ever pay?** *(new)*
On the held-out years, Bele never said wait: 0 times in 427 decisions. It only says wait when even the low end of the range, after the same selling costs as today plus rent, shrinkage and loan interest, beats today's take-home by ₹50 a quintal, and on 2015 to 2017 maize that never happened. Always storing 8 weeks would have lost ₹18.1 a quintal. So the timing value we can show is refusing a bad wait. An earlier version said wait 6 times with 5 paying off; that came from comparing a gross future price to a net price today, and we withdrew it (HONEST_LOG 18).

> **Careful:** the demo can still show the store path, because the demo forecasts from the last real week in the data (June 2017) and some lots clear the bar there. Say so if asked; do not imply waiting usually pays.

**How do you know the 80% range is honest?** *(new)*
The widening is fitted only on 2012 to 2014 forecast origins and measured once on 2015 to 2017, 549 forecasts per horizon over 9 Karnataka maize markets: 84.7 / 82.0 / 81.1 / 82.9% at 1 / 2 / 4 / 8 weeks. The raw model's own numbers sit next to it, 79.6 / 78.3 / 76.7 / 76.5%. Method: split conformal on the quantile band (`forecast/model.py`, `fit_calibration`).

**Was the ₹50 "wait" margin tuned on the test years?** *(new)*
No. It was not tuned at all: every margin from ₹0 to ₹200 ties on the calibration years, so it is a stated prudence margin, not a fitted number (`docs/PARAMETERS.md`).

**Voice accuracy?**
Not measured on people. The test audio is synthetic speech, made and heard by the same vendor, so it is cleaner than any farmer in a field. The last completed run is partial: 22 of 30 notes errored on overload and quota; of the 8 that ran, 6 were fully right and crop and quantity were right in all 8. A rerun on 9 Dec hit the speech quota again. What we fixed after the review: the two misses on that run were both on the debt ("two and a half rupees" heard as "two", and a ₹5,000 debt left out) and nothing flagged them. Now a rate that does not match the words is flagged, a debt mentioned in the words with no field filled is asked about, bags with no weight are asked back instead of assumed at 100 kg, and number words from 1 to 99 are grounded (the table had 25 words). And the read-back now really carries the rate and the months. No voice accuracy percentage is claimed until real recordings are scored.

> **Careful:** a plausible mishearing like 20 heard as 25 passes every check; only the read-back catches it (S22, the one scenario that still fails).

**Why Gemini and not Sarvam or AI4Bharat, as the idea form said?** *(new)*
One provider for listening and speaking kept the prototype to one key and one failure mode. The listening layer is behind one class (`voice/gemini.py`), so a Sarvam or IndicConformer listener is a swap. We have not measured speech error on IndicVoices; it is in `GAPS.md`.

## Technical: working prototype

**Everything outside is simulated. What is real?**
Real: the voice understanding, the forecast on real Agmarknet data, the ranking, the settlement maths, the approval gates, the role keys, the case file, the UI. Simulated and labelled on every response: buyers, trader, truck, warehouse, bank, payment. The adapters are one file; swapping in e-NAM buyers or an eNWR lender touches that file only.

**Data is from 2017?**
The public mirror ends there; fresh data needs a data.gov.in key, which is a signup. The pipeline reads the official Agmarknet export format already.

**What did you test that does not work?** *(new)*
We wrote 36 real-life scenarios before fixing anything; 25 passed then. A blind juror then raised situations we had missed, and we added 17 more. Today 49 of 53 pass (`docs/SCENARIOS.md`). The four that fail are things Bele cannot do, kept in the suite on purpose: a number misheard as another plausible number, a debt nobody declares, a buyers' ring, a coerced yes. A blind evaluation by an agent that had not seen the code found 12 more holes, the worst being no login at all; all are fixed and each has a test or a probe.

**What if he owes more than the crop is worth?** *(new)*
He hears it before he chooses: "you owe Manjunath ₹64,734; this sale will not clear all of it", and the offer itself says ₹0 reaches him. If he still sells, the lender gets everything after the truck and the slip says aloud how much is still owed (S04). If he says no at the slip, the money is held in settlement and the Cafe is told; it is never released without him (S43).

**Does it work for tomato?** *(new)*
Yes, end to end: four vegetable buyers bid, tomato is never told to store, and it is sold and paid (S31). Its road spoilage is about 12 times onion's (S30). Tomato, onion, potato, ragi and tur run on illustrative prices, labelled as such; only maize has real price history.

## Technical: innovation

**The trader he owes will just refuse.**
He may. What Bele offers him: the figure he confirms is paid first from the sale, the same day the buyer's money is released, and, if the farmer allows it, one chance to match the best bid on what reaches the farmer's hand. What he loses is the tied sale, and for many lenders that, not the interest, is the point of lending. We have not asked a lender. If lenders refuse, plan B needs no consent from them: the farmer says no to telling him, or a warehouse loan clears him.

**Isn't this just another mandi price app?** *(new)*
Price apps assume the farmer can take the best price. He cannot while he owes the trader. Bele's new piece is match or release: the debt is settled from the sale, to the paisa, so the farmer is free to take the best bid. In our scan of 7 public PS 6.1 repos (`../research/DEEP_6_1.md` section 1), none had competitive bidding on the lot, a debt-settlement mechanism, or coverage-tested ranges.

**What if 10 friends each make 2 accounts and bid?** *(new)*
They cannot make the accounts: only the Cafe can onboard a buyer, so 0 of 20 self-registrations got through (S24). An onboarded buyer keeps one live bid per lot however many he sends, a bid outside 0.6 to 1.5 times the market is refused, bids are sealed, and a late bid is refused (S27).

> **Careful:** collusion among real, licensed buyers is not detected. The production answer is a verified buyer (e-NAM licence or GST number) and a small refundable deposit lost on backing out.

## Entrepreneurial: problem relevance

**How much more does the farmer get?**
From choosing where to sell, on real maize prices for 2015 to 2017: ₹16 to ₹37 a quintal on realistic assumptions, which is ₹327 to ₹736 on a 20 quintal lot, and in most weeks nothing (the median is zero). ₹37 is with today's price known before the crop moves, which is what a firm bid gives him; ₹16 is on week-old prices, where he does worse than the home mandi in 11% of weeks. The ₹72 we used to lead with is a hindsight upper bound. That is well short of the ₹5,000 to ₹20,000 a cycle in the brief.

It also measures the wrong thing for our thesis: it is mandi choice, not the debt. What a farmer loses by selling to the man he owes is not in any public dataset and we have not measured it. Bele now asks him what his trader quoted and logs it beside the best bid on every lot. Until real lots exist, that number is unknown and we say so.

**Does the debt really decide where he sells?** *(new)*
More than half of small farmers' credit is informal, at a modal 36% a year (RBI study on NSSO 70th round), and commission agents charge 24 to 36% on input advances (`../research/DEEP_6_1.md`). The brief itself asks "does he owe the trader money, and does that decide where he sells?". We have not yet asked a farmer ourselves; a field visit near Davangere is in `GAPS.md`.

**Why Kannada first?**
One language done properly, with mixed Kannada-English speech and Kannada number words, beats ten done shallowly. The templates and the voice layer are per language.

## Entrepreneurial: market

**Who are the buyers, and do they exist?** *(new)*
Feed mills, starch units, FPOs and other mandis' traders are the bidders in the simulation. Whether they bid on 20 quintal they have not seen, and pay in before lifting, is an assumption we have not tested with one real buyer. If they will not, village lots have to be pooled to a truckload first, through an FPO or the Cafe; Bele shares trucks today but does not pool lots for sale.

## Entrepreneurial: business model

**Business model?**
Farmer pays nothing. Buyer pays about ₹5 a quintal won, far below a 2 to 3% commission. Lenders pay per loan sourced. The Cafe operator gets a share of every lot. Fees are assumptions to test in a pilot; see `docs/BUSINESS.md`.

**Why would a buyer pay?** *(new)*
He gets graded, consented supply from many farmers without a commission agent. On a 20 qtl lot the ₹5 fee is ₹100, against ₹640 to ₹960 at a 2 to 3% commission. The kill test is in `docs/BUSINESS.md`: if buyers only bid when the fee is zero, the model fails.

## Entrepreneurial: scalability

**Can it go beyond maize and Karnataka?** *(new)*
Adding a crop is one row of crop costs (`constants.py`, `CROPS`), its price history through the same loader, and the same backtest; six crops already run end to end. Adding a language is one template file and the listening prompt. Adding a real buyer, transporter or lender touches only the adapter file. What is measured on real prices today is maize in 9 Karnataka markets; nothing else is claimed.

**Will it run at volume?** *(new)*
API steps are under 27 ms p95 and a Chronos-2 forecast is 35 ms per mandi after a 7 s one-time load, cached per mandi (`P-latency_20261209-203956.json`, M4 laptop). Storage is SQLite behind SQLAlchemy; Postgres is a URL change.

## Entrepreneurial: job creation

**Where are the jobs?** *(new)*
The JanAI Cafe operator: he onboards buyers, witnesses loans, lists lots for farmers who cannot use the phone (flagged, and every yes still needs the farmer's own number), and takes the case when Bele stops. At 40% of the buyer fee and 10 lots a day in harvest weeks, that is about ₹400 a day in the village (an assumption in `docs/BUSINESS.md`, to test in a pilot).
