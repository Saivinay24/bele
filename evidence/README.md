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
| **Runs of 16 Dec 2026, after the finale additions (language tables, call channel, demand view, retailer kind)** | |
| H-agent_seed{2026 (010249),11,99,4242,7 (010304)}_20261216-0102xx/0103xx.json | **of record** (16 Dec): 200 lots, 0 violations of 11 rules, 557/557 approval attacks refused, 175 recoveries. Outcomes, recoveries and attacks equal the 10 Dec runs in every total (153 paid, 35 stored, 12 stopped); each case file has two more events (the demand count and its line) |
| H-agent_seed7_20261216-010308.json | **of record (control)**: --fail-p 0, zero recoveries, 102/102 refused |
| H-http_20261216-005240.json | superseded: run on the call branch before it was merged with the demand view. 84 of 84, call 49 of 49 |
| H-http_20261216-010309.json | superseded within minutes: merged build, before the Cafe's list and view were given the lot's language. 84 of 84, call 49 of 49 |
| H-http_20261216-011207.json | **of record**: 84 of 84 held on the app's API; the call channel is counted on its own under `call`: 49 of 49 held |
| S-scenarios_20261216-0112.json | **of record**: 49 of 53. Not handled: S22, S48, S51, S52 (unchanged) |
| C-call_20261216-005341.json | superseded: call branch, no speech service set, so no audio time (recorded as null with the reason) |
| C-call_20261216-010549.json | **of record** (Kannada): the sample lot by call, three calls to paid, every yes with channel call. 321.2 s of prompt audio (128.4, 135.4, 57.4), Gemini voice; hearing one synthetic phone-quality clip took 18.6 s. Not in it: his own speaking time, a real line, the Azure voice |
| C-call_20261216-010813.json | **partial** (Telugu): to paid; audio 105.8 s and 42.7 s for calls 1 and 3, call 2 not made (speech service refused), so no total |
| C-call_20261216-011209.json | **partial, not a result** (Hindi): to paid; no prompt audio was made (speech service refused) |
| **Runs of 16 Dec 2026 (11:16), after the transporter role and the buyer's won lots (branch roles-api)** | |
| H-agent_seed{2026 (111605),11 (111608),99 (111612),4242 (111616),7 (111620)}_20261216-1116xx.json | **of record**: 200 lots, 0 violations of 11 rules, 557/557 approval attacks refused, 175 recoveries; 153 paid, 35 stored, 12 stopped. No transporter is registered in the harness: every seed's `cases_detail`, attack log totals, recoveries and outcomes are equal to the 010249 to 010304 runs above. Supersedes them |
| H-agent_seed7_20261216-111626.json | **of record (control)**: --fail-p 0, zero recoveries, 102/102 refused. Supersedes H-agent_seed7_20261216-010308.json |
| H-http_20261216-112634.json | **of record**: run on the merged build with the web app built. 84 of 84, call 49 of 49, transporter 97 of 97. Supersedes the two files below |
| H-http_20261216-112604.json | superseded the same day; kept because it found a fault: transporter 96 of 97. With the web app built, the page fallback answered an unknown GET under /api with the page and 200, so the probe 'a single job by id' read as not refused (no data was returned). Fixed: unknown /api paths are a JSON 404 |
| H-http_20261216-111601.json | superseded by 112634 (run in a checkout without the built web app, where the fault above could not show): 84 of 84 held on the app's API (unchanged), call 49 of 49 under `call` (unchanged), and a third list under `transporter`: 97 of 97 held (the transporter's screen and the buyer's won lots). Supersedes H-http_20261216-011207.json |
| S-scenarios_20261216-1116.json | **of record**: 49 of 53. Not handled: S22, S48, S51, S52 (unchanged). Supersedes S-scenarios_20261216-0112.json |

