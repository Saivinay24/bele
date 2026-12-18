# Bele buyer and transporter hunt

Local branch `hunt/codex`, 18 December 2026. The prototype seeded `hunt.sqlite3` but the sandbox denied the port 8302 bind. Curl to `http://localhost:8302/api/meta` failed with exit 7, operation not permitted on both loopback addresses. **No network or browser verification.** I ran the seeded FastAPI app in process with TestClient, the same base URL, demo and deal lock on, and restarted it after the Python edits. The server exited and both test clients closed.

## Findings

| # | Where | What the user saw | Root cause and fix | Verification |
|---|---|---|---|---|
| 1 | Retailer sign-up | Default maize enabled Verify but the request failed | Filtering happened only at submit. Show and validate only tomato, onion and potato | Empty crops 422, onion 200. Rendered both selection states in four languages |
| 2 | Both sign-ups | Fixing a rejected name gave an expired code | Verification consumed the code before profile validation. Validate the supplied profile first | Bad name 422 then same code 200 for both roles |
| 3 | Sign-up language | Duplicate name appeared in English, and changing language during sign-up could open the old language | Translate DUPLICATE_NAME and apply the selected language on success | Reproduced 409, traced success handler, checked four tables |
| 4 | Identity | English SMS, no way to request another code in the open form, editable phone after send | Reuse the localized code box and errors, lock the number and add a reset action | Linked identity 200, rendered code and change-number action in four languages |
| 5 | Numeric fields | Local digits failed on needs, legacy bids and proof fields. Negative or exponent input could silently become positive | Normalize script digits including bank, licence and slip numbers. Validate whole decimal strings in bids, needs, ceiling, rescan and vehicle forms. Check typed coordinate bounds | Node input matrix, four scripts, negative, letters, exponent, blank, overflow and decimals |
| 6 | Bid review | Blank days became zero, 99 passed review then failed, and days were absent from review | Require an explicit integer from 0 through 60 and show it in review | API 99 returned 422. Node boundary tests and rendered zero-day proposal |
| 7 | Buyer text needs | Negative and exponent quantities became 5, impossible quantities reached confirmation and a standalone price could become quantity | Fallback reader excludes prices, dates and malformed figures, checks 0 < quantity ≤ 10,000 before drafting | Parser tests, seeded malformed and 350-digit values now ask for quantity |
| 8 | Close need and confirm draft | HTTP 500 on huge IDs | Avoid passing integers outside SQLite row ID range to storage | Both 30-digit paths now 404, regression test |
| 9 | Quote and bid precision | Oversized quote without mandi used the smaller lot but a much larger deposit. Tiny bids could quote a zero-weight load, tiny ceilings saved as zero | Compute earnest on quoted weight, enforce load precision of 0.001 quintal and ceiling precision of one paise | 45 and 100000 requested on 45 both quoted 347625 paise. Subprecision inputs rejected |
| 10 | Agent | Place returned VISIT_FIRST, or marked the bid placed with a deposit outstanding | In deal mode use the visit, prefilled review and payment flow on the proposal. Keep direct placement on unlocked servers | Reproduced 409, rendered visit and prefill, submitted proposal and paid by simulated NEFT |
| 11 | Nearby and prices | A shrinking list hid the active filter. A late response could replace prices for a newer crop | Keep All accessible and ignore superseded price responses | Rendered one onion under a maize filter, inspected effect cleanup for reversed completion order |
| 12 | Payment, ledger and vehicle amounts | ₹3,476.25 appeared as ₹3,476 and ₹20.45/km as ₹20 | Preserve paise throughout role amounts and sum quote loads for the total | Checked actual 347625-paise methods/payment, Node rendering and rate assertions |
| 13 | Vehicle text | Negative capacity and exponent rate both became 5. Fractional minimum fare disappeared | Reject malformed numeric tokens, parse decimal fare and keep its fraction in read-back | Parser tests and four draft languages. Full draft read back 1,000.5 and stored 100050 paise |
| 14 | Vehicle confirmation | Partial draft hid recognized details and could leave an invalid date impossible to correct | Show all editable draft fields, submit the corrected vehicle, flag reversed dates, clear old drafts before retry | Rendered partial draft with reversed dates, confirmed a corrected draft 200 |
| 15 | Job acceptance | Accept could run before fleet lookup, and certain refusals showed nothing | Wait for a nonempty fleet. Display localized LOW_SCORE and NO_VEHICLE reasons and forward other unexpected errors | Rendered both refusal codes in four languages, escrow score tests, seeded accept and proof flow |

## Coverage and limits

- Read Login AccountSignIn, BuyerScreen, BuyerAgent, BuyerDeal, TransporterScreen, TransporterFleet, RoleBits and apiRoles against the four language paths and route contracts. Checked text, numeric, select, date, radio, file, location and seal inputs. No farmer or Cafe screen edits.
- Seeded reads covered meta, demo session, accounts/me, buyer me, supply, lots, nearby, needs, agent, won, deal/buyer, escrow/buyer, research prices, quality lot, transporter me, jobs, schedule, vehicles, ledger and return loads. Protected list reads rejected missing credentials. Prices used cached data.
- Exercised OTP and verification, identity, need post/delete, typed and audio drafts and confirmation, ceiling, agent place, visit and done, quote, bid, methods, pay, walk, buyer cancel and delivered, rescan, vehicle add/list and text/audio draft and confirm, accept, decline, cancel and pickup/drop proof. Used empty bodies, unknown IDs and selected malformed and boundary values. Simulated pickup and drop used synthetic PNG-header bytes. Ledger showed held deposit and hire release.
- Seeded walk, escrow cancel and delivered included refusal paths. Successful transitions are covered by the existing deal and escrow tests. The sampled quality lot had no record, and bad seals were refused. Harvest machines were off, so machine lookup and booking/cancel returned 404/405. No actual audio recognition, device camera, GPS, valid physical seal, concurrent phones, external payments, live market feed or native translation review. No exhaustive permutation of every field. Transport job routing, quality and harvest implementations are outside this split.
- The committed Python tests live in `src/bele/levels/buyers/test_role_inputs.py`. From web run `node src/BuyerRoles.test.mjs` for numeric and React server-render checks. Additional temporary renders injected state for retail selection, identity reset, job refusals, filtering and partial vehicle details. Timing-dependent behavior was reviewed in code only.

## Required checks

| Check | Exit |
|---|---:|
| pytest -q -p no:cacheprovider (799 passed, 8 skipped, Starlette dependency warning) | 0 |
| npx tsc -b --force | 0 |
| node scripts/check_i18n.mjs (486 general and 644 role keys) | 0 |
| npx vite build (large bundle warning) | 0 |

The extra Node role check exited 0. Node warned that localStorage was unavailable during server rendering.
