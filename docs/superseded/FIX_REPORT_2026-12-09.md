# Fix report, 9 Dec 2026

Answer to `../../docs/JURY_REVIEW_FABLE.md` (45.5 / 70). Plan: `FIX_PLAN_2026-12-09.md`. This is a self-assessment by the builder, not a score.

## Questions only Vinay can decide (read these first)

1. **The films are rebuilt but NOT rendered.** The disk ran out (under 1 GB free, then zero) and HyperFrames refuses to render. `video/Bele_demo.mp4` and `video/Bele_intro.mp4` are still the OLD films with withdrawn claims (+Rs 72 as a headline, "6 of 8", ಬೆಳೆ, crop leaving before payment). Free about 3 GB, run `bash video/render_after_review.sh`, watch both with sound. Do not upload the old files.
2. **Should Bele compute a lender's interest at all?** Today it computes simple interest from the farmer's own statement (amount, rate, months), reads the total back, and pays only what the farmer confirmed. A stricter option is to pay only a total that both the farmer and the lender state, and compute nothing. I kept the first, because the second fails whenever the farmer says no to telling the lender. This is the legal exposure the reviewer raised (L16) and it needs a lawyer, not code.
3. **The demo capture shows the lender matching** (he had quoted Rs 1,480 and matched at Rs 1,665). It is the simulated lender and the film says "simulated" on that fact, but a juror may still read it as a claim. If you would rather show the release path (another buyer wins), recapture until the simulated lender declines, or say no at the lender question (`node cap3.mjs <url> <out> sell no`).
4. **The deck was edited and saved in Canva** (design DAHdJs1EOoQ, text only, 11 slides) and re-exported. Canva keeps the version history. Look at every slide once.
5. **The public repo is behind.** Nothing was pushed. The README the jury opens must be the reviewed one.

## What changed, in one paragraph

The order of a sale is now: read the lot and the whole debt back, ask separately before telling the lender, sealed bids, every offer stated as what reaches the farmer's hand after the lender and the truck, name an offer then confirm it, buyer's money in before any truck, weight and moisture read at the farm gate, slip, the farmer's yes, lender's receipt. A one-time code ties the key to his number. The Cafe operator sees no debts and no bids and is a witness on loans. The headline gain is restated from our own rerun: Rs 16.4 to Rs 36.8 a quintal on realistic assumptions, median zero, with Rs 71.9 only as the hindsight bound.

## Results of record (all in `evidence/`, indexed in `evidence/README.md`)

| Check | Result | File |
|---|---|---|
| Tests | 111 passed | `uv run --extra forecast pytest -q` |
| Agent harness, 5 seeds x 40 lots | 0 violations of 11 rules; 557/557 bad approvals refused; 175 failures recovered; control 0 recoveries | `H-agent_seed*_20261209-2039*.json` |
| HTTP attacks | 84/84 held | `H-http_20261209-203936.json` |
| Scenarios | 49 of 53; S22, S48, S51, S52 recorded as not handled | `S-scenarios_20261209-2039.json` |
| Where replay with variants | 71.9 bound; 36.8 (60 km, tractor home); 16.4 (plus week-old prices, worse than home 10.9% of weeks); median 0 | `R-where-when_maize_20261209-2031.json` |
| Latency | API steps p95 up to 26.4 ms | `P-latency_20261209-203956.json` |
| Voice eval rerun | started 9 Dec, hit the speech quota again, stopped when the disk filled. No new result. The 8 Dec partial run stays of record | `E-voice_20261208-2016.json` |

## Every finding

Status: **Fixed** = changed in code with a test or probe. **Stated** = cannot be fixed by code; written down with what the team does. **Open** = not done.

### The idea

