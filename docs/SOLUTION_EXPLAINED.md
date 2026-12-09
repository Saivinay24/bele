# Bele: what we were asked, what we built, and why it is different

This is the whole project in plain words. Read it once top to bottom and you can explain every part to a judge. Code references are files (and functions where it helps), current at commit `4b3ee80` (8 Dec 2026). Every number here is copied from `CLAIMS.md` or a file in `evidence/`.

---

## 1. The whole thing in one paragraph

A small farmer in Karnataka has 20 quintal of maize and owes the local commission agent ₹15,000 for seed and fertiliser he took on credit. Today he sells to that same agent, at whatever price is quoted that day, because he owes him. Bele is an agent that sells the harvest **for the farmer**. He speaks one Kannada voice note. Bele asks his permission, sends the lot (without his name, village, phone or debt) to buyers within 60 km, collects sealed bids, ranks them by what actually reaches his hand after truck, weighment, waiting for payment and spoilage on the road, gives the agent he owes one chance to match the best bid, says honestly whether storing and borrowing against the crop is worth it, and then settles the money so the agent is paid first and the farmer gets the rest. Nothing is shared, sold, borrowed or paid without his yes, and a loan also needs the JanAI Cafe operator to co-sign.

---

## 2. What the brief asked (PS 6.1, plus the rules every Agentic AI entry must follow)

Source: `../research/problem-statements.txt` lines 526 to 563 (PS 6.1) and the "What we expect you to build" and "Conditions" pages of the same file.

| # | The brief says | In plain words |
|---|---|---|
| B1 | "Farmers sell at local mandi rates without knowing better nearby prices" | Show him where he would get more, nearby |
| B2 | "losing ₹5,000 to 20,000 per cycle" | The money gap is the prize |
| B3 | "20 to 30% post-harvest losses come from poor storage and timing" | When to sell matters, and so does spoilage |
| B4 | "small and marginal farmers ... little storage ... urgent need for cash" | He cannot wait unless someone gives him cash now |
| B5 | "sell to the local commission agent ... the same person who advanced inputs on credit" | The debt decides where he sells |
| B6 | "farmers stay tied to a trader through debt" | Break the tie without cheating the trader |
| B7 | Who else: traders, mandis and e-NAM, warehouses and cold storage, FPOs, banks lending against stored produce | Many parties must act together |
| B8 | "Local price data is sparse, perishability is hard to model, and any useful outcome depends on coordinating many parties" | The three hard parts |
| B9 | Boundary: "The farmer makes the call on when and where to sell" | Advise, never decide for him |
| B10 | Boundary: "every forecast states its uncertainty" | No single-number price guesses |
| B11 | Field questions: where he sold and why; how he learns the price; does the debt decide; what storage costs; how much spoiled; would he wait if he could borrow | What the design must answer |
| B12 | "Following the money": the gap between what the farmer gets and what the market pays is somebody's income | Somebody will resist; design for them |
| B13 | Agentic AI: pursues a goal over many steps, **plans**, **acts in external systems**, **keeps memory of the case**, **recovers when something fails**, **asks a human before money, legal commitment or personal data** | The six agent properties |
| B14 | "Sandboxed or simulated integrations are allowed as long as they are disclosed" | Simulated is fine if labelled |
| B15 | Conditions: own languages and mixing, limited literacy, entry-level Android, patchy connectivity, **voice-first and vernacular**, **assisted path through a JanAI Cafe**, **explicit consent**, **data limited to the task**, **mock integrations clearly labelled** | The India conditions |
| B16 | Judged on architecture, quality of AI, working prototype, innovation; problem relevance, market, business model, scalability, job creation | The judging rows |

---

## 3. What we built for each item, and where it lives

Status words: **Done** = built and tested with evidence. **Partial** = some of it built, the rest stated. **Not built** = said so.

