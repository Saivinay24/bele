# Deal lock: a binding bid, a field visit first, money held by the bank

Package `src/bele/levels/deal/` (truck by truck in `cycle.py`, planning screens in `planning.py`, ledger in
`ledger.py`, numbers in `params.py`).
Tests `tests/test_deal.py`. Walk `eval/deal_walk.py`. Sentences `src/bele/lang/more/deal.py` (machine drafted in
Kannada, Telugu and Hindi, native check pending). Contract `docs/levels/DEAL_CONTRACT.md`.

## The switch

`BELE_DEAL_LOCK=1` in the environment, or `create_app(..., deal_lock=True)` in tests. Off by default. When off, every
existing endpoint answers exactly as before (tested: same bid answer, same pay-in, same recovery), the deal POSTs
answer 404 `DEAL_LOCK_OFF`, `GET /api/deal/buyer` answers `[]` and `GET /api/deal/case/{cid}` answers
`{"deal_lock": false}`. When on, `GET /api/meta` carries `features.deal_lock: true`. When off the key is absent rather
than `false`, because an existing test pins `features` to `{"harvest_machines": false}`.

Lots listed before the switch was first turned on keep the old path to the end. Their case ids are recorded at
switch-on, so a lot never changes rules halfway.

## What it does

1. **Field visit first.** A registered buyer asks to visit a lot. The farmer allows or refuses in his language. Only
   after he allows does the buyer see the village cluster (never the farmer's name or phone). The buyer marks the
   visit done. Each step is an event on the case file (`deal_visit_requested`, `deal_visit_answered`,
   `deal_visit_done`).
2. **Binding bid with a deposit.** A bid before a done visit is refused with 409 `VISIT_FIRST`. A bid after it gets a
   deposit reference. The bid enters the sealed round only once the deposit is paid through `POST /api/deal/pay`.
   A deposit paid after the round closed is refused (409 `ROUND_CLOSED`). A replaced bid tops up or part-releases the
   deposit already held, so only the difference moves.
3. **Pay-in only through the bank.** After the farmer's yes, a registered buyer's money comes in only by
   `POST /api/deal/pay`, the full amount of each load (422 `PART_PAYMENT` otherwise), by a method whose legal limit
   fits (422 `METHOD_LIMIT` otherwise). The simulator does not pay in for him. The case moves the moment the pay-in
   lands: the truck is booked in the same call.
4. **Truck by truck.** A lot of more than one truck (`ceil(quantity / 70 quintal)` loads, full trucks first) goes
   one load at a time. Load n is paid in full, then its truck is booked, it is weighed and its moisture read at the
   farm gate and it is loaded, and it reaches the buyer (simulated, `LOAD_TRANSIT_HOURS` after loading). Only then is
   load n+1 due, at his bid's payment delay from that moment and never sooner than `NEXT_LOAD_MIN_HOURS`. A load not
   due yet cannot be paid (409 `NOT_DUE`). The loads not yet paid are committed by his deposit. The case stays in
   "waiting for the buyer's money" while the loads cycle; each load's truck, weighment and delivery are events on the
   case file (`deal_load_truck_booked`, `deal_load_picked_up`, `deal_load_delivered`, `deal_load_due`). When the last
   load is loaded, the engine's own money-in, truck and pickup are written once for the whole lot, and the engine draws
   the one slip with `settle()` (unedited) on the total weighed, the moisture cut averaged by weight, and the trucks'
   hire added up. Load states, as the contract names them: `not_due`, `due`, `paid`, `truck_booked`, `picked_up`,
   `delivered`.
5. **Stopping part way.** If the buyer walks away or does not pay the next load by its due time and the engine's
   reminders, the engine's buyer recovery runs. His deposit goes to the farmer. A load he paid that has not been loaded
   goes back to him. The loads already loaded stay sold: they are settled on their weighed quantity with `settle()`,
   dues first, on their own slip, read to the farmer, and paid out on his yes to that exact figure
   (`POST /api/deal/cases/{cid}/part/yes`), whatever becomes of the rest of the lot. The lot is then cut to what is
   left, the dues to what that part did not clear (a fixed figure, no further interest computed), and the remaining
   offers are ranked again for that quantity and put to the farmer, the standby first. His yes is still needed, and
   the next buyer also goes truck by truck.
6. **A load refused at the farm gate.** If a load reads beyond the engine's weight tolerance or moisture limit, it is
   not loaded and its payment goes back to the buyer. The loads already loaded stay sold (as above). The case stops and
   goes to the Cafe to be listed again, as the engine does for a one-truck lot. His deposit comes back: not his fault.
7. **The farmer's undo.** The engine lets the farmer cancel an agreed sale until the truck is loaded. Truck by truck,
   that is until the first load is loaded. Loads paid and not loaded go back to the buyer.
8. **No pay-in.** If he does not pay by the existing reminders, the existing recovery runs (`buyer_no_funds`), and
   his deposit goes to the farmer.
9. **Walking away.** `POST /api/deal/lots/{lot_id}/walk` before loading, an escrow cancel after paying, or not paying:
   the deposit is forfeited to the farmer (`deal_forfeited` on the case file, told to the farmer in his language), any
   load already paid is refunded to the buyer, and the standby buyer is offered to the farmer through the existing
   recovery. The farmer's yes is still needed for the standby.
10. **Deposit release.** Buyers not chosen get their deposit back when the farmer chooses. The standby's comes back
   once the winner pays in. The winner's comes back at delivery (the slip). A cancelled sale, a re-auction or a
   stopped case releases every deposit still held.
11. **Ledger.** A double-entry ledger in paise, replayed from the case file and the deal tables, never stored as a
   second truth. Accounts: buyer, earnest hold per buyer, the sale's virtual account, the farmer, payouts. Tests check
   that every line balances, nothing is created or lost, and every hold is back at zero when a sale finishes.
12. **Planning screens for the farmer** (mounted with the level, not behind the switch): the price outlook and where
   his crop fetches the most after freight. Real data only; when there is none, empty lists and a note.

## AI vs rules

| Step | Who decides |
|---|---|
| Deposit amount, release, forfeit | rules in `params.py` and `ledger.py` |
| Whether a method fits the amount | rules (legal limits below) |
| Whether a bid is in the round | rules (visit done, deposit paid, round open) |
| Pay-in amount, refunds, payouts | rules; the existing slip arithmetic is unchanged |
| Price outlook | the existing calibrated Chronos-2 ranges, read only; no new model |
| Sentences to the farmer | fixed tables in four languages |

No language model is called anywhere in this level (tested). It never decides money.

## Endpoints

| Endpoint | Who | Never returns |
|---|---|---|
| `POST /api/deal/lots/{lot_id}/visit` | buyer | farmer name, phone, village before he allows |
| `POST /api/deal/cases/{cid}/visits/{visit_id}/answer` `{allow}` | farmer (lot key) | buyer phone |
| `POST /api/deal/lots/{lot_id}/visit/done` | buyer (allowed) | |
| `GET /api/deal/methods?amount_paise=` or `?reference=` | buyer, farmer, transporter, operator | with a reference: only the calling buyer's own |
| `GET /api/deal/quote?lot_id=&price_per_qtl=&quantity_qtl=` | buyer | farmer, other bids |
| `POST /api/deal/pay` `{reference, method, amount_paise}` | buyer | other buyers' bids or deposits |
| `POST /api/deal/lots/{lot_id}/walk` | buyer | |
| `POST /api/deal/cases/{cid}/part/yes` `{amount_paise}` | farmer (lot key) | |
| `GET /api/deal/buyer` | buyer | farmer name, phone, lender, dues, other bids |
| `GET /api/deal/case/{cid}` | farmer | bid amounts, ledger and loads while the round is open |
| `GET /api/farmer/outlook?crop=&mandi=` | farmer (person key or lot key) | |
| `GET /api/farmer/prices?crop=&quantity_qtl=&mandi=` | farmer (person key or lot key) | |

Error codes: `VISIT_FIRST`, `ALREADY_ASKED`, `ALREADY_ANSWERED`, `NOT_ALLOWED`, `ALREADY_PAID`, `REPLACED`,
`PART_PAYMENT`, `METHOD_LIMIT`, `ROUND_CLOSED`, `NOT_DUE`, `NOT_NOW`, `NOT_LOCKED`, `AMOUNT_MISMATCH`,
`DEAL_LOCK_OFF`. Answers also
carry fields beyond the contract: `deposit_paise`, `already_held_paise`, `released_paise`, `due_by`, `in_round`,
`bank`, a multi-load note, `simulated` flags, `weighed_qtl` per load, `parts` (loads settled before a sale stopped
short), `load_state` on a load payment, and `refunded_paise` and `loads_kept` on a walk.

## Numbers and sources (`params.py`)

| Param | Value | Source |
|---|---|---|
| `EARNEST_PCT` | 5% of bid value | assumed for the prototype |
| `EARNEST_MIN_PAISE` | Rs 1,000 | assumed |
| `RTGS_MIN_PAISE` | Rs 2,00,000 minimum | RBI RTGS FAQ |
| `IMPS_MAX_PAISE` | Rs 5,00,000 per transaction | RBI statement, 8 Oct 2021 |
| `CASH_BAN_PAISE` | cash refused at Rs 2,00,000 or more (amount or sale total) | Income-tax Act s.269ST, re-enacted as s.186 of the 2025 Act; CBDT Circular 27/2017 |
| `CASH_BRANCH_MAX_PAISE` | Rs 50,000 walk-in cash at a branch | RBI Domestic Money Transfer Directions 2026, para 8 |
| `CASH_BC_MAX_PAISE` | Rs 5,000 cash at a banking correspondent | same Directions |
| `UPI_P2P_MAX_PAISE` | Rs 1,00,000; UPI listed as not available | RBI statement, 9 Apr 2025 |
| `LOAD_TRANSIT_HOURS` | 6 hours from loading to delivery, for a load before the last | assumed; delivery is simulated |
| `NEXT_LOAD_MIN_HOURS` | the next load is due no sooner than 2 hours after the last one arrived | assumed |

Each figure is copied from the project payments note (`docs/PAYMENTS.md`) with its link in the docstring. Treating the
sale's virtual account as "another person's account" for the cash limits is our reading, not a ruling.

## What is simulated

- **The bank and the escrow partner.** The virtual account, every credit, refund and release are software. No money
  moves. In production a licensed escrow partner holds the money; Bele never does. The IFSC `SIMU0BELE01` is visibly
  made up.
- **Simulated buyers' visits and deposits.** The harness and demo buyers are not people; their visits and deposits
  are simulated and labelled `simulated` in every answer.

## What is not built

- **Registered transporters on the per-load trucks.** Each load's truck is the standby simulated transporter's
  booking. A registered transporter does not see those bookings, and a per-load truck does not share with a
  neighbour's load. The engine's own booking (the last load) is the only one the held-payments level sees.
- **The part sale in the passbook and the lender's receipt.** A part settled when a sale stopped short is paid out by
  the deal level. It is on the case file and both ledgers, but not yet in the passbook statement, and the lender is
  not asked to acknowledge that payment.
- After the farmer undoes a sale, choosing the same buyer again does not ask him for a new deposit.
- UPI collect, a real bank or escrow partner, and the monthly cash limit at a banking correspondent.
- No web screens in this level.

## Evidence

- `tests/test_deal.py`: 19 tests (full registered sale, method limits, release rules, walk, no-pay, escrow cancel,
  replaced bid, closed round, a 150 quintal lot truck by truck, walk after load 1 is delivered with the rest sold to
  the standby, no pay-in for load 2, a load refused at the farm gate, the farmer's undo, walk after paying load 1,
  privacy canaries, switch off unchanged, lots listed before the switch, planning screens, no language model call).
  Full suite 685 passed.
- `eval/deal_walk.py`: 9 of 9 checks held (`evidence/E-deal_20261216-195008.json`).
- With the switch off, the agent harness on the five record seeds gives the same totals as the record: 557/557
  approval attacks refused, 153 paid, 35 stored, 12 stopped, 0 violations.

## Weigh first (`BELE_WEIGH_FIRST=1`, 20 Dec 2026)

Buyers bid a rate per quintal. Nothing is asked on the farmer's estimate: it sets only the earnest deposit and the
"about Rs X" figure he hears.

1. Farmer's yes: case goes to `weighing` (`harvest_scheduled`). The buyer, or a man he sends, must be at the field
   within `HARVEST_ARRIVE_HOURS` (24; prototype `BELE_HARVEST_ARRIVE_MINUTES`, 15).
2. Both tap "I am here" (`arrived`, farmer by reply intent `here`, buyer by `POST /api/buyer/lots/{lot}/weigh/here`).
   The farmer cuts only after that.
3. Loaded and weighed together. Each types the net weight from the slip (`weight` intent / `.../weigh/weight`).
   A mismatch (more than 0.01 qtl) clears both entries (`weight_mismatch`). A match: `weight_agreed`, then
   `funds_requested` = rate x agreed net (less dues a matching lender nets off).
4. The buyer pays that exact total; the lorry leaves at once (no loading slot, no neighbour pooling); `picked_up`
   carries the agreed weight, no re-weigh, no gate moisture cut. Then the slip: lender first.
5. No-show: the deposit goes to the farmer (`buyer_no_show`) and the next offer is put to him, crop still standing.
   The farmer can cancel until the slip exists. Truck by truck is off in this mode: one pay-in, after all of it is
   weighed.

Gaps: the lorry is booked after the weighbridge, not at harvest scheduling (a real lorry has to be at the field to
carry the crop to the weighbridge); the seeded transporter jobs are therefore seeded on the pay-first path. The
weighbridge slip is simulated. The new kn/te/hi sentences are machine drafted (docs/LANG_REVIEW.md).

Hold-up at the field (tested, `test_a_buyer_who_will_not_pay_after_the_crop_is_weighed_loses_his_deposit`): the rate is
fixed at the farmer's yes and nothing can change it; after the weight is agreed the buyer pays rate x weight or does not
pay, and not paying sends his deposit to the farmer (`deal_forfeited`, why `buyer_no_funds`) and the crop to the next
offer, or to fresh bids when the offers have gone stale.

Parked (from `docs/BUSINESS_MODEL_REVIEW_2026-12-20.md`, not built):
- slip photo with weighbridge id, time and GPS, a list of legal-metrology-stamped weighbridges, a flag when the agreed
  weight is far from the estimate or the lorry's size (two parties agreeing a fake low weight cheats the lender);
- GPS on the "I am here" tap; a farmer-side commitment (standing and first-call priority lost if he sells around an
  accepted deal);
- book the lorry at harvest scheduling, default to the buyer's own;
- Cafe share paid only after the slip clears, clawed back on a proven dispute; a Cafe operator may not buy or lend on lots
  he onboards;
- the "yard pays more" rule: put MSP or a state scheme first when it beats the best bid (needs a scheme feed).
