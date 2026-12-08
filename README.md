# Bele (ಬೆಲೆ)

**A selling agent that works for the small farmer, in Kannada.** He speaks one voice note. Bele gets nearby buyers to bid against each other, ranks them by what actually reaches his hand, gives the trader he owes one fair last look, says honestly whether waiting is worth it, and settles the money so the trader is paid first and the farmer gets the rest. Nothing is sold, borrowed or paid without his yes.

Tech4Bharat 2026, Problem Statement 6.1 (Agentic AI). Prototype round.

## Run it

```bash
uv run python scripts/setup.py
```

```bash
uv run --extra forecast uvicorn bele.api.app:create_app --factory --port 8000
```

Open http://localhost:8000. Click **Use the sample farmer instead** (or speak a Kannada voice note), say yes, then use the dashed **Demo controls** to close the bid round, move a day, or inject a failure.

`setup.py` downloads the real Agmarknet maize history (public mirror, SHA-256 pinned), builds the web app and runs the tests. Works on macOS, Linux and Windows (Python 3.12 + [uv](https://docs.astral.sh/uv/), Node 20+). Voice needs `GEMINI_API_KEY` in `.env`; without it everything else still runs and the voice buttons say so.

## What it does, step by step

| Step | What Bele does | What is real |
|---|---|---|
| 1. Hear | Kannada or mixed voice note becomes a draft lot. Every field is checked against the words actually said; a value not found in the transcript, a lot outside 2 to 500 quintal, or dues with no name is asked back, not acted on | Gemini understanding, real |
| 2. Consent | Reads the lot back and asks, in one question, to share the lot (without name, village or phone) and to note what he owes. His yes is logged as two approvals; nothing moves before both | Real |
| 3. Bids | Sealed bid round to buyers within 60 km. Buyers see crop, quantity and area only | Buyers simulated, labelled |
| 4. Rank | Take-home ladder: price minus truck, commission, weighing loss, waiting for payment, road spoilage | Real logic, real distances |
| 5. Match or release | The trader he owes can match the best bid once. If he does, his dues are netted off at the market price. If not, the winning buyer pays the dues first | Trader simulated |
| 6. Sell or store | Chronos-2 forecast of the mandi price as a calibrated 80% range. Bele says wait only if even the low end, after storage rent, shrinkage and loan interest, beats today's best by ₹50/qtl | Real model on real data |
| 7. Store | Warehouse receipt, pledge loan co-signed by the JanAI Cafe operator, first loan payout clears the trader | Warehouse and lender simulated |
| 8. Settle | Slip read aloud: buyer paid, trader or bank first, truck, farmer. Money in integer paise, balanced to the paisa. Pays out only on his yes | Settlement simulated |

Every step is an event in an append-only case file. Kill the server mid-case and it resumes at the same step.

## Measured (numbers of record, all in `evidence/`)

| What | Result | File |
|---|---|---|
| Where to sell, held-out 2015 to 2017, 9 Karnataka maize markets | **+₹71.9/qtl** mean over selling at the home mandi (median +₹24), **₹1,438** per 20 qtl lot; a better option existed in 62.6% of 910 farmer-weeks | `R-where-when_maize_20261208-0951.json` |
| When to sell | Said "wait" 6 times in 427 decisions; 5 paid off, averaging +₹49.4/qtl after costs; worst −₹19.7. Always storing 8 weeks would lose ₹18.1/qtl | same |
| Forecast ranges (80% target), 549 forecasts per horizon | Calibrated coverage **84.7 / 82.0 / 81.1 / 82.9%** at 1 / 2 / 4 / 8 weeks. The raw model alone: 79.6 / 78.3 / 76.7 / 76.5% | `R-forecast_maize_20261208-0951.json` |
| Forecast error (MAPE) | Chronos-2 ties persistence up to 4 weeks (5.44% vs 5.49%), beats it at 8 weeks (6.90% vs 7.38%; seasonal-naive 9.06%) | same |
| Agent harness, 5 seeds × 40 lots with random failures | **0** invariant violations, **445/445** forged, replayed, expired or wrong-amount approvals refused, 94 injected failures recovered. Control with no failures: 0 recoveries | `H-agent_seed*_20261208-1019*.json` |
| Voice (partial) | 7/9 synthetic phone-quality Kannada notes fully right; both wrong fields were flagged and asked back. 21 of 30 test notes could not be generated (speech quota); rerun pending | `E-voice-rescore_20261208-1016.json` |
| Speed (M4, local) | API steps p95 ≤ 35 ms. Chronos-2: 37 ms per mandi, 7 s one-time model load | `P-latency_20261208-102536.json` |
| Tests | 46 passing: money conservation (400 random cases), approval attacks, restart resume, privacy canary over buyer responses and logs, adapter labels | `T-all_*.txt` |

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
uv run python eval/voice_eval.py
```

Old evidence files are never deleted. `evidence/README.md` marks which one is of record and why the others were superseded.

## Research and design notes

The evidence behind the idea (trader credit, e-NAM, warehouse finance, forecasting literature) and the original design are in [RESEARCH.md](RESEARCH.md), with the files under `research/`, `design/` and the idea-round deck under `deck/`.
