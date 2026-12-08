# Jury Q&A (prepared answers)

**Is this really agentic, or a chatbot with buttons?**
It runs a goal across days: hears the lot, gets consent, runs a bid round, gives the trader a last look, decides sell or store, books the truck or warehouse, chases late payment, settles. Each step is a state in a state machine over an append-only case file. When a buyer backs out it goes to the next bidder; when a loan is declined it falls back to selling. 200 harness lots with injected failures, 0 rule violations.

**Where is the LLM, and why not let it decide?**
Only in perception: turning a Kannada voice note into fields, and a reply into yes / no / option. Money decisions are deterministic code with tests, and every message about money comes from a Kannada template with the exact numbers. An LLM never writes an amount the farmer hears.

**What stops it from selling without the farmer?**
Approval gates bound to case, action, amount and a 60 minute window, single use. 445 forged, replayed, expired, wrong-amount and wrong-person approvals were all refused. A loan also needs the Cafe operator's co-sign. A voice "yes" that is not actually in the transcript is treated as unclear.

**The trader he owes will just refuse.**
The trader keeps his money: he is paid first, with interest, from the sale. What he loses is the monopoly on the price. He also gets one chance to match the best bid, and if he matches, he buys at the market price. That is a better deal for him than a defaulting farmer.

**Your forecast barely beats "same as last week."**
Correct at short horizons, and we say so. We do not sell a point forecast. We sell an honest range: the raw model's 80% band held only 76 to 80% of the time, ours holds 81 to 85% on years it never saw. And Bele only says wait when even the bottom of that range, after rent, shrinkage and interest, beats today. That happened 6 times in 427 decisions; 5 paid off.

**Isn't +₹72 a quintal small?**
It is ₹1,438 on a 20 quintal lot, mean, on real prices, from route choice alone. It does not include the trader's hidden discount (the lower price a debtor accepts), which no public dataset measures. The next step is to record what the trader quoted the farmer next to the best bid on every lot, so that gap gets measured for the first time. In the prototype the trader's quote is simulated.

**Everything outside is simulated. What is real?**
Real: the voice understanding, the forecast on real Agmarknet data, the ranking, the settlement maths, the approval gates, the case file, the UI. Simulated and labelled on every response: buyers, trader, truck, warehouse, bank, payment. The adapters are one file; swapping in e-NAM buyers or an eNWR lender touches that file only.

**Why Kannada first?**
One language done properly, with mixed Kannada-English speech and Kannada number words, beats ten done shallowly. The templates and the voice layer are per language.

**Voice accuracy?**
Partial run only: 7 of 9 synthetic phone-quality notes fully right, and both mistakes were asked back instead of acted on. One mistake was "100 bags" heard as "3 bags"; that is exactly why every number is read back before anything happens. Full run and human recordings are next.

**Data is from 2017?**
The public mirror ends there; fresh data needs a data.gov.in key, which is a signup. The pipeline reads the official Agmarknet export format already.

**Business model?**
Farmer pays nothing. Buyer pays about ₹5 a quintal won, far below a 2 to 3% commission. Lenders pay per loan sourced. The Cafe operator gets a share of every lot. Fees are assumptions to test in a pilot; see `docs/BUSINESS.md`.
