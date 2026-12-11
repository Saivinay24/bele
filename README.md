# Bele (ಬೆಲೆ)

**A selling agent that works for the small farmer, in Kannada.** He speaks one voice note. Bele reads his lot and his debt back to him, gets nearby buyers to bid against each other, and tells him what each offer puts in his hand after his lender and the truck. No truck moves until the buyer's money is in. The crop is weighed at his own gate. The lender is paid first and gives a receipt. Nothing is shared, sold, borrowed or paid without his yes.

**Try it live:** https://bele-demo.centralindia.cloudapp.azure.com (click "Use the sample farmer instead")

**Demo film (3 minutes):** https://youtu.be/Mu4FjY183rA

Tech4Bharat 2026, Problem Statement 6.1 (Agentic AI). Prototype round. Runs end to end on real Agmarknet prices; buyers, the lender, trucks, the warehouse, the bank, settlement and SMS are simulated and labelled, each behind one adapter.

## Run it

```bash
uv run python scripts/setup.py
```

```bash
BELE_DEMO=1 uv run --extra forecast uvicorn bele.api.app:create_app --factory --port 8000
```

For a repeatable stage demo, start on a new database with `BELE_DEMO_IDS=694`: the first sample lot is then always the one the deck and the film show (best bid ₹1,620, ₹14,700 in his hand).

Open http://localhost:8000. Click **Use the sample farmer instead** (or speak a Kannada voice note), answer the questions on the phone, then use the dashed **Demo controls** to close the bid round, move to the buyer's pay-in day, move a day, or inject a failure.

**Who can do what.** Every call carries a signed key. A farmer first proves his mobile number with a one-time code (the SMS gateway is simulated; in demo mode the server hands the SMS back). Only then can he list a lot, and only the key issued for that lot can say yes on it. The JanAI Cafe operator (allow-listed in `BELE_OPERATORS`) sees a need-to-know view of each lot with no debts, no bids and no farmer id; he witnesses a loan after the farmer's own yes, onboards buyers and records a lender's claim. Buyers are onboarded by the Cafe and see a public lot id that opens nothing else. `BELE_DEMO=1` turns on the demo controls, shows the English gloss under the Kannada labels, and hands this one screen the Cafe, demo and a demo buyer key, so the whole story can be shown on one laptop. Leave it off anywhere real.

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

## Measured (numbers of record, all in `evidence/`)

| What | Result | File |
|---|---|---|
| Where to sell, real maize prices 2015 to 2017, farmers at 7 Davangere-cluster mandis, 910 farmer-weeks | **₹100 a quintal more** (₹1,995 on a 20 quintal lot, after the truck) whenever a better buyer than the home mandi was within 60 km, which was **6 weeks in 10**. ₹60.6 a quintal (₹1,212 a lot) averaged over every week of the year. Never worse than selling at home. This is what choosing the place is worth, with yard prices standing in for bids; what the debt costs on top is logged per lot from the first real sale. Measured with the product's own 60 km invite radius and truck costs; the file also holds five other variants of the same replay | `R-where-when_maize_20261210-0923.json` (`where_variants.within_60km`) |
| Village load, truck cost model (20 quintal lots from one cluster) | **₹50 a quintal less on the truck** (₹1,000 a lot) when three neighbours' lots ride one truck to the home mandi; ₹67 to ₹114 a quintal to buyers 60 to 107 km away. Arithmetic on the product's truck costs, checked end to end in `test_village_load_is_told_to_buyers_and_the_farmer_and_pays_what_it_said` (paid = told + the saving) | `P-pool_20261210-1047.json` |
| Usual yard arrivals (supply calendar) | Tonnes each cluster yard receives in each week of the year, as the quarter marks across 2008 to 2017. Davangere, week 50: 1,663 to 2,487 tonnes | computed from `data/raw/maize` by `forecast/data.py` `usual_arrivals` |
| When to sell | Said **sell now 427 times of 427** on held-out years, and was right: storing blindly for 8 weeks would have lost ₹18.1 a quintal after rent, weight loss and interest. Bele says wait only when even the low end of the range beats today after costs, which never happened on this data | same |
| Forecast ranges (80% target), 549 forecasts per horizon | Calibrated coverage **84.7 / 82.0 / 81.1 / 82.9%** at 1 / 2 / 4 / 8 weeks. The raw model alone: 79.6 / 78.3 / 76.7 / 76.5% | `R-forecast_maize_20261208-0951.json` |
| Forecast error (MAPE) | Chronos-2 wins at 8 weeks, the horizon a store decision rests on (6.90% vs 7.38% for "same as last week"), and ties at 4 (5.44% vs 5.49%). What Bele uses is the calibrated range, not the point | same |
| Agent harness, 5 seeds × 40 simulated lots, random failures and a farmer who sometimes says no | **0** violations of 11 money and consent rules (lender never contacted before the farmer's yes; no truck before the buyer's money; told in hand = paid, less only the weighed shortfall and the published moisture cut). **557/557** replayed, expired, wrong-amount, other-lot or operator-only approvals refused. 175 injected failures recovered. 153 paid, 35 stored, 12 handed back. Control with no failures: 0 recoveries | `H-agent_seed*_20261210-113*.json` |
| Attacks on the app's HTTP API (in-process client) | **84/84** held: listing in someone's name, guessing the one-time code, answering for another farmer, telling the lender without him, the Cafe reading debts or live bids, a witness signature before the farmer's yes, forged keys, absurd bids | `H-http_20261210-113205.json` |
| Scenarios (53 real-life situations, simulated counterparties) | **49 of 53** handled end to end: buyers backing out, late money, short weight, wet crop, a lender disputing the figure, a restart mid-sale. The other four are in `docs/SCENARIOS.md` | `S-scenarios_20261210-1137.json` |
| Speed (M4, local) | API steps p95 ≤ 27 ms. Chronos-2: 35 ms per mandi, 7 s one-time model load | `P-latency_20261209-203956.json` |
| Tests | 124 passing: money conservation (400 random cases), six approval gates, role keys and one-time code, restart resume, privacy canary over buyer responses, the Cafe's view and logs, every crop end to end, truck sharing, the village load, stale offers, the passbook and its sharing, an advance repaid first, the supply calendar, buyer standing and cooling-off, the last look as a beat, the gate tolerance | `uv run pytest -q` |

See [docs/SCENARIOS.md](docs/SCENARIOS.md) for every scenario, [docs/PARAMETERS.md](docs/PARAMETERS.md) for every number in the product and where it comes from, [docs/BUSINESS.md](docs/BUSINESS.md) for the model, [evidence/README.md](evidence/README.md) for which file each result is read from, and `docs/superseded/` for the working logs (claims ledger, gaps, review fixes).

## Layout

```
src/bele/
  domain/      pure money logic: ranking, settlement, sell-or-store decision, truck pooling, approval gates
  forecast/    Agmarknet loader, Chronos-2 + conformal calibration, range service
  agent/       case file (events -> state), orchestrator state machine, Kannada/English messages
  adapters/    simulated buyers, lender, truck and weighbridge, warehouse, bank (every response says simulated: true)
  voice/       Gemini listening with grounding + plausibility checks; Kannada speech out (Azure neural voice, Gemini second)
  api/         FastAPI: one-time-code registration, farmer, buyer portal, JanAI Cafe, demo controls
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
uv run python eval/voice_eval.py        # needs GEMINI_API_KEY in the environment
uv run --extra forecast python eval/latency.py http://127.0.0.1:8000   # server running with BELE_DEMO=1
```

Old evidence files are never deleted. `evidence/README.md` marks which one is of record and why the others were superseded.