| ID | Finding | What was done | Evidence | Status |
|---|---|---|---|---|
| F1 | Commission agent and buyer merged | The two roles are told apart in SOLUTION_EXPLAINED section 2, JURY_QA, deck slide 4; the simulated party is a "lender" everywhere | docs, `adapters/simulated.py` | Fixed in text; which is commoner near Davangere needs people |
| F2 | ReMS missing | Added to research (addendum in `02_existing_systems.md`), BUSINESS, JURY_QA, deck slides 2 and 8, form field 6 | grep "ReMS" | Fixed |
| F3 | 2.2% used as proof of the debt | Inference withdrawn in BUSINESS, deck slide 2, film (world beat replaced) | BUSINESS "How big" | Fixed |
| F4 | Tied-sale discount unmeasured | Constant retagged "assumed, simulation only". The farmer is asked his lender's quote; each lot logs it beside the best take-home | `test_the_lenders_quote_is_logged_beside_the_best_bid` | Instrument built; the number itself is Open (HUMAN_TODO H11) |
| Alt A | Refinance as plan B | The farmer can decline the lender question; the store path clears the lender with no consent from him; said in BUSINESS, deck slides 4 and 10, form | S36 | Fixed as far as a simulated loan goes |
| Alt B | Pool first | Not built. In GAPS "Small lots" | | Stated |
| Alt C | Slip audit | Lender-quote field only | | Stated; HUMAN_TODO H11 |
| 1.3 | Lender: next-season credit | GAPS first row, deck closing slide, form field 6, mentor question 2 | | Stated, not solved |
| 1.3 | Lender never confirms or discharges | He confirms or disputes the figure; only the farmer decides on a dispute; receipt in full, in part, or the bank reference | `test_lender_disputes_...`, `test_lender_gives_a_receipt_...`, S37, S38 | Fixed (simulated lender) |
| 1.3 | Buyers will not bid firm unseen | Moisture on the listing, fixed terms shown before bidding, last look disclosed to bidders | `test_buyers_are_told_the_rules_before_they_bid` | Partly; real buyers untested (H4) |
| 1.3 | Farmer drops his debt | "No dues" needs a second tap and is read back aloud; a lender's claim lodged at the Cafe is put to the farmer | S47; S48 recorded as a failure | Partly; S48 stays not handled |
| 1.3 | Cafe operator | Need-to-know view, sealed bids, witness after the farmer's yes | S46, 8 probes | Fixed |

### Voice and consent

| ID | Finding | What was done | Evidence | Status |
|---|---|---|---|---|
| 2.1 | Replies are text with a small icon | Replies play by themselves; a labelled replay button | `web/src/Phone.tsx` | Fixed |
| 2.1 | English form and labels | Kannada first; English gloss only on the stage demo | captures in `video/bele-demo/assets/screens/` | Fixed; a native reader has not checked the Kannada (H6) |
| 2.1 | Debt not read back; 90 days assumed | Amount, rate per hundred per month, months, total today; months never assumed; an assumed rate is said aloud | `test_consent_reads_the_whole_debt_back` | Fixed |
| 2.1 | In-hand ignored dues | Every offer ends on in-hand after lender and truck; harness rule I8 | `test_options_say_what_reaches_his_hand_after_the_lender`, S49 | Fixed |
| 2.1 | A voice choice executes at once | Name, then confirm a read-back | `test_choosing_is_two_steps_...`, S50 | Fixed |
| 2.1 | Key is a device | One-time code to list; farmer id from the key; payee name on the slip; Cafe-listed lots flagged | S45, 10 probes | Fixed with simulated SMS. Still a phone, not a voice |
| 2.2 | Twelve numbers in one turn | Best offer in full, others one line each | `messages.options` | Fixed |
| 2.3 | Lender told without consent | Own gate, own question; no is valid | rule I9, S36 | Fixed |
| 2.3 | Coercion, no undo | Cancel until loading; a no at the slip holds the money | S43, S44; S52 recorded as a failure | Partly |
| 2.3 | Noise; synthetic audio | Nothing code can do | | Open (H12) |
| 2.3 | Number words, bag weight | 1 to 99, halves, hundreds; bags with no weight asked back; rate and missed-debt checks | `tests/test_voice_checks.py` | Fixed; a native reader should check the list |
| 2.3 | Cash same day | Pay day on every offer | | Stated |
| 2.3 | Service down; audio to Google | Falls back to buttons with a Kannada notice; notice before recording | `Phone.tsx` | Fixed as far as a prototype can |
| 2.3 | `widened()` line; ಬೆಲೆ and ಬೆಳೆ | Line fixed; ಬೆಲೆ everywhere, film end card included | `messages.py`, `gen.py` | Fixed |
| 2.4 | Phone-call channel | Not built | GAPS | Stated |
| 2.4 | Written slip | A written copy of each commitment (SMS simulated) | `test_every_commitment_gets_a_written_copy` | Fixed, simulated |

### Loopholes

