# L4b: transport inside the sale, with held payments

Package `src/bele/levels/escrow/`. Tests `tests/test_escrow.py`. Attack list `eval/attacks_escrow.py`. Sentences
`src/bele/lang/more/escrow.py` (machine drafted in Kannada, Telugu and Hindi, native check pending).

## What it does

Every lot sold on Bele already books a truck once the buyer's money is in settlement. This level adds what happens to
the money around that truck. It does not change the sale.

1. **Vehicles.** A transporter the Cafe registered lists his vehicles: type, capacity, base mandi, rate per km,
   minimum fare, free from, free to. By the form, or by voice: he speaks or types a sentence, Bele makes a draft, reads
   it back in his language, and saves it only when he confirms. A transporter with no listed vehicle works exactly as
   before.
2. **Booking in advance, no double booking.** He accepts a job ahead of its loading slot. The existing overlap check
   (`domain/schedule.py`, one 4 hour block per job) still decides double booking. With vehicles listed, a job is shown
   to him only if one vehicle fits: capacity, free dates on the pickup day, base within 60 km of the pickup, and his
   posted rate at or below the job's hire.
3. **The rate (decision F6).** The hire is always the figure the job states (Bele's truck cost model). His accept is
   the agreement. His posted rate only filters which jobs he sees. The truck line the farmer heard before his yes never
   moves because of anything in this level.
4. **The ledger (decision F5).** A double-entry ledger in paise, beside the settlement slip. At booking the freight is
   carved out of the buyer's pay-in into a freight hold, so every job shows `money_secured` and the amount from that
   moment. When a transporter with a listed vehicle accepts, his commitment deposit is held from his deposit wallet
   (simulated). `settle()` is not edited and no slip figure changes.
5. **Proof.** At pickup: a photo with location (within 40 km of the lot's mandi), the server's time stamp, the
   weighbridge slip number, and the sample seal if one is given. At drop: a photo with location (within 40 km of the
   destination mandi) and the buyer's confirm. For a deposit job the lot does not load until pickup proof is in.
6. **Release on delivery.** For a deposit job the hire and the deposit are released only when the drop photo and the
   buyer's confirm are both in. For the standby simulated truck (and a registered transporter with no listed vehicle)
   delivery is simulated and the hire is released when the slip is drawn.
7. **No-show.** No pickup proof by the loading slot plus 60 minutes (or the demo control): the deposit is forfeited,
   half to the farmer and half to the buyer, split by load on a shared truck; his reliability score drops by 25; the
   lot goes through the existing `_cancel_booking` and `_rebook` path to the standby truck; the farmer is told in his
   language what the deposit pays him. A cancel by him within 2 hours of the slot is treated the same way. An earlier
   cancel returns his deposit and costs 5 points.
8. **The buyer's late cancellation.** A buyer who paid in can cancel before loading. If a registered transporter had
   accepted the truck, the transporter keeps 25% of the freight hold and the buyer is refunded his pay-in less that
   charge. With only the standby truck, the charge is zero. The farmer hears it and gets his remaining offers through
   the ordinary buyer recovery.
9. **Return loads.** After he posts drop proof, a plain list of paid jobs, not yet loaded, that start within 60 km of
   that mandi later. No route, no optimiser, no saving figure.

## AI versus rules

| Part | Who decides | Notes |
|---|---|---|
| A vehicle sentence to a draft | AI (Gemini through `ctx.ai.ask_json`), fallback: a rule parser for typed text | Every figure the model returns is kept only if it is in his words (digits, in any of the three scripts' digits). Audio with no key: he is asked to type it |
| The read-back and the confirm | Rules | Nothing is saved before he confirms |
| Which jobs he sees | Rules | Capacity, dates, base, rate at or below the stated hire |
| Hire | Rules | The job's figure from Bele's truck model, never his rate |
| Deposit, forfeit, cancellation charge, score | Rules | `params.py`, every value marked assumed |
| Hold and release | Rules | Pure function of the case files and this level's records |
| Proof checks | Rules | Size, count, image type, location radius, time window |

The model never sees a price, a hold or a release, and nothing it returns moves money.

## The ledger

Accounts: `buyer:<id>`, `settlement:<case>`, `freight_hold:<booking>:<case>:<n>`, `slip:<case>`, `standby`,
`transporter:<id>`, `wallet:<id>` (simulated), `deposit_hold:<booking>`, `farmer:<case>`.

Each entry moves a positive whole number of paise from one account to another, so each entry balances and the
balances always sum to zero. Checked by `ledger.check` and tests (including a Hypothesis property test of 300 drawn
lot stories): no hold below zero; each hold released exactly once, in full; nothing released that was not held; the
buyer's settlement account closes at zero on every finished lot. The database adds a second guard: table
`escrow_releases` keeps one release per hold, so a second, different release is refused (counted, never written), and
a CHECK refuses an entry of zero paise. Entries carry deterministic ids, so a resync or a restart never posts twice.

## Endpoints

| Method, path | Who | Never returns |
|---|---|---|
| POST `/api/transporter/vehicles` | registered transporter | |
| GET `/api/transporter/vehicles` | registered transporter (his own) | other transporters' vehicles |
| POST `/api/transporter/vehicles/draft` (text), `/draft/audio` (multipart) | registered transporter | |
| POST `/api/transporter/vehicles/draft/{draft_id}/confirm` | the transporter who made the draft | |
| POST `/api/transporter/jobs/{jid}/proof` (multipart: kind, lat, lon, accuracy_m, photo, weighbridge_slip, seal) | the transporter holding that deposit job | the photo back to anyone |
| GET `/api/transporter/ledger` | registered transporter | a case id, farmer, buyer, price, slip figure or any account but his hire and deposit |
| GET `/api/transporter/return-loads` | registered transporter | who sells, price, buyer |
| POST `/api/escrow/buyer/{lot_id}/cancel` | the buyer the farmer chose, after pay-in, before loading | |
| POST `/api/escrow/buyer/{lot_id}/delivered` | the buyer the farmer chose | |
| GET `/api/escrow/buyer` | registered buyer (his lots) | case id, farmer, village, dues |
| GET `/api/escrow/case/{cid}` | the lot's farmer | transporter's name, phone or score |
| GET `/api/escrow/summary` | the Cafe | any lot, price or slip figure (counts and ledger health only) |
| POST `/api/demo/escrow/no-show` | demo key only | |

Every job on `/api/transporter/jobs` and `/schedule` also carries `money`: `money_secured`, `secured_paise`,
`held_payments`, `deposit_paise`, `deposit` (held, returned, forfeited), `hire_released_paise`, `waiting_for`
(pickup_proof, drop_proof, buyer_confirm), `simulated: true`.

## Parameters (`src/bele/levels/escrow/params.py`)

| Name | Value | Source |
|---|---|---|
| DEPOSIT_PCT_OF_HIRE | 10% of the hire | assumed |
| DEPOSIT_MIN_PAISE | Rs 200 | assumed |
| NO_SHOW_GRACE_MIN | 60 minutes after the slot | assumed |
| TRANSPORTER_LATE_CANCEL_HOURS | 2 hours before the slot | assumed |
| FORFEIT_TO_FARMER_PCT | 50% farmer, 50% buyer | assumed |
| BUYER_CANCEL_KEEP_PCT | 25% of the freight hold | assumed |
| SCORE_START, SCORE_NO_SHOW, SCORE_EARLY_CANCEL, SCORE_DELIVERED, SCORE_MIN_TO_ACCEPT | 100, -25, -5, +5, 50 | assumed |
| PROOF_MAX_BYTES, PROOF_MAX_PER_KIND | 1.5 MB, 3 per kind | ours (disk) |
| PROOF_RADIUS_KM | 40 km from the reference mandi | assumed |
| PROOF_EARLY_HOURS | 2 hours before the slot | assumed |

None of these could be cited to a published source. They are to be replaced after the field calls.

## Proof that the default sale did not move

* `uv run python eval/agent_harness.py --cases 200 --seed 2026` on this branch gives a result file identical, key
  for key, to the same command on baseline `4e6b9a9` (200 lots, 0 violations, 559/559 attacks refused,
  158 paid / 35 stored / 7 stopped). The totals quoted in the contract (557/557, 153 / 35 / 12) were not produced by
  this command on the baseline either; they come from an earlier run.
* `eval/attacks_escrow.py` sells the stage's sample lot (`BELE_DEMO_IDS=694`, the Manjunath dues) twice: as before,
  and with a registered transporter with a listed vehicle who accepts, posts pickup and drop proof and gets the
  buyer's confirm. Both slips are the same figure for figure, and the ledger balances with every hold released once.
  On today's server clock that script's flow gives a best bid of 1,610 and 32,200 = 16,200 + 1,500 + 14,500 on both
  the baseline and this branch; the deck's 1,620 and 32,400 were not reproduced by this flow (not investigated here).
* The two existing digest tests of seeded lots (`test_roles.py`) still pass byte for byte.

## Legal note

In production, holding a buyer's freight advance or a transporter's deposit is holding funds for others, which in
India needs a licensed payment partner: the RBI's Master Direction on Regulation of Payment Aggregator (PA),
RBI/DPSS/2025-26/141, 15 September 2025 (updated as on 11 November 2026), requires a non-bank aggregator to be
authorised by the RBI and to keep merchant funds in an escrow account with a scheduled commercial bank used only for
that business (https://rbi.org.in/Scripts/BS_ViewMasterDirections.aspx?Id=12896, read 16 December 2026). It
replaced the 2020 guidelines, DPSS.CO.PD.No.1810/02.14.008/2019-20. This prototype's ledger is a record: it is
simulated and moves no money.

## Simulated

The buyer's pay-in and settlement (as before), the transporter's deposit wallet, the standby transporter, the drop
confirm of a simulated buyer (recorded for him in the attack script), the weighbridge slip (typed, not read). The seal
check calls the quality level if it is installed and exposes `verify_seal`; it is not installed on this branch, so
every seal is recorded as given and marked "not verified".

## Not built

* Booking a vehicle against a harvest date before the sale exists (advance booking here is accepting a job ahead of
  its slot, against its pickup date).
* One job at a time per transporter (the existing overlap check); a second vehicle widens what he can take, not how
  many at once.
* A drop the buyer never confirms stays held and shows in the Cafe's count; there is no automatic release and no
  dispute flow.
* The farmer's own cancel after a registered accept carries no charge; his deposit is returned.
* No compensation to the farmer when the buyer cancels late.
* No web screen yet (wave 2). Proof photos are not downscaled; the size cap is the only guard.
