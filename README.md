# Bele (ಬೆಲೆ)

**A selling agent that works for the small farmer, in Kannada, Telugu or Hindi.** He speaks one voice note. Bele reads his lot and his debt back to him, gets nearby buyers to bid against each other, and tells him what each offer puts in his hand after his lender and the truck. No truck moves until the buyer's money is in. The crop is weighed at his own gate. The lender is paid first and gives a receipt. Nothing is shared, sold, borrowed or paid without his yes.

**Try it live:** https://bele-demo.centralindia.cloudapp.azure.com (pick a language and a role, sign in with any 10 digit number; the one-time code is shown on screen)

**Prototype mode, as the live link runs it (17 Dec 2026).** The start command `bele.seed:create_seeded_app` sets five switches so one person can finish any role alone in a few minutes; a real deployment sets none of them and keeps the 4 hour round and the 6 hour truck lead.

| Switch | Prototype | What it does |
|---|---|---|
| `BELE_LIVE_PRICES` | 1 | Maize prices from data.gov.in (daily Agmarknet resource, key in `DATA_GOV_IN_API_KEY`, else the public sample key), cached on disk, with the committed history of 2017 to 2026 under `data/recent/`. Every price screen prints the date of its newest price. 0 puts back the pinned 2008 to 2017 figures the tests run on |
| `BELE_BID_ROUND_MINUTES` | 0.5 | Sealed round for a lot a person lists. It stays open 5 more minutes while a registered buyer is visiting and closes 1 minute after his bid is in |
| `BELE_SIM_PAYIN_SECONDS` | 15 | A simulated buyer's money arrives this soon after the farmer's yes |
| `BELE_PICKUP_LEAD_MINUTES` | 0.5 | The truck loads this soon after it is booked |
| `BELE_STAND_IN` | 1 | The seeded sample farmers and buyers answer what waits for them (a field visit, the best offer, the payout, "delivered"), each answer marked simulated. A lot listed by a person is never answered for him |

The farmer sees every bid on his own lot as it comes in (Bids card and page); no buyer ever sees another buyer's price. This replaces "sealed for the farmer too" further down. A lot may be 0.5 to 10,000 quintal: outside 2 to 500 the form asks once. Full notes: `TEST_REPORT_2026-12-17.md` and `HONEST_LOG.md` (entries 62 on) in the event folder.

**Demo film (3 minutes):** https://youtu.be/Mu4FjY183rA

Tech4Bharat 2026, Problem Statement 6.1 (Agentic AI). Prototype round. Runs end to end on real Agmarknet prices; buyers, the lender, trucks, the warehouse, the bank, settlement, SMS and the telephone line are simulated and labelled, each behind one adapter.

## Run it

```bash
uv run python scripts/setup.py
```

```bash
BELE_DEMO=1 uv run --extra forecast uvicorn bele.api.app:create_app --factory --port 8000
```

For a repeatable stage demo, start on a new database with `BELE_DEMO_IDS=694`: the first sample lot is then always the one the deck and the film show (best bid ₹1,620, ₹14,700 in his hand).

Open http://localhost:8000. Click **Use the sample farmer instead** (or speak a Kannada voice note), answer the questions on the phone, then use the dashed **Demo controls** to close the bid round, move to the buyer's pay-in day, move a day, or inject a failure.

