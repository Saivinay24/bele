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
| R-where-when_maize_20261208-2131.json | superseded on 9 Dec by the new-flow runs below; was of record for the old flow: same selling costs taken off both sides; where = +Rs 71.9/qtl (unchanged), when = 0 waits in 427 held-out decisions |
| H-agent_seed*_20261208-0957/0958.json | superseded: case ids were uuids, so the simulated market differed run to run; not reproducible |
| H-agent_seed{2026,11,99,4242,7}_20261208-1019xx.json, H-agent_seed7_20261208-101945.json | superseded: run before slip amounts were made whole rupees (HONEST_LOG 15); same headline numbers |
| H-agent_seed{2026,11,99,4242,7}_20261208-2000xx.json, H-agent_seed7_20261208-200044.json | superseded: run before the blind-eval fixes (pickup slots, stale offers, re-auction, truck sharing, replay attack, I8 told = paid) |
| H-agent_seed*_20261208-2129xx.json | superseded, **failed runs kept on purpose**: harness bug, the replay attack copied an approval and overwrote the id lookup, so I1/I2/I3 were flagged on cases that were fine. Fixed by resolving approvals in event order (HONEST_LOG 21) |
| H-agent_seed{2026,11,99,4242}_20261208-2130xx.json (2026: 213014), H-agent_seed7_20261208-213452.json | superseded on 9 Dec by the new-flow runs below; was of record for the old flow: 200 lots, 0 violations, 451/451 attacks refused, 119 recoveries; seed 2026 run twice, identical outcomes (212957 vs 213014) |
| H-agent_seed7_20261208-213002.json | superseded on 9 Dec; was the control of record for the old flow: --fail-p 0, zero recoveries, 78/78 refused |
| H-http_20261208-213106.json | superseded on 9 Dec by the new-flow runs below; was of record for the old flow: 43 attacks on the live HTTP API (no key, wrong role, other lot's key, forged keys, lies in the body), 43 held |
| T-all_20261208-0958.txt, T-domain_20261208-0948.txt | test logs at those commits |
| E-voice_20261208-1014.json | **partial, not a result**: 21 of 30 cases errored (20 = Gemini TTS daily quota 429 while *making* the test audio, 1 = 503). 9 completed |
| S-scenarios_20261208-1957.json | superseded: before S35 was added and before restart was split into S28 (live ids) and S28b (seeded ids) |
| S-scenarios_20261208-1959.json | superseded: ran while `src/` was mid-edit for whole-rupee slips; S02 compared against the old interest rounding |
| S-scenarios_20261208-2001.json | superseded: 25/36 before the fixes |
| S-scenarios_20261208-2131.json | superseded: old script run against the fixed code (no keys, instant pickup), 13/36, not a measurement of the product |
| S-scenarios_20261208-2133.json | superseded on 9 Dec by the new-flow runs below; was of record for the old flow: 36 scenarios, 35 behave as expected; S22 (20 heard as 25) is still not flagged |
| E-voice_20261208-2016.json | **partial, not a result**: 22 of 30 errored (15 listening: Gemini 503/429; 7 making the audio: TTS 429). Of 8 completed, 6 lots fully right, crop and quantity 8/8; 3 real wrong fields not flagged, 1 scorer bug (HONEST_LOG 22). Rerun pending quota |
| E-voice-rescore_20261208-1016.json | same 9 model outputs re-scored after two fixes made *after reading the run*: (1) scorer accepted only Latin "Shivanna" when the model wrote the same name in Kannada (ಶಿವಣ್ಣ); (2) plausibility check added (lot outside 2 to 500 qtl, or dues with no name, is asked back). 7/9 lots fully right; both wrong fields now flagged. Full rerun pending quota |
| **Runs of 9 Dec 2026, after the jury review (new flow: money before the truck, lender as a party, in-hand consent)** | |
| R-where-when_maize_20261209-2031.json | **of record**: adds the realistic variants. Upper bound +Rs 71.9/qtl (unchanged); within 60 km and tractor to home, same-week price: +Rs 36.8; all three corrections (week-old prices): +Rs 16.4, median 0, worse than home in 10.9% of weeks. When: 0 waits in 427 (unchanged). Supersedes R-where-when_maize_20261208-2131.json |
| H-agent_seed{2026,11,99,4242,7}_20261209-2026xx.json | superseded: first run on the new flow, before the simulated farmer's cancel was made one draw per lot (it cancelled 9 to 13 sales in 40); 0 violations then too |
| H-agent_seed{2026 (203908),11,99,4242,7 (203917)}_20261209-2039xx.json | **of record**: 200 lots, 0 violations of I1 to I11, 557/557 attacks refused, 175 recoveries; seed 2026 run twice with identical outcomes (203906 vs 203908) |
| H-agent_seed7_20261209-203903.json | **of record (control)**: --fail-p 0, zero recoveries, 102/102 refused |
| H-http_20261209-203008.json | superseded: 84 of 84, before one probe was respecified |
| H-http_20261209-203923.json | superseded, **failed run kept on purpose**: 83 of 84, our probe was wrong, not the product (HONEST_LOG 26) |
| H-http_20261209-203936.json | **of record**: 84 attacks on the live HTTP API, 84 held |
| S-scenarios_20261209-2026.json, -2027.json, -2028.json, -2029.json | superseded: written while the scenario script was being moved to the new flow and S36 to S52 were being added |
| S-scenarios_20261209-2039.json | **of record**: 53 scenarios, 49 behave as expected; S22, S48, S51, S52 are recorded as not handled |
| P-latency_20261209-203956.json | **of record**: new flow; API steps p95 up to 26.4 ms; Chronos-2 35 ms p50 per mandi after a 7.0 s load |

## Harness summary of record (seeded ids, 9 Dec 2026)

| Seed | Lots | Paid | Stored | Stopped | Failures injected and recovered | Approval attacks refused | Invariant violations |
|---|---|---|---|---|---|---|---|
| 2026 | 40 | 36 | 4 | 0 | 26 | 106/106 | 0 |
| 11 | 40 | 24 | 16 | 0 | 23 | 112/112 | 0 |
| 99 | 40 | 23 | 9 | 8 | 46 | 110/110 | 0 |
| 4242 | 40 | 33 | 6 | 1 | 36 | 113/113 | 0 |
| 7 | 40 | 37 | 0 | 3 | 44 | 116/116 | 0 |
| **total** | **200** | **153** | **35** | **12** | **175** | **557/557** | **0** |
| 7 control (no failures) | 40 | 38 | 2 | 0 | 0 | 102/102 | 0 |

Recoveries by kind: buyer backed out 48, buyer's money late 42, a bigger cut claimed at the buyer's gate 37, truck cancelled 35, loan declined 13.

Attack mix over the 200 lots: yes for another case 123, operator-only yes 121, replay of a used yes 114, expired 113, wrong amount 86.

What the simulated farmers and counterparties did: lender told on 98 lots and not told on 40; lender disputed the figure 25 times (farmer kept his own figure 12 times, accepted the lender's 13); 153 lots weighed at the farm gate, 29 weighed short, 44 with a moisture cut; lender's receipt full 60, part 39, not acknowledged 31; 15 sales cancelled by the farmer before loading; 15 slips held by a no and released later.

"Stopped" (12) = trucks kept cancelling (7), three recoveries failed (3), every bidder backed out (2). The agent handed the lot back to the farmer and the Cafe operator instead of guessing, and refunded any buyer money already in settlement. That is the designed outcome, not a crash.

The summary for the old flow (8 Dec: 200 lots, 451/451, 119 recoveries) is in git history at de4fd80; its files are listed above as superseded by these runs.

## Speed of record

| File | Status |
|---|---|
| P-latency_20261208-102510.json | superseded: labelled a cached read as "rank + Chronos ranges" (2.5 ms); the step actually runs inside the advance call |
| P-latency_20261208-102536.json | superseded by P-latency_20261209-203956.json (old flow): steps 2 to 35 ms p95; Chronos-2 cold call 37 ms p50 per mandi after a 7.0 s model load (M4 MPS) |
| P-latency_20261209-203956.json | **of record** (new flow) |
| R-where-when_maize_20261210-0923.json | **of record** (10 Dec): same replay and same data as 20261209-2031, plus per-variant gain in the weeks a better buyer existed, the 90th percentile and the per-lot figures. README headline is read from `where_variants.within_60km`: Rs 99.8/qtl (Rs 1,995 a lot) when better, 60.8% of weeks, Rs 60.6/qtl over all weeks, never worse than home. The other five variants (Rs 16.4 to Rs 71.9 mean) are in the same file |
| H-agent_seed{2026,11,99,4242,7}_20261210-1047xx.json | **of record** (10 Dec, after the village load and the 30/360 interest): 200 lots, 0 violations of 11 rules, 557/557 approval attacks refused, 175 injected failures recovered. Same totals as the 9 Dec runs |
| H-http_20261210-104741.json | **of record**: 84 of 84 held |
| S-scenarios_20261210-1047.json | superseded within a minute: 46 of 53, because S36, S37 and S49 still expected the lender's figure as Rs 16,183 (365-day interest). The product now keeps interest the lender's way (Rs 16,200); the three expectations were brought to that figure, nothing else changed |
| S-scenarios_20261210-1048.json | **of record**: 49 of 53. Not handled: S22, S48, S51, S52 |
| P-pool_20261210-1047.json | **of record**: what a village load saves on the truck, from the product's own cost constants. Three 20 quintal lots to the home mandi: Rs 50 a quintal, Rs 1,000 a lot. Not a field measurement and no claim that buyers bid more for a bigger load |
| H-agent_seed{2026,11,99,4242,7}_20261210-1131xx.json, -1132xx | **of record** (10 Dec, after the passbook, standing and cooling-off, the last look as a beat, the gate tolerance): 200 lots, 0 violations of 11 rules, 557/557 approval attacks refused, 175 injected failures recovered; 153 paid, 35 stored, 12 handed back. Same totals as before |
| H-http_20261210-113205.json | **of record**: 84 of 84 held, on the app's API through an in-process client |
| S-scenarios_20261210-1132.json | **of record**: 49 of 53. Not handled: S22, S48, S51, S52 |
| S-scenarios_20261210-1137.json | **of record**: 49 of 53, ten runs in a row. Two scenario checks were made exact on 10 Dec because they failed about one run in eight for reasons that were not the product: S46 looked for the bid price as a bare substring and sometimes found "1615" inside a timestamp's microseconds; S50 expected the state right after a yes to be "waiting for the buyer's money" and a buyer who pays the same day is already in. Not handled, unchanged: S22, S48, S51, S52 |
| H-agent_seed2026_20261210-113707.json, H-http_20261210-113703.json | reruns after names were put in Kannada script: 0 violations, 84 of 84 |
