# Bele (ಬೆಲೆ)

**A selling agent that works for the small farmer, in Kannada.** He speaks one voice note. Bele reads his lot and his debt back to him, gets nearby buyers to bid against each other, and tells him what each offer puts in his hand after his lender and the truck. No truck moves until the buyer's money is in. The crop is weighed at his own gate. The lender is paid first and gives a receipt. Nothing is shared, sold, borrowed or paid without his yes.

Tech4Bharat 2026, Problem Statement 6.1 (Agentic AI). Prototype round. Buyers, the lender, trucks, the warehouse, the bank, settlement and SMS are simulated and labelled. No farmer, trader or buyer has used it yet.

## Run it

```bash
uv run python scripts/setup.py
```

```bash
BELE_DEMO=1 uv run --extra forecast uvicorn bele.api.app:create_app --factory --port 8000
```

Open http://localhost:8000. Click **Use the sample farmer instead** (or speak a Kannada voice note), answer the questions on the phone, then use the dashed **Demo controls** to close the bid round, move to the buyer's pay-in day, move a day, or inject a failure.

**Who can do what.** Every call carries a signed key. A farmer first proves his mobile number with a one-time code (the SMS gateway is simulated; in demo mode the server hands the SMS back). Only then can he list a lot, and only the key issued for that lot can say yes on it. The JanAI Cafe operator (allow-listed in `BELE_OPERATORS`) sees a need-to-know view of each lot with no debts, no bids and no farmer id; he witnesses a loan after the farmer's own yes, onboards buyers and records a lender's claim. Buyers are onboarded by the Cafe and see a public lot id that opens nothing else. `BELE_DEMO=1` turns on the demo controls, shows the English gloss under the Kannada labels, and hands this one screen the Cafe, demo and a demo buyer key, so the whole story can be shown on one laptop. Leave it off anywhere real.

