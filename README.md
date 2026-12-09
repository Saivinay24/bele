# Bele (ಬೆಲೆ)

**A selling agent that works for the small farmer, in Kannada.** He speaks one voice note. Bele gets nearby buyers to bid against each other, ranks them by what actually reaches his hand, gives the trader he owes one fair last look, says honestly whether waiting is worth it, and settles the money so the trader is paid first and the farmer gets the rest. Nothing is sold, borrowed or paid without his yes.

Tech4Bharat 2026, Problem Statement 6.1 (Agentic AI). Prototype round.

## Run it

```bash
uv run python scripts/setup.py
```

```bash
BELE_DEMO=1 uv run --extra forecast uvicorn bele.api.app:create_app --factory --port 8000
```

Open http://localhost:8000. Click **Use the sample farmer instead** (or speak a Kannada voice note), say yes, then use the dashed **Demo controls** to close the bid round, move a day, or inject a failure.

**Who can do what.** Every call carries a signed key. The farmer gets a key for his own lot when he lists it, and only that key can say yes on it. The JanAI Cafe operator (allow-listed in `BELE_OPERATORS`) can see cases, co-sign loans and onboard buyers. Buyers are onboarded by the Cafe and see a public lot id that opens nothing else. `BELE_DEMO=1` turns on the demo controls and hands this one screen the Cafe, demo and a demo buyer key, so the whole story can be shown on one laptop. Leave it off anywhere real.