**Who can do what.** Every call carries a signed key. A farmer first proves his mobile number with a one-time code (the SMS gateway is simulated; in demo mode the server hands the SMS back). Only then can he list a lot, and only the key issued for that lot can say yes on it. The JanAI Cafe operator (allow-listed in `BELE_OPERATORS`) sees a need-to-know view of each lot with no debts, no bids and no farmer id; he witnesses a loan after the farmer's own yes, onboards buyers and transporters, records a lender's claim, and sees only whether a registered transporter holds a lot's truck. Buyers are onboarded by the Cafe and see a public lot id that opens nothing else; a buyer sees every lot a farmer has agreed to show, of any crop, nearest first by distance from his mandi (crop, quintals, acres, harvest date, "near <mandi>", an estimated freight), where he could sell a lot, and the lots he won (his own bid, his pay-in, delivery); he is told the village only when the farmer has chosen him, from the farmer's confirm onward, and never the farmer's name, phone, the debt or other bids. Transporters are onboarded by the Cafe too. Every truck is still booked first with the simulated standby transporter; a registered transporter sees the truck jobs near his base (village cluster, mandis, crop, quintals, slot, distance, his hire; never who sells, the price, a bid, the buyer or a debt) and may accept, decline, or cancel one he holds before loading. His schedule is an overlap check of fixed 4 hour blocks, not an optimiser. Harvest machine owners (combine harvester, thresher, maize sheller) are onboarded by the Cafe too, with a base mandi, a posted rate per acre and free dates. The lot's own farmer, or the buyer he has chosen for that lot, books the nearest free machine for the harvest day (never the Cafe); the owner accepts, declines or marks it done, and his accept blocks the day (the same overlap check, one fixed block per day). He sees the village cluster, mandi, crop, acres, day, distance and his hire, never who sells, a price, a bid or a debt. The hire is his rate x acres, an estimate paid to him directly, outside Bele's settlement slip. See [docs/ROLES.md](docs/ROLES.md). `BELE_DEMO=1` turns on the demo controls, shows the English gloss under the Kannada labels, and hands this one screen the Cafe, demo, a demo buyer, a demo transporter and a demo machine owner key, so the whole story can be shown on one laptop. Leave it off anywhere real.

