# Jury Q&A (prepared answers)

Grouped by the judging rows in the brief: technical (architecture, quality of AI, working prototype, innovation) and entrepreneurial (problem relevance, market, business model, scalability, job creation). Every number here is in `evidence/` (index: `evidence/README.md`). A **Careful** line marks where a judge can still push and what the honest answer is. Rewritten 8 Dec after the blind evaluation and the fixes (HONEST_LOG 17 to 22).

---

## Technical: architecture

**Is this really agentic, or a chatbot with buttons?**
It runs a goal across days: hears the lot, gets consent, runs a bid round, gives the trader a last look, decides sell or store, books the truck or warehouse, checks payment, settles. Each step is a state in a state machine over an append-only case file. When offers go stale it asks buyers again; when too few bid it widens the radius once; when a truck cancels it rebooks; when a loan is declined it falls back to selling; when payment is missing at pickup it reminds the buyer and checks again 2, 24 and 48 hours later, then hands the case to the Cafe. 200 harness lots with 119 injected failures, 0 rule violations.

> **Careful:** after a buyer backs out, Bele goes back to the farmer with the remaining options and needs a fresh yes (S10). It never sells to the next bidder on his old yes. That is on purpose.

**What stops it from selling without the farmer?**
Two locks. First, who: every call carries a signed key. The farmer gets a key for his own lot; only that key can say yes on it. The Cafe operator's key can co-sign a loan but cannot say yes for the farmer. Buyers see a public lot id that opens nothing. Second, what: every yes is bound to that case, that action and that exact amount, used once, within 60 minutes. Choosing a buyer needs the option named; a bare "yes" sells nothing. 451 of 451 replayed, expired, wrong-amount, other-lot and operator-only approvals were refused inside the agent, and 43 of 43 attacks on the live HTTP API were held.

**Can anyone call your API and say yes for the farmer?** *(new)*
No. Without his key the server answers 401; with a buyer's, the Cafe's, another farmer's or a forged key, 403, and the case does not move (`evidence/H-http_20261208-213106.json`). The blind evaluation found this hole on the first version and it is the first thing we fixed (HONEST_LOG 17).

> **Careful:** in demo mode (`BELE_DEMO=1`) the one demo screen is handed the Cafe and a buyer key so the whole story fits on one laptop. Anywhere real it runs without that flag.

**What happens if the server dies in the middle of a sale?** *(new)*
Nothing is lost. Every step is an event in an append-only log and the state is rebuilt from it (`agent/case.py`, `fold`). We restarted the server during the bid round, while waiting for his choice, and before payout, and it finished the sale (S28). Two processes writing one case at once: the second is refused, the history is never interleaved (S29). The demo clock offset is persisted too, so a restart does not reopen expired offers.

**Why your own state machine and not Lyzr, as the idea form said?** *(new)*
Because the thing that must be provable is "no money moves without a bound yes", and a plain state machine lets a harness check eight invariants on every case (`eval/agent_harness.py`, I1 to I8), including that what he was told an option pays is what settlement paid: 0 violations over 200 lots.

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
Partial run only: 22 of 30 notes errored because Gemini was overloaded or over quota. Of 8 synthetic phone-quality notes that ran, 6 were fully right and crop and quantity were right in all 8. The two misses were about the debt: "two and a half rupees" interest heard as "two rupees", and a ₹5,000 debt not caught at all. Our checks did not flag either; they test numbers the model reports against the words, not fields it leaves out. The read-back is where he hears it. Every heard number must appear in the words actually said, a lot outside 2 to 500 quintal or dues with no name is asked back, and the whole lot is read back before anything is shared. No voice accuracy percentage is claimed.

> **Careful:** a plausible mishearing like 20 heard as 25 passes every check; only the read-back catches it (S22, the one scenario that still fails).

**Why Gemini and not Sarvam or AI4Bharat, as the idea form said?** *(new)*
One provider for listening and speaking kept the prototype to one key and one failure mode. The listening layer is behind one class (`voice/gemini.py`), so a Sarvam or IndicConformer listener is a swap. We have not measured speech error on IndicVoices; it is in `GAPS.md`.

## Technical: working prototype

**Everything outside is simulated. What is real?**
Real: the voice understanding, the forecast on real Agmarknet data, the ranking, the settlement maths, the approval gates, the role keys, the case file, the UI. Simulated and labelled on every response: buyers, trader, truck, warehouse, bank, payment. The adapters are one file; swapping in e-NAM buyers or an eNWR lender touches that file only.

**Data is from 2017?**
The public mirror ends there; fresh data needs a data.gov.in key, which is a signup. The pipeline reads the official Agmarknet export format already.

**What did you test that does not work?** *(new)*
We wrote 36 real-life scenarios before fixing anything; 25 passed then. After the fixes, 35 pass (`docs/SCENARIOS.md`). The one that still fails: a number misheard as another plausible number is not flagged. A blind evaluation by an agent that had not seen the code found 12 more holes, the worst being no login at all; all are fixed and each has a test or a probe.