`setup.py` downloads the real Agmarknet maize history (public mirror, SHA-256 pinned), builds the web app and runs the tests. Works on macOS, Linux and Windows (Python 3.12 + [uv](https://docs.astral.sh/uv/), Node 20+). Voice needs `GEMINI_API_KEY` in `.env`; without it everything else still runs and the phone works by buttons.

## What it does, step by step

| Step | What Bele does | What is real |
|---|---|---|
| 1. Hear | Kannada or mixed voice note becomes a draft lot. Every field is checked against the words actually said (number words 1 to 99, halves, hundreds, thousands). Asked back, not acted on: a value not in the words, a lot outside 2 to 500 quintal, bags with no weight per bag, a debt in the words that no field holds, a rate that does not match the words, dues with no name or no months | Gemini understanding, real |
| 2. Read back and consent | The lot, then the debt in full: amount, rate as rupees per hundred per month, months, today's total. "Is this what his book will say?" If he mentioned no debt, that is said aloud too. One yes shares the lot (no name, village, phone or debt) and notes the dues | Real |
| 3. The lender question | Its own question and its own yes: may the lender be told? Yes: the lender confirms the figure or answers with his own, and gets one last look later. No: nobody contacts him; he is still paid first. If the lender's book says more, only the farmer decides which figure is paid; the difference is written on the slip, never paid by Bele alone | Lender simulated |
| 4. Bids | Sealed bids from buyers within 60 km, widened once if too few. Buyers see crop, quantity, area and the rules: pay before pickup, farm-gate weighing, the moisture table, whether a last look applies. Bids are sealed for everyone, the Cafe and the farmer's own screen included, until the round closes | Buyers simulated |
| 5. Rank and offer | Ranked by take-home: price minus truck, weighing loss, the wait for the buyer's money, spoilage. One decision per turn: the best offer in full, ending on what reaches his hand after the lender and the truck; the others in one line each. If he said what his own trader quoted, the gap is logged, and he is told when no offer beats it | Real logic, real distances |
| 6. Choose, then confirm | Naming an offer commits nothing. Bele reads back the buyer, the in-hand figure and the rules, and only a yes to that sells | Real |
| 7. Money before the truck | The buyer pays into settlement first. No money on the promised day: reminders 2, 24 and 48 hours later, then his bid is dropped. The crop never left the farm. The farmer can cancel until loading | Settlement simulated |
| 8. Weigh at the farm gate | Weight and moisture are read before loading. A short weight or a wet crop changes the slip by a table buyers saw before bidding. A bigger cut claimed later at the buyer's gate is recorded for the Cafe and not applied. Too wet or far too light: not loaded, buyer refunded | Weighbridge and meter simulated |
| 9. Slip and payout | Read aloud in whole rupees: sale, lender or bank first, truck, farmer, what is still owed or disputed, and the figure he was told when he chose if it changed. Pays out only on his yes. A no holds the money and tells the Cafe. The lender acknowledges in full or in part; if he does not, the bank reference is the farmer's proof. A written copy of each commitment goes by SMS | SMS simulated |
| 10. Sell or store | Chronos-2 forecast as a calibrated 80% range. Bele says wait only if even the low end, after the same selling costs plus rent, shrinkage and loan interest, beats today by ₹50 a quintal. Storing needs his confirm and then the Cafe operator's signature as a witness, not a guarantor | Real model on real data; warehouse and lender simulated |

Every step is an event in an append-only case file. Kill the server mid-case and it resumes at the same step.

## Measured (numbers of record, all in `evidence/`)

| What | Result | File |
|---|---|---|
| Where to sell, real maize prices 2015 to 2017, farmers at 7 Davangere-cluster mandis, 910 farmer-weeks | **₹16.4 to ₹36.8 a quintal** on realistic assumptions (buyers within 60 km, a tractor trip to the home mandi): ₹36.8 (₹736 on a 20 quintal lot) if he knows today's price before the crop moves, which is what a firm bid gives him; ₹16.4 (₹327) on week-old prices, where he does worse than home in 10.9% of weeks. The median gain is ₹0: most weeks the home mandi is as good. With hindsight and no limits the upper bound is ₹71.9 (median ₹24, ₹1,438 a lot, a better option in 62.6% of weeks). Mandi prices stand in for bids. This measures choosing a mandi. What the debt costs him is not measured | `R-where-when_maize_20261209-2031.json` |
| When to sell | Said "wait" **0** times in 427 held-out decisions. Always storing 8 weeks would have lost ₹18.1 a quintal. The timing half of the problem shows no gain on this data; what is shown is that Bele does not send him into a losing wait | same |
| Forecast ranges (80% target), 549 forecasts per horizon | Calibrated coverage **84.7 / 82.0 / 81.1 / 82.9%** at 1 / 2 / 4 / 8 weeks. The raw model alone: 79.6 / 78.3 / 76.7 / 76.5% | `R-forecast_maize_20261208-0951.json` |
| Forecast error (MAPE) | "Same as last week" is slightly better at 1 and 2 weeks (3.14% vs 3.30%, 4.04% vs 4.11%), they tie at 4 (5.49% vs 5.44%), Chronos-2 wins at 8 (6.90% vs 7.38%). We claim calibrated ranges, not a better point forecast | same |
| Agent harness, 5 seeds × 40 simulated lots, random failures and a farmer who sometimes says no | **0** violations of 11 money and consent rules (lender never contacted before the farmer's yes; no truck before the buyer's money; told in hand = paid, less only the weighed shortfall and the published moisture cut). **557/557** replayed, expired, wrong-amount, other-lot or operator-only approvals refused. 175 injected failures recovered. 153 paid, 35 stored, 12 handed back. Control with no failures: 0 recoveries | `H-agent_seed*_20261209-2039*.json` |
| Attacks on the live HTTP API | **84/84** held: listing in someone's name, guessing the one-time code, answering for another farmer, telling the lender without him, the Cafe reading debts or live bids, a witness signature before the farmer's yes, forged keys, absurd bids | `H-http_20261209-203936.json` |
| Scenarios (53 real-life situations, simulated counterparties) | 49 behave as expected. Not handled, recorded as failures: a number misheard as another plausible number (S22), a debt nobody declares (S48), a buyers' ring (S51), a coerced yes (S52) | `S-scenarios_20261209-2039.json` |
| Voice | Not measured on people. The test audio is synthetic speech, made and heard by the same vendor. The last completed run is partial: 8 of 30 notes ran (the rest hit overload or quota), 6 fully right, crop and quantity right in all 8; both misses were on the debt, and the checks written since then target exactly those. A rerun on 9 Dec hit the speech quota again. No accuracy figure is claimed | `E-voice_20261208-2016.json` |
| Speed (M4, local) | API steps p95 ≤ 27 ms. Chronos-2: 35 ms per mandi, 7 s one-time model load | `P-latency_20261209-203956.json` |
| Tests | 111 passing: money conservation (400 random cases), six approval gates, role keys and one-time code, restart resume, privacy canary over buyer responses, the Cafe's view and logs, every crop end to end, truck sharing, stale offers, and 18 tests for the jury-review fixes | `uv run pytest -q` |

What these numbers are not: every counterparty is simulated, so none of them is a field result. See [CLAIMS.md](CLAIMS.md) for what each claim rests on, [HONEST_LOG.md](HONEST_LOG.md) for what failed on the way, [GAPS.md](GAPS.md) for what is not built or not solved, and [docs/HUMAN_TODO.md](docs/HUMAN_TODO.md) for what only people can add.

## Layout

```
src/bele/
  domain/      pure money logic: ranking, settlement, sell-or-store decision, truck pooling, approval gates
  forecast/    Agmarknet loader, Chronos-2 + conformal calibration, range service
  agent/       case file (events -> state), orchestrator state machine, Kannada/English messages
  adapters/    simulated buyers, lender, truck and weighbridge, warehouse, bank (every response says simulated: true)
  voice/       Gemini listening with grounding + plausibility checks, Kannada speech out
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
