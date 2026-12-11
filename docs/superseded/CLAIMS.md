# Claims ledger

Every claim the deck, video, form or README makes, what it rests on, and its status. A claim without a PASS row here does not go outward. Rewritten 9 Dec 2026 after the jury review; evidence files are the ones marked "of record" in `evidence/README.md`.

Status: **PASS** = automated test or eval on the real target + saved evidence. **PARTIAL** = some of it proven, the rest stated as not done. **NOT SHOWN** = we have no evidence and say so.

| # | Claim | Rests on | Status |
|---|---|---|---|
| L1 | Pursues the goal over many steps and plans | `eval/agent_harness.py`, 200 seeded lots driven from listing to paid / stored / handed back, every step in the case log. Starts from a typed listing, not audio | PASS |
| L2 | Acts in external systems, simulated and disclosed | `tests/test_adapters.py`: every adapter response carries `simulated: true`; UI badge and a "simulated" tag on each event | PASS |
| L3 | Keeps memory of the case | `test_restart_resumes_same_case`; scenarios S28, S28b, S29 | PASS |
| L4 | Recovers when something fails | Harness: 175 injected failures recovered or handed back (buyer backs out 48, buyer's money late 42, cut claimed at the buyer's gate 37, truck cancels 35, loan declined 13); control with no failures has 0 recovery steps | PASS (simulated counterparties) |
| L5 | Asks before money, legal commitment or personal data | Six gates (share lot, record dues, tell the lender, accept sale, store and pledge, release payout). Harness invariants I1 to I11 over 200 lots: 0 violations; 557/557 approval attacks refused. Live HTTP API: 84/84 attacks held | PASS |
| L5a | The lender is told only on the farmer's own yes | Invariant I9; `test_nobody_contacts_the_lender_before_the_farmer_says_so`; scenario S36; 6 HTTP probes | PASS |
| L5b | The farmer hears the debt in full and the in-hand figure before he commits | `test_consent_reads_the_whole_debt_back`, `test_options_say_what_reaches_his_hand_after_the_lender`, `test_choosing_is_two_steps_...`; S49, S50; invariant I8 (told in hand = paid, less only the weighed shortfall and the published moisture cut) | PASS |
| L6 | Finds better nearby prices (where) | Replay on real Agmarknet maize 2015 to 2017, 910 farmer-weeks: Rs 16.4 to Rs 36.8 a quintal on realistic assumptions, median 0, worse than home in 10.9% of weeks on week-old prices; Rs 71.9 only as a hindsight upper bound. Mandi prices stand in for bids. This measures choosing a mandi, not Bele's auction and not the debt | PASS as stated, with its limits |
| L7 | Settles the debt inside the sale | The arithmetic: Hypothesis property test, 400 random cases, money conserved, lender first. The lender as a party: he confirms or disputes the figure, only the farmer decides on a dispute, he gives a receipt (`test_lender_disputes_...`, `test_lender_gives_a_receipt_...`, S37, S38). Whether a real lender accepts this is **not shown** | PARTIAL (lender simulated; no lender has been asked) |
| L7a | The size of the tied-sale gap | Nothing. `TIED_SALE_DISCOUNT` is a simulation placeholder. The instrument exists (`quote_gap_logged`), with no real lots | NOT SHOWN |
| L8 | Timing (when) | 0 waits in 427 held-out decisions, so no gain over selling now; always storing 8 weeks loses Rs 18.1/qtl. The timing half of PS 6.1 shows no positive result on this data | PARTIAL (no positive timing gain shown) |
| L9 | Every forecast states its uncertainty | Held-out coverage 81 to 85% for an 80% range; raw model 76 to 80% shown next to it | PASS |
| L10 | Perishability | `test_tomato_spoils_on_the_road_far_more_than_onion`, `test_perishable_never_told_to_store`; the wait for a slow payer's money is priced as spoilage on the farm | PASS |
| L11 | Coordinates many parties (shared trucks) | Pooling tests: cost split by weight, capacity respected, destinations never mixed; S32 | PASS |
| L12 | Voice in Kannada and mixed speech | Listening pipeline works live; replies are spoken by themselves; number words 1 to 99 grounded; bags without a weight, a rate that does not match the words and a debt left out are asked back (unit tests). Eval is on synthetic speech only, same vendor speaking and listening. No human recordings. No accuracy figure is claimed | PARTIAL |
| L13 | Entry-level Android, poor connectivity | JS 87 KB + CSS 4 KB gzip. Not done: 3G throttle test, offline voice-note queue, self-hosted font, a phone-call channel for farmers without a smartphone | PARTIAL |
| L14 | Assisted path through a JanAI Cafe | A lot listed on the Cafe's device is flagged; every yes still needs the key issued to the farmer's verified number; the operator witnesses a loan only after the farmer's yes and sees no debts or bids (`test_a_lot_listed_on_the_cafes_device_...`, S46) | PASS (SMS simulated) |
| L15 | Explicit consent, minimal data | Canary test: name, phone, dues, village absent from buyer responses, server logs and the Cafe operator's view; bids sealed for everyone during the round; a notice before the first recording says the voice note goes to Google's speech service | PASS |
| L16 | Price range plus warehouse loan; first loan payout clears the lender | `test_store_path_clears_trader_from_first_loan_payout` + API test. Whether a lender books a loan on 20 quintal is **not shown** | PARTIAL |
| L17 | Business model | `docs/BUSINESS.md`; fees are assumptions; law, licences and who holds the money are open | PARTIAL |
| L18 | Money before the truck | Invariant I10; `test_no_truck_before_the_buyers_money_is_in`; S16, S42; 3 HTTP probes | PASS (settlement simulated) |
| L19 | Only the right person can act | One-time code to list (farmer id from the key, never the body), signed lot keys, operator allow-list, onboarded buyers; `tests/test_api.py`, 84 HTTP probes. The key is bound to a phone number, not to a voice | PASS (SMS simulated) |
| L20 | Quality and weight are settled at the farm gate | `test_short_weight_and_wet_crop_...`, `test_a_bigger_cut_claimed_at_the_buyers_gate_is_not_applied`, `test_a_reading_outside_what_was_sold_...`; invariant I11; S39 to S41. The moisture table is an assumption; a real buyer has not agreed to it | PARTIAL |
| L21 | Behaves sensibly in real-life situations | 53 scenarios: 49 pass. Not handled: S22, S48, S51, S52 | PARTIAL |

## Words we do not use

- "field-tested", "farmers saved Rs X", "traders agreed", "buyers are interested": nobody outside the team has used it or been asked.
- "+Rs 72 a quintal" without "upper bound" and the realistic figure beside it.
- "accurate forecast": the point forecast only ties persistence at short horizons.
- "real buyers / real loans / escrow": all simulated.
- Any voice accuracy percentage.
- "the trader is invited to bid like every other buyer": he is not in the bid round; he gets one last look, and only if the farmer allows it.