**What if he owes more than the crop is worth?** *(new)*
He hears it before he chooses: "you owe Manjunath ₹64,734; this sale will not clear all of it". If he still sells, the trader gets everything after the truck, the farmer gets ₹0, and the slip says aloud how much is still owed (S04). The money balances to the paisa either way.

**Does it work for tomato?** *(new)*
Yes, end to end: four vegetable buyers bid, tomato is never told to store, and it is sold and paid (S31). Its road spoilage is about 12 times onion's (S30). Tomato, onion, potato, ragi and tur run on illustrative prices, labelled as such; only maize has real price history.

## Technical: innovation

**The trader he owes will just refuse.**
The trader keeps his money: he is paid first, with interest, from the sale. What he loses is the monopoly on the price. He also gets one chance to match the best bid, on what reaches the farmer's hand at the home mandi, not on a headline price. If he matches, the farmer keeps at least what the best bid would have left him. That is a better deal for the trader than a defaulting farmer.

**Isn't this just another mandi price app?** *(new)*
Price apps assume the farmer can take the best price. He cannot while he owes the trader. Bele's new piece is match or release: the debt is settled from the sale, to the paisa, so the farmer is free to take the best bid. In our scan of 7 public PS 6.1 repos (`../research/DEEP_6_1.md` section 1), none had competitive bidding on the lot, a debt-settlement mechanism, or coverage-tested ranges.

**What if 10 friends each make 2 accounts and bid?** *(new)*
They cannot make the accounts: only the Cafe can onboard a buyer, so 0 of 20 self-registrations got through (S24). An onboarded buyer keeps one live bid per lot however many he sends, a bid outside 0.6 to 1.5 times the market is refused, bids are sealed, and a late bid is refused (S27).

> **Careful:** collusion among real, licensed buyers is not detected. The production answer is a verified buyer (e-NAM licence or GST number) and a small refundable deposit lost on backing out.

## Entrepreneurial: problem relevance

**Isn't +₹72 a quintal small?**
It is ₹1,438 on a 20 quintal lot, mean, on real prices, from route choice alone. The median is ₹24, so a few big weeks lift the mean, and in 62.6% of farmer-weeks a better option existed. It does not include the trader's hidden discount (the lower price a debtor accepts), which no public dataset measures. The next step is to record what the trader quoted next to the best bid on every lot, so that gap gets measured for the first time. In the prototype the trader's quote is simulated.

**Does the debt really decide where he sells?** *(new)*
More than half of small farmers' credit is informal, at a modal 36% a year (RBI study on NSSO 70th round), and commission agents charge 24 to 36% on input advances (`../research/DEEP_6_1.md`). The brief itself asks "does he owe the trader money, and does that decide where he sells?". We have not yet asked a farmer ourselves; a field visit near Davangere is in `GAPS.md`.

**Why Kannada first?**
One language done properly, with mixed Kannada-English speech and Kannada number words, beats ten done shallowly. The templates and the voice layer are per language.

## Entrepreneurial: market

**Who are the buyers, and do they exist?** *(new)*
e-NAM traded ₹80,262 cr in FY25 but only about 2.2% crossed mandis (`docs/BUSINESS.md`). The buyers exist; the cross-mandi sale does not happen. Feed mills, starch units, FPOs and other mandis' traders are the bidders in the simulation; in a pilot they come from e-NAM and FPOs on ONDC.

## Entrepreneurial: business model

**Business model?**
Farmer pays nothing. Buyer pays about ₹5 a quintal won, far below a 2 to 3% commission. Lenders pay per loan sourced. The Cafe operator gets a share of every lot. Fees are assumptions to test in a pilot; see `docs/BUSINESS.md`.

**Why would a buyer pay?** *(new)*
He gets graded, consented supply from many farmers without a commission agent. On a 20 qtl lot the ₹5 fee is ₹100, against ₹640 to ₹960 at a 2 to 3% commission. The kill test is in `docs/BUSINESS.md`: if buyers only bid when the fee is zero, the model fails.

## Entrepreneurial: scalability

**Can it go beyond maize and Karnataka?** *(new)*
Adding a crop is one row of crop costs (`constants.py`, `CROPS`), its price history through the same loader, and the same backtest; six crops already run end to end. Adding a language is one template file and the listening prompt. Adding a real buyer, transporter or lender touches only the adapter file. What is measured on real prices today is maize in 9 Karnataka markets; nothing else is claimed.

**Will it run at volume?** *(new)*
API steps are under 35 ms p95 and a Chronos-2 forecast is 37 ms per mandi after a 7 s one-time load, cached per mandi (`P-latency_20261208-102536.json`, M4 laptop). Storage is SQLite behind SQLAlchemy; Postgres is a URL change.

## Entrepreneurial: job creation

**Where are the jobs?** *(new)*
The JanAI Cafe operator: he onboards buyers, co-signs loans, helps farmers who cannot use the phone, and takes the case when Bele stops. At 40% of the buyer fee and 10 lots a day in harvest weeks, that is about ₹400 a day in the village (an assumption in `docs/BUSINESS.md`, to test in a pilot).