| # | Our solution | Code | Evidence | Status |
|---|---|---|---|---|
| B1 | Sealed bid round to every buyer within 60 km (doubled once to 120 km if fewer than 2 bids). One live bid per onboarded buyer, priced within 0.6x to 1.5x of the market; offers expire after 48 h and buyers are asked again. Bids ranked by **take-home**, not headline price | `agent/orchestrator.py`; `domain/ranking.py` | Replay on real Agmarknet maize 2015 to 2017, 7 Davangere-cluster mandis: **+₹71.9/qtl mean, +₹24 median** over selling at the home mandi, **₹1,438 per 20 qtl lot**; a better option existed in **62.6% of 910 farmer-weeks** (`R-where-when_maize_20261208-2131.json`) | Done (buyers simulated) |
| B2 | ₹1,438 mean per 20 qtl lot is inside the brief's ₹5,000 to 20,000 per cycle only for a farmer with several lots or a bigger one; we do not claim the full range | `eval/replay_where_when.py` | same file | Stated as measured |
| B3 | Spoilage on the road is a cost in every bid (per crop, per day of travel). Store-or-sell advice from a calibrated price range | `domain/ranking.py`; `domain/decision.py` | `test_tomato_spoils_on_the_road_far_more_than_onion`; scenario S30 | Done; tomato sells end to end on illustrative prices (S31) |
| B4 | Warehouse receipt plus a pledge loan at 70% of today's best price; the first loan payout clears the trader so the farmer can wait | `agent/orchestrator.py` | `test_store_path_clears_trader_from_first_loan_payout`; scenario S05 | Done (warehouse and lender simulated) |
| B5, B6 | **Match or release.** The trader he owes gets one last look at the best bid, on take-home at the home mandi: if he matches, the farmer keeps at least what the best bid would have left him, and the trader nets his dues off openly on the slip. If not, the winning buyer pays into settlement and the trader is paid first, the same day. Whatever stays owed is said aloud and carried | `agent/orchestrator.py`; `domain/settlement.py` | Hypothesis property test, 400 random cases: money conserved to the paisa, trader first, farmer never negative (`test_settlement_conserves_money_and_pays_trader_first`); scenarios S02, S03, S04 | Done (trader simulated) |
| B7 | One adapter per outside party: buyer network, trader desk, transport, warehouse, lender. Each returns `simulated: true` | `adapters/simulated.py`; `wiring.py` | `test_every_simulated_response_is_labelled` | Done, all simulated |
| B8 sparse data | Chronos-2 (pretrained, zero-shot) on weekly Agmarknet modal prices, with conformal calibration so the 80% range really holds about 80% | `forecast/model.py`; `forecast/service.py` | Held-out coverage **84.7 / 82.0 / 81.1 / 82.9%** at 1 / 2 / 4 / 8 weeks; raw model **79.6 / 78.3 / 76.7 / 76.5%** (`R-forecast_maize_20261208-0951.json`) | Done for maize |
| B8 perishability | Per-crop spoilage per day on the road, shrink per month in store, and "not storable" for tomato | `constants.py`; `domain/decision.py` | S30, S31 | Done (5 crops on illustrative prices) |
| B8 coordination | Shared trucks: the truck collects at the next loading slot, so neighbours' lots to the same mandi ride together; when one joins, every lot's cost is re-split by weight | `domain/pooling.py`; `agent/orchestrator.py` | `test_pooling_*` (3 tests); scenario S32 | Done |
| B9 | Bele recommends; the farmer chooses. He can sell even when Bele recommends storing | `agent/orchestrator.py` | Scenario S08 | Done |
| B10 | Every forecast is a range (low, middle, high) with its measured coverage attached; Bele advises waiting only on the **low end** | `domain/decision.py`; `forecast/service.py` | Same forecast file | Done: the low end is charged the same selling costs as today (S35) |
| B11 | Q3 "does the debt decide" is the whole design. Q4 storage cost and Q6 "would he wait if he could borrow" are the store path. Q1, Q2, Q5 need a field visit | n/a | `GAPS.md` | Partial: no field visit yet |
| B12 | The trader keeps his money (paid first, with interest) and gets a last look, so he has a reason not to block it | `domain/settlement.py` | `docs/BUSINESS.md` | Design argument, not field-tested |
| B13 plans | Every state writes its remaining plan as an event the UI shows | `agent/orchestrator.py` | Harness: 200 lots driven listing to paid, stored or stopped; median 38 to 42 events per lot by seed | Done |
| B13 acts | Calls the buyer network, trader desk, truck, warehouse and lender adapters | `agent/orchestrator.py` | `H-agent_seed*_20261208-213*.json` | Done (simulated) |
| B13 memory | Append-only event log per lot; the state is always rebuilt from it | `agent/case.py`; `repos/store.py` | `test_restart_resumes_same_case`; scenarios S28, S29 | Done |
| B13 recovers | Buyer backs out: next options, new yes. Truck cancels: rebook. Loan declined: back to selling. Offers stale after 48 h: ask buyers again. Payment late: checked at pickup, then 2, 24 and 48 h later with a reminder each time, then the Cafe. After 3 failed recoveries: stop and hand to the Cafe operator | `agent/orchestrator.py` | **119** injected failures recovered over 5 seeds × 40 lots; control with no failures: **0** recoveries | Done |
| B13 asks | Five gates: share lot, record dues, accept sale, store and pledge, release payout. Each yes is bound to the case, the action, the exact amount, 60 minutes, and is single use. Who: signed role keys, so only the farmer's key can say yes on his lot, and choosing needs the option named | `domain/approvals.py`; `agent/orchestrator.py` | **0** invariant violations; **451/451** harness approval attacks refused; **43/43** attacks on the live HTTP API held (`H-http_20261208-213106.json`) | Done |
| B14 | Every simulated response says `simulated: true`; every simulated event carries a flag and a badge in the UI | `adapters/simulated.py`; `agent/case.py` | `tests/test_adapters.py` | Done |
| B15 voice | Kannada or mixed voice note to a draft lot through Gemini; every field must quote the words it came from; a number not in those words, a lot outside 2 to 500 qtl, or dues with no name is asked back. Money is always spoken from templates, never generated | `voice/gemini.py`; `agent/messages.py` | Of **8** synthetic phone-quality notes that ran, **6** fully right, crop and quantity 8/8; 22 of 30 errored on Gemini overload and quota (`E-voice_20261208-2016.json`). A misheard rate and a debt left out were not flagged; "20" heard as "25" is not flagged (S22) | Partial |
| B15 Android | Light web app | `web/` | JS 82 KB + CSS 4 KB gzip, no horizontal scroll at 375 px (CLAIMS L13) | Partial: no 3G test, no offline queue |
| B15 Cafe | Operator co-signs every loan; operator can re-list stored crop | `domain/approvals.py`; `api/app.py` | `test_loan_needs_cafe_cosign_and_payout_shows_the_split`; S23 | Partial: operator onboards buyers and co-signs, but cannot yet create a listing for a walk-in farmer |
| B15 consent, minimal data | One question asks to share the lot (crop, quantity, area only) and to note the dues; buyers never get name, village, phone or debt | `agent/messages.py`; `api/app.py` | `test_buyers_and_logs_never_see_identity_or_debt`; S26: case file 403 for buyers, 401 with no key | Done |
| B16 | See `docs/JURY_QA.md` (grouped by judging row) and `docs/BUSINESS.md` | | | |