`setup.py` downloads the real Agmarknet maize history (public mirror, SHA-256 pinned), builds the web app and runs the tests. Works on macOS, Linux and Windows (Python 3.12 + [uv](https://docs.astral.sh/uv/), Node 20+). Voice needs `GEMINI_API_KEY` in `.env`; without it everything else still runs and the voice buttons say so.

## What it does, step by step

| Step | What Bele does | What is real |
|---|---|---|
| 1. Hear | Kannada or mixed voice note becomes a draft lot. Every field is checked against the words actually said; a value not found in the transcript, a lot outside 2 to 500 quintal, or dues with no name is asked back, not acted on | Gemini understanding, real |
| 2. Consent | Reads the lot back and asks, in one question, to share the lot (without name, village or phone) and to note what he owes. His yes is logged as two approvals; nothing moves before both | Real |
| 3. Bids | Sealed bid round to buyers within 60 km, widened once if too few bid. Buyers see crop, quantity and area only. One live bid per buyer, priced within 0.6x to 1.5x of the market. Offers expire after 48 h and buyers are asked again | Buyers simulated, labelled |
| 4. Rank | Take-home ladder: price minus truck, commission, weighing loss, waiting for payment, road spoilage | Real logic, real distances |
| 5. Match or release | The trader he owes can match the best bid once, on take-home at the home mandi: the farmer keeps at least what the best bid leaves him. If he matches, his dues are netted off openly. If not, the winning buyer pays the dues first. Whatever stays owed is said aloud on the slip | Trader simulated |
| 6. Sell or store | Chronos-2 forecast of the mandi price as a calibrated 80% range. Bele says wait only if even the low end, after the same selling costs as today plus storage rent, shrinkage and loan interest, beats today's take-home by ₹50/qtl | Real model on real data |
| 7. Store | Warehouse receipt, pledge loan co-signed by the JanAI Cafe operator, first loan payout clears the trader | Warehouse and lender simulated |
| 8. Settle | Truck collects at the next loading slot, so neighbours going the same way share it and the cost is re-split by weight. Slip read aloud: buyer paid, trader or bank first, truck, farmer, what is still owed. Whole rupees, balanced to the paisa, and what was read out is exactly what is paid. Pays out only on his yes. Buyer payment is checked at pickup and again 2, 24 and 48 h later, with a reminder each time it is missing; after that the Cafe steps in | Settlement simulated |

Every step is an event in an append-only case file. Kill the server mid-case and it resumes at the same step.

## Measured (numbers of record, all in `evidence/`)

| What | Result | File |
|---|---|---|
| Where to sell, held-out 2015 to 2017, farmers at 7 Davangere-cluster mandis | **+₹71.9/qtl** mean over selling at the home mandi, net of transport (median +₹24, so a few big weeks lift the mean), **₹1,438** per 20 qtl lot; a better option existed in 62.6% of 910 farmer-weeks. Modal mandi prices stand in for bids | `R-where-when_maize_20261208-2131.json` |
| When to sell | Said "wait" **0** times in 427 held-out decisions: on these years waiting never cleared the bar after costs. Always storing 8 weeks would have lost ₹18.1/qtl. The value shown is refusing a bad wait, not finding a good one | same |
| Forecast ranges (80% target), 549 forecasts per horizon | Calibrated coverage **84.7 / 82.0 / 81.1 / 82.9%** at 1 / 2 / 4 / 8 weeks. The raw model alone: 79.6 / 78.3 / 76.7 / 76.5% | `R-forecast_maize_20261208-0951.json` |
| Forecast error (MAPE) | "Same as last week" is slightly better at 1 and 2 weeks (3.14% vs 3.30%, 4.04% vs 4.11%), they tie at 4 (5.49% vs 5.44%), Chronos-2 wins at 8 (6.90% vs 7.38%; seasonal-naive 9.06%). We claim calibrated ranges, not a better point forecast | `R-forecast_maize_20261208-0951.json` |
| Agent harness, 5 seeds × 40 lots with random failures | **0** invariant violations (incl. what was read out = what was paid), **451/451** replayed, expired, wrong-amount, other-lot or operator-only approvals refused, 119 injected failures recovered. Control with no failures: 0 recoveries | `H-agent_seed*_20261208-213*.json` |
| Attacks on the live HTTP API | **43/43** held: no key, wrong role, another lot's key, forged keys, a tap pretending to be a voice yes, absurd bids, impossible listings | `H-http_20261208-213106.json` |
| Scenarios (36 real-life situations) | 35 behave as expected. Still failing: a number misheard as another plausible number (20 as 25) is not flagged; only the read-back catches it | `S-scenarios_20261208-2133.json` |
| Voice (partial) | Of 8 synthetic phone-quality Kannada notes that ran, 6 fully right, crop and quantity 8/8. Not flagged: an interest rate misheard (2 instead of 2.5 rupees) and a debt left out. 22 of 30 errored (Gemini overload and quota); no accuracy % claimed | `E-voice_20261208-2016.json` |
| Speed (M4, local) | API steps p95 ≤ 35 ms. Chronos-2: 37 ms per mandi, 7 s one-time model load | `P-latency_20261208-102536.json` |
| Tests | 80 passing: money conservation (400 random cases), approval gates, role keys, restart resume, privacy canary over buyer responses and logs, every crop end to end, truck sharing, stale offers, adapter labels | `uv run pytest -q` |

What these numbers are not: the bids, trucks, warehouse and bank are simulated, so no number above is a field result. See [CLAIMS.md](CLAIMS.md) for exactly what each claim rests on, [HONEST_LOG.md](HONEST_LOG.md) for what failed on the way, and [GAPS.md](GAPS.md) for what is not built.

## Layout

```
src/bele/
  domain/      pure money logic: ranking, settlement, sell-or-store decision, truck pooling, approval gates
  forecast/    Agmarknet loader, Chronos-2 + conformal calibration, range service
  agent/       case file (events -> state), orchestrator state machine, Kannada/English messages
  adapters/    simulated buyers, trader, truck, warehouse, lender (every response says simulated: true)
  voice/       Gemini listening with grounding + plausibility checks, Kannada speech out
  api/         FastAPI: farmer, buyer portal, JanAI Cafe, demo controls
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
uv run python eval/voice_eval.py
```

Old evidence files are never deleted. `evidence/README.md` marks which one is of record and why the others were superseded.