| **Runs of 16 Dec 2026 (13:36 to 14:01), the six final spec levels and their merge** | |
| R-research-cost_20261216-133658.json | **of record**: one daily research run, 22 Jun 2017, maize, 18 yards, median 0.0198 s, 0 http calls, 0 model tokens; Rs 0.000023 a crop a day at an Azure B2s hour |
| H-research_20261216-133758.json | superseded, **failed run kept on purpose**: 114 of 115, the probe for "no price in status" matched the word modal in a description; the probe was rewritten |
| H-research_20261216-133810.json | superseded by the merge run: 115 of 115 on the level branch |
| H-seller_20261216-134453.json, -134515.json | superseded: 41 of 41, then 41 of 42 (the probe shared a database file between two agents; the script was fixed, not the product) |
| H-seller_20261216-134531.json | superseded by the merge run: 42 of 42 on the level branch |
| H-quality_20261216-134028.json | superseded by the merge run (level branch) |
| H-buyers_20261216-1344.json | superseded: 81 probes, before the canary was re-read after the round closed |
| H-buyers_20261216-1345.json | superseded by the merge run: 82 of 82 on the level branch |
| R-buyers_20261216-1343.json | **of record**: scenario S51, a four-buyer ring raised one `tight_band_under_research` flag; 100 ordinary lots raised none |
| H-escrow_20261216-135040.json, -135341.json | superseded by the merge run (level branch) |
| H-retention_20261216-135137.json, -135212.json | superseded by the merge run (level branch) |
| H-http_20261216-1309xx to -135504.json, H-agent_seed*_20261216-1322xx to -1354xx.json, S-scenarios_20261216-1340/1347/1350.json | superseded: runs on the level branches before the merge |
| H-http_20261216-140103.json | **of record** (merge, c1f07f8): app 84/84, call 49/49, transporter 97/97, market 64/64, machine 177/177, privacy matrix 240/240 |
| H-research_20261216-140128.json, H-seller_20261216-140131.json, H-quality_20261216-140133.json, H-buyers_20261216-1401.json, H-escrow_20261216-140135.json, H-retention_20261216-140138.json | **of record** (merge): 115/115, 42/42, 57/57, 82/82, 26/26, 122/122 |
| H-agent_seed{2026 (140107),11 (140110),4242 (140114),7 (140118),99 (140122)}_20261216-1401xx.json | **of record** (merge): five seeds, 0 violations |
| S-scenarios_20261216-1401.json | **of record** (merge): 49 of 53 |
| **Runs of 16 Dec 2026 (16:52 to 17:02), L6 business model (branch l6-business)** | |
| C-cost_20261216-165247.json | **of record**: one full sale through every level by `eval/cost_per_sale.py`, 21 HTTP steps all 200, to paid (32,200 = 16,200 + 1,500 + 14,500, best offer 1,610 on this clock). `ai_usage`: 4 calls, all fallback, 0 tokens, so **live token cost not measured (no key)**. Outreach 6 messages, 0 calls. Prompt capture: 6 calls the code would send live, 3,451 prompt characters, 1,743 schema characters, 3 images of 1024 x 768. The SMS-to-farmer counter was added after this run and has not run |
| P-load-partial_20261216-1702.json | **partial, not a result**: `eval/load_bid_round.py --lots 200` stopped by hand when free disk fell to 4.2 GB (the run's folder was 3.3 MB). Log counts only: 201 lots, 3,001 requests all 200, 1,628 of about 4,800 bids. No latency percentiles, no C1 to C4 checks |
| not run (disk stop) | `eval/restart_resume.py`, `eval/latency.py`, `eval/guarantee_history.py` (written, would write R-guarantee_*), `eval/unit_economics.py` (written, would write B-unit-economics_*; its arithmetic is done by hand in the project's docs/BUSINESS_MODEL.md) |


Not run on 16 Dec: the forecast backtest and the where/when replay (nothing they read changed), and the voice evaluation (its spoken set is Kannada only; no Telugu or Hindi set exists yet).
