# Honest log

What failed, looked better than it was, or was corrected. Recorded the day it happened. Nothing outward may contradict this file.

## 2026-12-08

1. **Raw Chronos-2 ranges under-cover.** The model's own 80% band held only 76 to 80% of real prices on held-out years. We calibrate it (split conformal on 2012 to 2014, reported on 2015 to 2017). Both numbers are published side by side.
2. **The point forecast is not better than "same as last week" at short horizons.** MAPE 3.30% vs persistence 3.14% at 1 week. It only wins at 8 weeks (6.90% vs 7.38%). We claim calibrated ranges, not a better point forecast.
3. **A "split" policy (store part, sell part) was first added without validation.** On replay it made +₹4/qtl and lost money in 143 of 300 store calls. Removed: the policy is now chosen on the calibration years only, which picked no split. Superseded file kept: `R-where-when_maize_20261208-0950.json`.
4. **The "when" effect is small.** Bele said wait 6 times in 427 decisions. Overall it beats "always sell now" by only ₹0.7/qtl. Its value is refusing to store when storing loses (always storing for 8 weeks loses ₹18.1/qtl).
5. **Price data stops in June 2017** (public Agmarknet mirror). Fresh data needs a data.gov.in key that only a team member can register for. Maize only so far.
6. **The harness was not reproducible.** Case ids were random uuids and seed the simulated market per case, so "seed 2026" gave different runs. Found by chasing a flaky test (1 in ~30 runs). Fixed with seeded ids for tests and harness; seed 2026 now gives byte-identical files. Old harness files marked superseded.
7. **Sell-now reason was false in some cases.** It said waiting "does not beat today's best" when the middle of the range did beat it (the rule only waits if the low end beats it). The English reason and the Kannada message now say waiting might pay but could also lose.
8. **Phone showed gross sale amounts labelled "in hand".** A buyer offering more but netting less looked better. Now shows take-home totals.
9. **Loan payout button said "send ₹32,445 to my account"** when ₹13,065 of it goes to the trader first. Now shows both halves.
10. **Kannada settlement message leaked English** ("the warehouse lender") on the storage path. Fixed; a test now fails if English filler appears in any Kannada line.
11. **Voice eval run is partial.** 21 of 30 test notes errored: 20 were the Gemini text-to-speech daily quota while *making* the synthetic test audio, 1 was a 503 overload. The 9 that ran:
    - The scorer marked "Shivanna" wrong when the model wrote the same name in Kannada (ಶಿವಣ್ಣ). Scorer bug, fixed to accept either script.
    - "ನೂರು ಚೀಲ" (100 bags) was heard as "ಮೂರು ಚೀಲ" (3 bags) on 8 kHz audio. The grounding check passed it, because the wrong word *is* in the wrong transcript. We added a plausibility check (lot outside 2 to 500 quintal is asked back). This check was added **after** seeing this case, so the rescore that shows it flagged is not an independent test of the check.
    - "ಸೇಠ್" (seth) heard as "shed", no trader name extracted. Now flagged by the "dues with no name" check (same caveat).
    - Rescore: 7/9 lots fully right, 2/2 wrong fields flagged. The full 30 must be rerun before any voice number goes in the deck.
12. **First latency file mislabelled a cached read as Chronos inference** (2.5 ms). The ranking step actually runs inside the demo "advance" call, and ranges are cached per mandi. Re-measured with honest labels and a separate cold Chronos timing (37 ms per mandi, 7 s model load).
13. **Unknown case id crashed the API (500)** and two routes returned different error shapes. Found by the new API tests. Fixed.
14. **First fresh-clone setup failed at the test step; cause not identified.** A second fresh clone ran end to end (exit 0) and 15 repeated test runs in the first clone all passed. Not explained, so not claimed as fixed: re-check on a Windows machine before submission.