`setup.py` downloads the real Agmarknet maize history (public mirror, SHA-256 pinned), builds the web app and runs the tests. Works on macOS, Linux and Windows (Python 3.12 + [uv](https://docs.astral.sh/uv/), Node 20+). With `AZURE_SPEECH_KEY` and `AZURE_SPEECH_REGION` in `.env`, Bele speaks through an Azure Kannada neural voice (about 1 s a reply) and Gemini is the second voice. Voice needs `GEMINI_API_KEY` in `.env`; without it everything else still runs and the phone works by buttons.

## What it does, step by step

| Step | What Bele does | What is real |
|---|---|---|
| 1. Hear | Kannada or mixed voice note becomes a draft lot. Every field is checked against the words actually said (number words 1 to 99, halves, hundreds, thousands). Asked back, not acted on: a value not in the words, a lot outside 2 to 500 quintal, bags with no weight per bag, a debt in the words that no field holds, a rate that does not match the words, dues with no name or no months | Gemini understanding, real |
| 2. Read back and consent | The lot, then the debt in full: amount, rate as rupees per hundred per month, months, today's total. "Is this what his book will say?" If he mentioned no debt, that is said aloud too. One yes shares the lot (no name, village, phone or debt) and notes the dues | Real |
| 3. The lender question | Its own question and its own yes, with two equal buttons. It leads with what he gains: the lender himself confirms the figure, and gets one chance to pay more than the best open bid, so the farmer can stay with him at a better price. It says plainly that the lender will then know, and that after a no he learns only when his dues reach him. If the lender's book says more, only the farmer decides which figure is paid; the difference is written on the slip, never paid by Bele alone | Lender simulated |
| 4. Bids | Sealed bids from buyers within 60 km, widened once if too few. Buyers see crop, quantity, grade, area, the unnamed seller's record on Bele, and the rules: pay before pickup, farm-gate weighing with a sealed sample, the moisture table, the gate tolerance, the fee, the cooling-off for a no-pay-in. The last-look rule is the same public rule on every lot, so no buyer can tell which farmer has a lender. Bids are sealed for everyone, the Cafe and the farmer's own screen included, until the round closes. A buyer who won a lot and never paid in is not invited for 30 days | Buyers simulated |
| 4b. Village load | Lots of the same crop from one village cluster that are on offer in the same week go out as one load. Buyers are told its size (lots and quintal), never who is in it. Each farmer hears his own offers on a solo truck, plus what the truck costs him less if the lots ride together to one buyer. Each farmer still chooses alone; if they pick the same buyer the trip is split by weight and the slip pays him the difference | Real logic; buyers simulated and their bids are not assumed to rise with the load |
| 5. Rank and offer | Ranked by take-home: price minus truck, weighing loss, the wait for the buyer's money, spoilage. One decision per turn: the best offer in full, ending on what reaches his hand after the lender and the truck; the others in one line each. Each card shows how that buyer has paid before. If his lender was told, the lender may take the lot only by beating the best open bid by ₹10 a quintal; a match is not enough. If he said what his own trader quoted, the gap is logged, and he is told when no offer beats it | Real logic, real distances |
| 6. Choose, then confirm | Naming an offer commits nothing. Bele reads back the buyer, the in-hand figure and the rules, and only a yes to that sells | Real |
| 7. Money before the truck | The buyer pays into settlement first. No money on the promised day: reminders 2, 24 and 48 hours later, then his bid is dropped. The crop never left the farm. The farmer can cancel until loading | Settlement simulated |
| 8. Weigh at the farm gate | Weight and moisture are read before loading and a sample is sealed. A short weight or a wet crop changes the slip by a table buyers saw before bidding. If the buyer's own gate reads within half a percent on weight and one point on moisture, the farm-gate reading stands; beyond that the sealed sample goes to the yard laboratory through the Cafe. The slip pays on the farm-gate reading either way. Too wet or far too light: not loaded, buyer refunded | Weighbridge, meter and laboratory simulated |
| 9. Slip and payout | Read aloud in whole rupees: sale, lender or bank first, truck, farmer, what is still owed or disputed, and the figure he was told when he chose if it changed. Pays out only on his yes. A no holds the money and tells the Cafe. The lender acknowledges in full or in part; if he does not, the bank reference is the farmer's proof. A written copy of each commitment goes by SMS | SMS simulated |
| 10. Sell or store | Chronos-2 forecast as a calibrated 80% range. Bele says wait only if even the low end, after the same selling costs plus rent, shrinkage and loan interest, beats today by ₹50 a quintal. Storing needs his confirm and then the Cafe operator's signature as a witness, not a guarantor | Real model on real data; warehouse and lender simulated |

| 11. Passbook | Every sale finished on Bele adds a dated entry to the farmer's passbook: what he sold, what reached him, which debt was cleared and with whose receipt. With his own yes he hands a bank or a society a read-only key to it. A sale agreed outside leaves nothing there | Real |
| 12. An advance written down | A lender can have his advance recorded at the Cafe on the day he gives it: amount, rupees per hundred a month, what it was for. At harvest Bele reads it back to the farmer in full and, on his yes, repays it first from the sale. The lender gets better recovery than his notebook; the farmer gets a debt that cannot grow at the counter | Real; lender simulated |
| 13. Supply calendar | A buyer sees what is coming up within 60 km, week by week (lots farmers have agreed to show, as counts and quintals), beside what his yard usually receives that week from ten years of Agmarknet arrivals, and his own standing | Real data |

Every step is an event in an append-only case file. Kill the server mid-case and it resumes at the same step.

## Added for the finale (16 Dec 2026)

Four additions to the same sale. Nothing else about the product changed, and the maize market the evidence was measured on is the same (a test holds ten seeded lots to the rankings recorded before the change).

| Addition | What runs | What is not true yet |
|---|---|---|
| He picks his language | The first screen asks. Kannada, Telugu and Hindi each run a whole sale: read-back, questions, offers, slip, hearing prompts and the speaking voice. A language is one table (`src/bele/lang/`, `web/src/i18n/`): 131 sentences, a number-word table for 1 to 99 and the halves, yes and no words, crop and buyer names, a voice. A sentence missing in one language fails the build. Kannada output is byte for byte what it was (golden snapshot) | **No language has been checked by a native speaker.** Telugu and Hindi are machine drafted, native check pending: every string is listed in [docs/LANG_REVIEW.md](docs/LANG_REVIEW.md) and [docs/LANG_REVIEW_UI.md](docs/LANG_REVIEW_UI.md). The voice evaluation has been run in Kannada only. The Telugu and Hindi Azure voices are set up but have not been heard on the live server |
| Call Bele | A farmer with no smartphone calls. Same engine and the same consent gates as the app, as a third channel next to tap and voice: every yes on a call is logged with channel `call` and is still bound to one action and one amount. A caller is his number plus a 4 digit call PIN he set after a one-time code; a number alone opens nothing; three wrong tries lock the PIN. The call carries the sale only. See [docs/CALL_CHANNEL.md](docs/CALL_CHANNEL.md) | **The telephone line is simulated**: a handset drawn in the browser, labelled on screen. No real number, no telecom provider. The passbook, the storage loan, the supply calendar, a dispute of the lender's figure and cancelling stay in the app and at the Cafe |
| Where he can sell | A buyer sees every shared, unsold lot near him by distance, and for any lot the real Agmarknet maize modal price at the 7 cluster yards and 11 larger Karnataka yards (Bangalore, Haveri, Ranebennur and others), the freight there from Bele's truck model, the net, and his estimated margin at his price. Read-only: Bele suggests, he decides. Every row is labelled an estimate | The prices are a snapshot, week of 25 Jun 2017 (the week the demo's bids are anchored on), not today's. Maize only: other crops get no markets. Distances are straight-line x 1.3, not routed; freight is truck hire only |
| Who needs this crop this week | Buyers post a need: crop, quantity, week. There is no price field and no price column. Before the read-back question the farmer hears one line: how many buyers within 60 km need his crop this week, by kind. A new buyer kind, retailer, with two simulated stores that buy vegetables only | The needs of the simulated buyers are drawn by the simulator. All measured results are on maize: there is no money figure for tomato, onion or any perishable crop |

## The final spec levels (16 Dec 2026)

Six levels were built on the same engine, each in its own package under `src/bele/levels/`, mounted automatically, with
its own tables, numbers (`params.py`), sentences, tests, attack script and document in `docs/levels/`. One rule shapes
all of them: **the language model never decides money.** It understands speech, text and photos and words messages;
every rupee, winner, hold, release, refusal and grade band comes from code. One door to the model
(`levels/_ai.py`), and one meter: every call, live or fallback, is a row in the table `ai_usage`.

| Level | What it does | Document |
|---|---|---|
| L1 research | Once a day per crop per mandi, every price source into one store with date and source; a mandi that did not report gets a flagged estimate (own last price within 7 days, else nearby yards weighted by distance). Shared by every user | `docs/levels/RESEARCH.md` |
| L2 seller agent | Outreach to traders (a message first, a call only to one who did not answer), one counter-ask within the farmer's floor, the second-best offer as a named standby, the steps in his language, the Fair Price Receipt, the honesty score, his own questions | `docs/levels/SELLER.md` |
| L3 quality | The server picks the bags, live photos with location and time, the model reads the meter and suggests a grade, code bands it, a QR seal re-scanned at pickup, disputes by the band, edges to the Cafe. "AI suggested, not yet validated" | `docs/levels/QUALITY.md` |
| L4 buyers | Sign-up by phone and code, one identity per buyer, needs by voice, the buyer agent's proposals (he taps to bid), ring-pattern flags for a person to review | `docs/levels/BUYERS.md` |
| L4b escrow | Vehicles by voice, booking ahead with no double booking, a double-entry ledger beside the slip: freight held at booking, the transporter's deposit, proof at pickup and drop, release on delivery, no-show and late-cancel rules, return loads | `docs/levels/ESCROW.md` |
| L5 retention | Standing crops and alerts, the split plan, the sales statement for credit, the floor guarantee calculator (a plan), the crop advisor from official guides only, what each party gains | `docs/levels/RETENTION.md` |
| L6 business | Measured cost per sale from `ai_usage`, prices with sources, the business model | `docs/BUSINESS.md` and the project's `docs/BUSINESS_MODEL.md` |

**AI versus rules**

| AI (the model, through `ctx.ai.ask_json`) | Rules (code) |
|---|---|
| Understanding speech and text in kn, te, hi (listing, his questions, a buyer's need, a vehicle sentence) | Every rupee: take-home, freight, fees, dues, the slip |
| Wording a message to traders and the counter-ask (no figure; code fills every slot and rejects a digit) | The ask price of a counter-ask, the sealed round and the winner (`domain/ranking.py`) |
| Reading the moisture meter photo and suggesting a grade from bag photos | The grade band, the one point tolerance, human review on disagreement, the seal and the rescan band |
| Chronos-2 calibrated forecast ranges | Approval gates (`domain/approvals.py`), held payments, settlement and passbook |
| Search terms and wording for the crop advisor, only from stored official passages | Which passages answer, the confidence threshold, the banned-pesticide filter, escalation to the Kisan Call Centre (1800-180-1551) |
| | Research gap filling (a stated rule, not a model: an estimated price is a money figure), identity, logs, ring flags to human review |

**Simulated or in fallback.** With no `GEMINI_API_KEY` every AI part runs on its rule path and says
`{"ai": true, "mode": "fallback"}` and "prototype fallback": typed meter readings, template messages, keyword
questions, advisor passages as stored. No key is on the build machine, so no live model call was made in these levels.
Simulated and labelled: buyers and their answers to outreach and counter-asks, every outreach message and call, the
lender, the standby transporter, settlement and the pay-in, the transporter's deposit wallet, the weighbridge, the
meter and the yard laboratory, the warehouse and the bank, SMS and the telephone line. Research prices are the real
Agmarknet snapshot of 22 Jun 2017, labelled with their age; data.gov.in runs only with `DATA_GOV_IN_KEY`. In demo mode
the research store runs once on the first read of `GET /api/research/status`, so prices show without pressing run
(L6's one backend change, tested both ways).

**Roles.** Four by default: farmer, buyer, transporter, JanAI Cafe. The harvest machine owner role is off behind
`BELE_HARVEST_MACHINES` (set it to `1` to mount it); its code, tests and attack list are kept. Every new endpoint per
role is in [docs/ROLES.md](docs/ROLES.md).

**Counts at the merge (commit c1f07f8, files of record in `evidence/`, not re-run by L6):** HTTP attacks 84/84, call
49/49, transporter 97/97, market 64/64, machine 177/177, privacy matrix 240/240 (`H-http_20261216-140103.json`); level
attacks research 115/115, seller 42/42, quality 57/57, buyers 82/82, escrow 26/26, retention 122/122
(`H-<level>_20261216-1401*.json`); harness 5 seeds, 0 violations (`H-agent_seed*_20261216-1401*.json`); scenarios 49
of 53 (`S-scenarios_20261216-1401.json`). **Measured by L6 on branch `l6-business`:** `pytest` 662 passed, 1 skipped
(663 collected: 661 at the merge, 2 added). The attack scripts and the harness were not re-run after L6's research
change because free disk fell under the 5 GB stop line; rerun them before this branch is merged.

**New evidence rows**

| What | Result | File |
|---|---|---|
| One full sale through every level, the AI meter read back | 21 HTTP steps, all 200, to paid. 4 model calls, all fallback (no key), 0 tokens: live token cost not measured. 6 outreach messages, 0 calls. The code would send 6 model calls live: 3,451 prompt characters, 3 images | `C-cost_20261216-165247.json` |
| One daily research run | 0.0198 s median, 0 http calls, 0 model tokens; about Rs 0.000023 a crop a day | `R-research-cost_20261216-133658.json` |
| Bid round under load, 200 lots | **partial, not a result**: stopped by hand at 1,628 of about 4,800 bids when free disk fell to 4.2 GB; 3,001 requests logged, all 200 | `P-load-partial_20261216-1702.json` |
| Ring detector, S51 | a four-buyer ring raised one flag; 100 ordinary lots raised none | `R-buyers_20261216-1343.json` |

## Measured (numbers of record, all in `evidence/`)

| What | Result | File |
|---|---|---|
| Where to sell, real maize prices 2015 to 2017, farmers at 7 Davangere-cluster mandis, 910 farmer-weeks | **₹100 a quintal more** (₹1,995 on a 20 quintal lot, after the truck) whenever a better buyer than the home mandi was within 60 km, which was **6 weeks in 10**. ₹60.6 a quintal (₹1,212 a lot) averaged over every week of the year. Never worse than selling at home. This is what choosing the place is worth, with yard prices standing in for bids; what the debt costs on top is logged per lot from the first real sale. Measured with the product's own 60 km invite radius and truck costs; the file also holds five other variants of the same replay | `R-where-when_maize_20261210-0923.json` (`where_variants.within_60km`) |
| Village load, truck cost model (20 quintal lots from one cluster) | **₹50 a quintal less on the truck** (₹1,000 a lot) when three neighbours' lots ride one truck to the home mandi; ₹67 to ₹114 a quintal to buyers 60 to 107 km away. Arithmetic on the product's truck costs, checked end to end in `test_village_load_is_told_to_buyers_and_the_farmer_and_pays_what_it_said` (paid = told + the saving) | `P-pool_20261210-1047.json` |
| Usual yard arrivals (supply calendar) | Tonnes each cluster yard receives in each week of the year, as the quarter marks across 2008 to 2017. Davangere, week 50: 1,663 to 2,487 tonnes | computed from `data/raw/maize` by `forecast/data.py` `usual_arrivals` |
| When to sell | Said **sell now 427 times of 427** on held-out years, and was right: storing blindly for 8 weeks would have lost ₹18.1 a quintal after rent, weight loss and interest. Bele says wait only when even the low end of the range beats today after costs, which never happened on this data | same |
| Forecast ranges (80% target), 549 forecasts per horizon | Calibrated coverage **84.7 / 82.0 / 81.1 / 82.9%** at 1 / 2 / 4 / 8 weeks. The raw model alone: 79.6 / 78.3 / 76.7 / 76.5%. These figures are the 2015 to mid 2017 backtest. Re-measured on recent prices (origins from 2023 to Oct 2026, same model and calibration, nothing refitted) the same ranges held less often: **77.2%** at 4 weeks over 303 checks and **71.6%** at 8 weeks over 296, and with live prices on the app shows the recent figures | `R-forecast_maize_20261208-0951.json`, `R-forecast-recent_maize_20261217-0906.json` |
| Forecast error (MAPE) | Chronos-2 wins at 8 weeks, the horizon a store decision rests on (6.90% vs 7.38% for "same as last week"), and ties at 4 (5.44% vs 5.49%). What Bele uses is the calibrated range, not the point | same |
| Agent harness, 5 seeds × 40 simulated lots, random failures and a farmer who sometimes says no | **0** violations of 11 money and consent rules (lender never contacted before the farmer's yes; no truck before the buyer's money; told in hand = paid, less only the weighed shortfall and the published moisture cut). **557/557** replayed, expired, wrong-amount, other-lot or operator-only approvals refused. 175 injected failures recovered. 153 paid, 35 stored, 12 handed back. Control with no failures: 0 recoveries. No transporter is registered in the harness, and every case file came out the same as the run before the transporter role | `H-agent_seed*_20261216-1116*.json` |
| Attacks on the app's HTTP API (in-process client) | **84/84** held: listing in someone's name, guessing the one-time code, answering for another farmer, telling the lender without him, the Cafe reading debts or live bids, a witness signature before the farmer's yes, forged keys, absurd bids | `H-http_20261216-112634.json` |
| Attacks on the call channel (same client) | **49/49** held: no PIN, a wrong PIN, lockout, guessing across calls, the right PIN from another number, a call key on app endpoints or on another call, after hang-up or expiry, a replayed yes after the question moved on, another key driving someone's call | `H-http_20261216-112634.json` (`call`) |
| Attacks on the transporter's screen and the buyer's won lots (same client) | **97/97** held: no key, a wrong role, a forged or unregistered key on every new endpoint; accepting a job outside his radius, a buyer-pickup lot, an unpaid lot, a loaded job or another transporter's job; cancelling what he does not hold; guessed job ids, case ids and public lot ids as job ids; his key on case, passbook, buyer, operator, call and demo endpoints; a rival buyer's won lots; price, dues or the farmer asked for by parameter | `H-http_20261216-112634.json` (`transporter`) |
| Time on a call (Kannada, simulated line) | **321 s** of Bele speaking over the three calls that take the sample lot from listing to paid (128, 135 and 57 s). Measured from the audio of each prompt, Gemini voice. His own speaking time and a real telephone network are not in it. Telugu was measured in part (106 s and 43 s for calls 1 and 3; the speech service refused call 2), Hindi not at all | `C-call_20261216-010549.json`, `-010813`, `-011209` |
| Scenarios (53 real-life situations, simulated counterparties) | **49 of 53** handled end to end: buyers backing out, late money, short weight, wet crop, a lender disputing the figure, a restart mid-sale. The other four are in `docs/SCENARIOS.md` | `S-scenarios_20261216-1116.json` |
| Speed (M4, local) | API steps p95 ≤ 27 ms. Chronos-2: 35 ms per mandi, 7 s one-time model load | `P-latency_20261209-203956.json` |
| Tests | 488 passing (139 before the finale additions; language tables, call channel, demand view, the transporter role, the buyer's market screens and the harvest machine owner add the rest): money conservation (400 random cases), six approval gates, role keys and one-time code, restart resume, privacy canary over buyer responses, the Cafe's view and logs, every crop end to end, truck sharing, the village load, stale offers, the passbook and its sharing, an advance repaid first, the supply calendar, buyer standing and cooling-off, the last look as a beat, the gate tolerance, the transporter's job board, schedule overlap, cancel and payout, and a privacy canary over transporter, won-lot, nearby and where-to-sell responses, and the price snapshot rebuilt byte for byte from the raw data | `uv run pytest -q` |

See [docs/SCENARIOS.md](docs/SCENARIOS.md) for every scenario, [docs/PARAMETERS.md](docs/PARAMETERS.md) for every number in the product and where it comes from, [docs/BUSINESS.md](docs/BUSINESS.md) for the model, [evidence/README.md](evidence/README.md) for which file each result is read from, and `docs/superseded/` for the working logs (claims ledger, gaps, review fixes).

## Layout

```
src/bele/
  domain/      pure money logic: ranking, settlement, sell-or-store decision, truck pooling, approval gates, the transporter's overlap check (schedule.py)
  forecast/    Agmarknet loader, Chronos-2 + conformal calibration, range service
  agent/       case file (events -> state), orchestrator state machine, messages built from the language tables
  lang/        one table per language (kn, te, hi) and the English mirror: sentences, number words, names, voice
  adapters/    simulated buyers, lender, truck and weighbridge, warehouse, bank (every response says simulated: true)
  voice/       Gemini listening with grounding + plausibility checks; speech out in the case's language (Azure neural voice, Gemini second)
  api/         FastAPI: one-time-code registration, farmer, buyer portal, JanAI Cafe, the call channel (call.py), the transporter and the buyer's won lots (transport.py), the buyer's nearby and where-to-sell screens (market.py), demo controls
  constants.py every number with its source
web/           Vite + React: farmer phone, case file with the take-home ladder, Cafe / buyer / measured panel
eval/          forecast backtest, where/when replay, agent harness, voice eval, latency
evidence/      raw outputs of every run; README.md says which file is of record
```

## Re-run the evidence

```bash
uv run --extra forecast python eval/forecast_backtest.py
uv run --extra forecast python eval/replay_where_when.py
uv run python eval/agent_harness.py --seed 2026
uv run python eval/http_attacks.py
uv run python eval/scenarios.py
uv run python eval/call_walk.py --lang kn   # the sample lot by call; measures prompt audio if a speech key is set
uv run python eval/voice_eval.py        # needs GEMINI_API_KEY in the environment
uv run --extra forecast python eval/latency.py http://127.0.0.1:8000   # server running with BELE_DEMO=1
```

Old evidence files are never deleted. `evidence/README.md` marks which one is of record and why the others were superseded.
