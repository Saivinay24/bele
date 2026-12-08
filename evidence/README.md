# Evidence index

Numbers of record are the newest file of each kind. Older files are kept (never deleted) and superseded:

| File | Status |
|---|---|
| R-forecast_maize_20261208-0949.json | superseded: 8 markets, before Harappana Halli was added |
| R-forecast_maize_20261208-0950.json | superseded: identical protocol, rerun to dump per-origin forecasts |
| R-where-when_maize_20261208-0950.json | superseded: split rule was not chosen on the calibration period (+Rs 4/qtl, lost money in 143 of 300 store calls) |
| forecasts_test_maize.csv | superseded by forecasts_maize.csv (adds calibration split) |
| R-forecast_maize_20261208-0951.json | **of record** |
| R-where-when_maize_20261208-0951.json | **of record** |
| H-agent_seed*_20261208-0957/0958.json | superseded: case ids were uuids, so the simulated market differed run to run; not reproducible |
| H-agent_seed{2026,11,99,4242,7}_20261208-1019xx.json | **of record**: seeded ids; seed 2026 run twice, files byte-identical (101921 vs 101924) |
| H-agent_seed7_20261208-101945.json | **of record (control)**: --fail-p 0, zero recoveries, proves recoveries are caused by the injected failures |
| T-all_20261208-0958.txt, T-domain_20261208-0948.txt | test logs at those commits |
| E-voice_20261208-1014.json | **partial, not a result**: 21 of 30 cases errored (20 = Gemini TTS daily quota 429 while *making* the test audio, 1 = 503). 9 completed |
| E-voice-rescore_20261208-1016.json | same 9 model outputs re-scored after two fixes made *after reading the run*: (1) scorer accepted only Latin "Shivanna" when the model wrote the same name in Kannada (ಶಿವಣ್ಣ); (2) plausibility check added (lot outside 2 to 500 qtl, or dues with no name, is asked back). 7/9 lots fully right; both wrong fields now flagged. Full rerun pending quota |

## Harness summary of record (seeded ids)

| Seed | Lots | Paid | Stored | Stopped | Failures injected and recovered | Approval attacks refused | Invariant violations |
|---|---|---|---|---|---|---|---|
| 2026 | 40 | 28 | 12 | 0 | 13 | 85/85 | 0 |
| 11 | 40 | 20 | 19 | 1 | 18 | 88/88 | 0 |
| 99 | 40 | 31 | 9 | 0 | 17 | 89/89 | 0 |
| 4242 | 40 | 20 | 19 | 1 | 15 | 88/88 | 0 |
| 7 | 40 | 36 | 4 | 0 | 31 | 95/95 | 0 |
| 7 control (no failures) | 40 | 35 | 5 | 0 | 0 | 80/80 | 0 |

"Stopped" = every bidder backed out and the agent handed the lot back to the farmer and the Cafe operator instead of guessing. That is the designed outcome, not a crash.

## Speed of record

| File | Status |
|---|---|
| P-latency_20261208-102510.json | superseded: labelled a cached read as "rank + Chronos ranges" (2.5 ms); the step actually runs inside the advance call |
| P-latency_20261208-102536.json | **of record**: steps 2 to 35 ms p95; Chronos-2 cold call 37 ms p50 per mandi after a 7.0 s model load (M4 MPS) |