---

## 4. One lot, start to finish (scenario S02, real run)

Lot: 20 qtl maize near Davangere. Owes Manjunath ₹15,000 at 24% a year for 120 days.

1. **Hear.** Voice note becomes a draft: crop, quantity, ready date, dues, trader, rate. Each field is grounded against the transcript (`voice/gemini.py`). Typed listings skip this.
2. **Consent.** Bele reads the lot back: "20 quintal maize. Shall I tell nearby buyers, without your village name or phone number? Shall I also note what you owe Manjunath? Buyers will not see it." (`agent/messages.py`). His yes becomes two approvals (`api/app.py`). Nothing is invited until both are used (`agent/orchestrator.py`).
3. **Bids.** Buyers within 60 km get crop, quantity and area. The round lasts 4 hours (`agent/orchestrator.py`).
4. **Rank.** Each bid becomes take-home per quintal: price minus truck share, commission (0 in Karnataka APMC grain), 1% weighment, interest cost of waiting for payment at 36% a year, and spoilage for the days on the road (`domain/ranking.py`).
5. **Last look.** The trader is offered the price that, delivered at the home mandi, leaves the farmer at least what the best bid would. In S02 he declined; in S03 he matched at ₹1,680/qtl (`agent/orchestrator.py`).
6. **Sell or store.** With a forecast available, Bele compares today's best take-home with the stored value at 4 and 8 weeks (`domain/decision.py`). Here the range was flat, so: sell now.
7. **Choose.** The farmer names an option (a bare yes sells nothing); his yes is bound to the exact gross amount of that option, and he heard the exact cash it pays him (`agent/orchestrator.py`).
8. **Truck and payment.** Truck booked for the next loading slot, 6 h ahead, so neighbours can share it; pickup; buyer pays; if not, reminders hours apart (`agent/orchestrator.py`).
9. **Settle.** In integer paise: gross ₹33,700 = trader **₹16,183** (₹15,000 + ₹1,183 interest, rounded down to a whole rupee in the farmer's favour) + truck **₹1,500** + farmer **₹16,017** (`domain/settlement.py`). Read aloud as a slip; money moves only on his yes for exactly ₹16,017 (`agent/orchestrator.py`).

Every step above is an event in the case file. Kill the server at any point and a new process resumes at the same step (S28).

---

## 5. What we promised in the idea round, and what happened

Source: `../docs/FORM_ANSWERS.md`.

| Promise | Now | Note |
|---|---|---|
| Kannada voice listing | Built (Gemini) | Partial eval, see B15 |
| "on WhatsApp or a phone call" | Not built | Web app only; WhatsApp and IVR are Tier 2 in `GAPS.md` |
| Sealed bids, take-home ranking | Built | Buyers simulated |
| Match or release | Built | Trader simulated |
| Chronos-2 range on Agmarknet | Built, maize only | Onion and tomato need a data.gov.in key; they run on illustrative prices |
| Warehouse loan, first payout clears the trader | Built | Simulated lender |
| "Tomato is sold fast instead" | Built | Never told to store; sold end to end (S31) |
| Shared truck with neighbours' lots | Built | Both lots re-split by weight (S32) |
| "chases the payment until it lands" | Built | Checked at pickup, 2, 24, 48 h; then the Cafe (S16) |
| Lyzr AI agents | **Not used** | Our own state machine; `GAPS.md` asks for a form-wording decision |
| Sarvam and AI4Bharat speech | **Not used** | Gemini for listening and speaking; same `GAPS.md` row |
| Postgres | SQLite through SQLAlchemy | Any SQLAlchemy URL works (`repos/store.py`) |
| Speech error on IndicVoices | Not measured | `GAPS.md` Tier 2 |
| 80% range holds about 80% | Done: 81 to 85% held out | |
| Forecast error to beat: 10.6% tomato, 14.6% onion | Not comparable: we only have maize, MAPE 5.44% at 4 weeks | Different crop, do not compare in the deck |
| Zero sales, loans or payments without approval | Done (451/451 in the agent, 43/43 on the HTTP API, 0 violations) | |
| Recovery tested by injecting failures | Done (119 recovered, control 0) | |
| Field test with farmers | Not done | `GAPS.md` |

---

## 6. Why it is different

The competitor scan (`../research/DEEP_6_1.md` section 1, 7 public PS 6.1 repos read on 2026-11-20) found that all of them converge on "show the best net price and sell now or wait". None has buyer-side competitive bidding on the lot, a mechanism that resolves the trader's debt claim, ranges tested for coverage, or measured forecast accuracy. Against that:

1. **It deals with the debt, not around it.** Every price app assumes the farmer can take the best price. He cannot while he owes the trader. Match or release lets the trader keep his money (paid first, with interest, to the paisa) and lose only his monopoly on the price. This is the mechanism no one else has.
2. **It ranks by what reaches his hand.** A far buyer quoting ₹50 more can lose to a near buyer once truck, payment delay and spoilage are taken out (`test_far_higher_price_can_lose_to_near_lower_price`).
3. **It is honest about uncertainty, in numbers.** The raw model's 80% band held only 76 to 80% on years it never saw; ours holds 81 to 85%. Both are published. We do not claim a better point forecast: "same as last week" is slightly better at 1 and 2 weeks, they tie at 4, the model wins at 8.
4. **It refuses a bad wait.** Bele only says wait when even the low end, after the same selling costs as today plus rent, shrinkage and interest, beats today by ₹50/qtl. On 2015 to 2017 that never happened (0 of 427), and always storing 8 weeks would have lost ₹18.1/qtl. We show no gain from timing; we show it does not cost the farmer.
5. **The LLM never touches money.** Gemini only turns speech into fields and a yes into a yes. Amounts are computed by tested code and spoken from Kannada templates. A model can mishear; it cannot misstate a payout.
6. **Approvals are bound, not just asked.** A yes is tied to one case, one action, one exact amount, 60 minutes, single use, and only the farmer's own key can give it; a loan also needs the Cafe operator. 451 forged and stale approvals were refused in the harness and 43 of 43 attacks on the live API were held.
7. **It survives failure and restarts by design.** Every step is an event; the state is a fold of events, so a crash loses nothing and the audit trail comes free.

---

## 7. What is weak, said before a judge says it

A blind evaluation (an agent that had not seen the code) and our own 36 scenarios found 23 holes on 8 Dec; all but one are fixed, each with a test (`HONEST_LOG.md` 17 to 21, `docs/SCENARIOS.md`). What is still weak:

- **A plausible mishearing is not flagged.** "20" heard as "25" passes every check; only the read-back before consent catches it (S22).
- **Timing shows no gain.** On held-out years Bele never advised waiting. An earlier "6 waits, 5 paid" came from a cost bug and is withdrawn (HONEST_LOG 18).
- **Voice is measured on 8 synthetic notes only**, because the speech quota ran out making the test audio. No accuracy percentage is claimed.
- **Demo mode** hands the one demo screen the Cafe and a buyer key. Real deployments run without it.
- Everything outside the agent is simulated. No farmer has used it. Price data ends June 2017; five crops beyond maize use illustrative prices.
