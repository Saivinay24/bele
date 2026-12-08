# Claims ledger

Every claim the deck, video, form or README makes, what it rests on, and its status. A claim without a PASS row here does not go outward.

Status: **PASS** = automated test or eval on the real target + saved evidence. **PARTIAL** = some of it proven, the rest stated as not done. **TODO** = not built.

| # | Claim | Rests on | Status |
|---|---|---|---|
| L1 | Pursues the goal over many steps and plans | `eval/agent_harness.py`, 200 seeded lots driven from listing to paid / stored / handed back, every step in the case log. Starts from a typed listing, not audio | PASS |
| L2 | Acts in external systems, simulated and disclosed | `tests/test_adapters.py`: every adapter response carries `simulated: true`, also with every failure forced; UI badge and "simulated" tag on each event | PASS |
| L3 | Keeps memory of the case | `test_restart_resumes_same_case`: new process, same db, same step, same bids, dues and approvals | PASS |
| L4 | Recovers when something fails | Harness: 94 injected failures (buyer backs out, truck cancels, loan declined, payment late) recovered or handed back; control run with no failures has 0 recovery steps | PASS |
| L5 | Asks before money, legal commitment or personal data | Harness invariants I1 to I7 over 200 lots: 0 violations; 445/445 approval attacks refused (replayed, other lot, expired, wrong amount, operator-only for the farmer). Unit tests per gate | PASS |
| L6 | Finds better nearby prices (where) | Replay on real Agmarknet maize 2015 to 2017: +₹71.9/qtl mean, +₹24 median vs home mandi, net of transport | PASS |
| L7 | Breaks the debt tie without cheating the trader | Hypothesis property test, 400 random cases: money conserved to the paisa, trader paid first, farmer ≥ 0 or the agent stops; match path and release path | PASS |
| L8 | Timing (when) | Replay: 6 waits in 427 decisions, 5 paid, +₹49.4/qtl when it waited. Overall gain vs always selling now is only +₹0.7/qtl: the value is in not storing when it would lose (always storing loses ₹18.1/qtl) | PASS (small effect, stated as such) |
| L9 | Every forecast states its uncertainty | Held-out coverage 81 to 85% for an 80% range; raw model 76 to 80% shown next to it | PASS |
| L10 | Perishability | `test_tomato_spoils_on_the_road_far_more_than_onion`, `test_perishable_never_told_to_store` | PASS |
| L11 | Coordinates many parties (shared trucks) | Pooling tests: cost split by weight, capacity respected, destinations never mixed | PASS |
| L12 | Voice-first, Kannada and mixed speech | Pipeline works live in the UI. Eval is partial: 7/9 synthetic notes fully right, 2/2 wrong fields flagged; 21/30 notes not generated (quota). No human recordings yet | PARTIAL |
| L13 | Entry-level Android, poor connectivity | JS 81 KB + CSS 4 KB gzip, no horizontal scroll at 375 px. Not done: 3G throttle test, offline voice-note queue, self-hosted font | PARTIAL |
| L14 | Assisted path through a JanAI Cafe | Operator co-sign required for any loan (unit + API test), operator re-lists stored crop. Not done: operator creating a listing for a walk-in farmer | PARTIAL |
| L15 | Explicit consent, minimal data | `test_buyers_and_logs_never_see_identity_or_debt`: canary name, phone, dues and village absent from buyer lots, bid responses and server logs | PASS |
| L16 | Price range plus warehouse loan; first loan payout clears the trader | `test_store_path_clears_trader_from_first_loan_payout` + API test + walked in the UI: receipt, co-signed loan, trader cleared first, later sale repays the bank first | PASS |
| L17 | Business model | `docs/BUSINESS.md`; sourced inputs marked, assumptions marked | PARTIAL (fees are assumptions) |
| L18 | Submission package | README one command verified on 2 fresh clones; film, deck, form pending | PARTIAL |

## Words we do not use

- "field-tested", "farmers saved ₹X": no farmer has used it.
- "accurate forecast": the point forecast only ties persistence at short horizons; what we claim is calibrated ranges.
- "real buyers / real loans": all simulated.
- Any voice accuracy % until the full 30-note run completes.