| ID | What was done | Evidence | Status |
|---|---|---|---|
| L1, L2 | Buyer's money in settlement before any truck; reminders, then his bid is dropped | rule I10, `test_no_truck_before_the_buyers_money_is_in`, S16, S42 | Fixed (settlement simulated). Same-day cash: Stated |
| L3 | Farm-gate weight and moisture, table shown before bidding, gate claim not applied, not loaded if far off | rule I11, S39 to S41 | Fixed in logic; the table is an assumption (H4) |
| L4 | Consent gate, bidders told, can be switched off, flaw stated | S36, JURY_QA | Partly: no data on bid shading |
| L5 | Lender is a party | S37, S38 | Fixed (simulated) |
| L6 | A no at the slip holds the money; never auto-released; refunded if the case stops before loading | S43 | Fixed |
| L7 | Operator view redacted; bids sealed for everyone | S46 | Fixed |
| L8 | Witness, after the farmer's yes | `test_cafe_operator_witnesses_only_after_the_farmers_own_yes` | Fixed |
| L9 | Collusion | S51 recorded as a failure; a floor from his own trader's quote | S51 | Stated |
| L10 | Farmer's gaming | Claim route; weighed quantity settles overstatement | S47, S40 | Partly |
| L11 | Warehouse loan on 20 quintal | BUSINESS, GAPS | Stated |
| L12, L13 | Consent wording; privacy from operator, Google, lender | above | Fixed |
| L14 to L17 | Law and licences | BUSINESS "Law and licences", form field 6 | Stated; needs counsel (H13) |

### Evidence and claims

| Finding | What was done | Status |
|---|---|---|
| +Rs 72 is a hindsight bound | Variants computed by our own script; restated in README, CLAIMS, UI panel, deck slide 3, film row 4, form, BUSINESS, JURY_QA | Fixed |
| "0 dues written off in 400 tests" | Removed from deck and film | Fixed |
| "6 of 8" | Removed as a headline from deck and film | Fixed |
| "every number is read back" | Made true in code | Fixed |
| "invited to bid like every other buyer" | Reworded on slide 4 | Fixed |
| Film silent, sample click | Bele's own Kannada read-back is in row 1; the chip says the sample is typed; no farmer's voice exists | Built, not rendered (question 1) |
| Field 7 | Rewritten to be exactly true; mentor sentence removed; brackets kept | Fixed; H1 |
| Stale file reference; onion example; Lyzr and Sarvam | Fixed in BUSINESS, deck slide 3, form field 5 | Fixed |

## Deck changes (Canva DAHdJs1EOoQ, text only)

Slide 2: debt paragraph and ReMS. 3: maize example, new flow, "Rs 16 to 37", 557, 84 / 84. 4: lender as a party, "0 of 200", "Not yet" measured. 5: "timing shows no gain yet". 6: voice and consent lines, "No % yet", 91 KB. 7: 175, 11 rules, 49 of 53. 8: parties as the code treats them (footer edit failed on a typo and was left as it was: "Sources: e-NAM FY25, RBI"). 9: architecture steps. 10: assumptions said. 11: "What we have not solved yet" and next steps. Old PDF and PPTX are in `../../docs/superseded/`.

## Not done, and why

- **Film render** (disk full). Script ready: `video/render_after_review.sh`.
- **Last commit.** If `git status` in `bele-app` shows changes, the disk filled before the final commit: commit them.
- **PROGRESS.md at the event root** not updated (disk).
- **Numbers sweep file** (`docs/NUMBERS_SWEEP.md`, hack-submit step 2) not written. The numbers were swept by hand across README, CLAIMS, JURY_QA, SOLUTION_EXPLAINED, BUSINESS, deck, film CLAIMS and the form; SCENARIOS.md is generated from the evidence file.
- **Fresh-clone test** not rerun after the changes.
- **Four demo servers** were started during the work; three were stopped. One on port 8011 (started with nohup) may still be running: `lsof -ti tcp:8011` and stop it.

## Honest view of where this now stands

Fixed by code: the consent, money-order, privacy and honesty findings. Not fixable by code, and the reviewer's main point: nobody has used or been asked about Bele. The rows that turn on that (problem understanding, feasibility, impact) move only as far as naming the gaps moves them. `HUMAN_TODO.md` H1 to H5 are worth more than anything else left before 15 Dec.
