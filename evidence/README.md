# Evidence index

Numbers of record are the newest file of each kind. Older files are kept (never deleted) and superseded:

| File | Status |
|---|---|
| R-forecast_maize_20261208-0949.json | superseded: 8 markets, before Harappana Halli was added |
| R-forecast_maize_20261208-0950.json | superseded: identical protocol, rerun to dump per-origin forecasts |
| R-where-when_maize_20261208-0950.json | superseded: split rule was not chosen on the calibration period (+Rs 4/qtl, lost money in 143 of 300 store calls) |
| forecasts_test_maize.csv | superseded by forecasts_maize.csv (adds calibration split) |
| R-forecast_maize_20261208-0951.json | **of record** |
| R-where-when_maize_20261208-0951.json | superseded: the wait rule compared the gross future range to today's take-home after selling costs, which favoured waiting (6 waits, 5 paid). Fixed in 7976792 |
| R-where-when_maize_20261208-2131.json | **of record**: same selling costs taken off both sides; where = +Rs 71.9/qtl (unchanged), when = 0 waits in 427 held-out decisions |
| H-agent_seed*_20261208-0957/0958.json | superseded: case ids were uuids, so the simulated market differed run to run; not reproducible |
| H-agent_seed{2026,11,99,4242,7}_20261208-1019xx.json, H-agent_seed7_20261208-101945.json | superseded: run before slip amounts were made whole rupees (HONEST_LOG 15); same headline numbers |
| H-agent_seed{2026,11,99,4242,7}_20261208-2000xx.json, H-agent_seed7_20261208-200044.json | superseded: run before the blind-eval fixes (pickup slots, stale offers, re-auction, truck sharing, replay attack, I8 told = paid) |
| H-agent_seed*_20261208-2129xx.json | superseded, **failed runs kept on purpose**: harness bug, the replay attack copied an approval and overwrote the id lookup, so I1/I2/I3 were flagged on cases that were fine. Fixed by resolving approvals in event order (HONEST_LOG 21) |
| H-agent_seed{2026,11,99,4242}_20261208-2130xx.json (2026: 213014), H-agent_seed7_20261208-213452.json | **of record**: 200 lots, 0 violations, 451/451 attacks refused, 119 recoveries; seed 2026 run twice, identical outcomes (212957 vs 213014) |
| H-agent_seed7_20261208-213002.json | **of record (control)**: --fail-p 0, zero recoveries, 78/78 refused |
| H-http_20261208-213106.json | **of record**: 43 attacks on the live HTTP API (no key, wrong role, other lot's key, forged keys, lies in the body), 43 held |
| T-all_20261208-0958.txt, T-domain_20261208-0948.txt | test logs at those commits |
| E-voice_20261208-1014.json | **partial, not a result**: 21 of 30 cases errored (20 = Gemini TTS daily quota 429 while *making* the test audio, 1 = 503). 9 completed |
| S-scenarios_20261208-1957.json | superseded: before S35 was added and before restart was split into S28 (live ids) and S28b (seeded ids) |
| S-scenarios_20261208-1959.json | superseded: ran while `src/` was mid-edit for whole-rupee slips; S02 compared against the old interest rounding |
| S-scenarios_20261208-2001.json | superseded: 25/36 before the fixes |
| S-scenarios_20261208-2131.json | superseded: old script run against the fixed code (no keys, instant pickup), 13/36, not a measurement of the product |
| S-scenarios_20261208-2133.json | **of record**: 36 scenarios, 35 behave as expected; S22 (20 heard as 25) is still not flagged |
| E-voice_20261208-2016.json | **partial, not a result**: 22 of 30 errored (15 listening: Gemini 503/429; 7 making the audio: TTS 429). Of 8 completed, 6 lots fully right, crop and quantity 8/8; 3 real wrong fields not flagged, 1 scorer bug (HONEST_LOG 22). Rerun pending quota |
| E-voice-rescore_20261208-1016.json | same 9 model outputs re-scored after two fixes made *after reading the run*: (1) scorer accepted only Latin "Shivanna" when the model wrote the same name in Kannada (ಶಿವಣ್ಣ); (2) plausibility check added (lot outside 2 to 500 qtl, or dues with no name, is asked back). 7/9 lots fully right; both wrong fields now flagged. Full rerun pending quota |

## Harness summary of record (seeded ids)

| Seed | Lots | Paid | Stored | Stopped | Failures injected and recovered | Approval attacks refused | Invariant violations |
|---|---|---|---|---|---|---|---|
| 2026 | 40 | 33 | 7 | 0 | 23 | 96/96 | 0 |
| 11 | 40 | 29 | 9 | 2 | 22 | 89/89 | 0 |
| 99 | 40 | 34 | 4 | 2 | 28 | 90/90 | 0 |
| 4242 | 40 | 30 | 9 | 1 | 21 | 89/89 | 0 |
| 7 | 40 | 40 | 0 | 0 | 25 | 87/87 | 0 |
| **total** | **200** | **166** | **29** | **5** | **119** | **451/451** | **0** |
| 7 control (no failures) | 40 | 37 | 2 | 1 | 0 | 78/78 | 0 |

Attack mix over the 200 lots: wrong amount 95, replay of a used yes 88, expired 89, operator-only yes 87, yes for another case 92.

"Stopped" = every bidder backed out and the agent handed the lot back to the farmer and the Cafe operator instead of guessing. That is the designed outcome, not a crash.

## Speed of record

| File | Status |
|---|---|
| P-latency_20261208-102510.json | superseded: labelled a cached read as "rank + Chronos ranges" (2.5 ms); the step actually runs inside the advance call |
| P-latency_20261208-102536.json | **of record**: steps 2 to 35 ms p95; Chronos-2 cold call 37 ms p50 per mandi after a 7.0 s model load (M4 MPS) |
