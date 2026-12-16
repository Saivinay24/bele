# Deal lock: API contract between the backend and the web (16 Dec 2026, section 19 of the discussion context)

Switch: `BELE_DEAL_LOCK=1` (set by `scripts/start_prototype.sh`). Off by default so the pinned tests, the harness and
the attack lists stay byte for byte what they were. `GET /api/meta` says `features.deal_lock: true|false`.
Money is in paise unless the name says rupees. Errors are `{"error": {"code", "message"}}`.
Everything Bele does here is real state on the case file and the deal ledger. Only the bank is simulated: every
payment answer carries `bank: {"simulated": true, "partner": "licensed escrow partner bank (simulated)"}`.

## The rule

1. A registered buyer asks for a **field visit** on a lot he can see. The farmer says yes or no. After a yes the buyer
   sees the village cluster for that lot (nothing else about the farmer) and marks the visit done after he has seen the crop.
2. Only after his visit is done may he bid. His bid is **binding** and carries an **earnest deposit**
   (`EARNEST_PCT` of bid value, param, assumed). The bid enters the sealed round only when the deposit is paid into the
   sale's virtual account. A replaced bid tops up or part-releases the deposit.
3. The simulated buyers' visits and deposits are simulated and labelled, so a farmer alone still gets bids.
4. Farmer's yes on a buyer: the winner's deposit stays held; the **standby** (second best) deposit stays held until the
   winner has paid load 1; every other deposit is released at once.
5. **Loads.** `loads = ceil(quantity / TRUCK_CAPACITY_QTL)`. Each load is paid IN FULL before it moves: no truck is
   booked for a load until its payment is in the virtual account. No part payment is accepted (an amount other than
   the load amount is refused). Remaining loads are committed by the deposit.
6. The buyer **walks away** (he says so, or does not pay a load by its due time after the reminders): his deposit goes
   to the farmer, loads already delivered stay settled, and the standby is put to the farmer for what is left (his yes
   is still needed).
7. On delivery of the last load the winner's deposit is released back to him.
8. Every step is a ledger line both sides can read.

## Payment methods (simulated bank)

`method`: `neft` | `rtgs` | `imps` | `cash_branch` | `cash_bc`. Limits come from `levels/deal/params.py` with source
and date (see `docs/PAYMENTS.md`): RTGS minimum Rs 2,00,000; IMPS maximum Rs 5,00,000; cash refused at Rs 2,00,000 or
more (Income Tax Act section 269ST) with a message that names the rule; a banking correspondent deposit has its own
smaller cap (param). UPI is listed as `available: false` with the reason (per-transaction limit).

## Endpoints

| Method, path | Who | Body | Returns |
|---|---|---|---|
| POST `/api/deal/lots/{lot_id}/visit` | registered buyer | `{}` | `{visit_id, status: "requested"}`; 409 `ALREADY_ASKED` |
| POST `/api/deal/cases/{cid}/visits/{visit_id}/answer` | the lot's farmer | `{allow: bool}` | `{status: "allowed"|"refused"}` |
| POST `/api/deal/lots/{lot_id}/visit/done` | that buyer, after allowed | `{}` | `{status: "done"}` |
| POST `/api/buyer/lots/{lot_id}/bids` (existing) | registered buyer | as today | deal lock on: 409 `VISIT_FIRST` without a done visit; else adds `deposit: {reference, amount_paise, due: true, virtual_account}` and `binding: true`; the bid is not in the round until the deposit is paid |
| GET `/api/deal/methods?amount_paise=` | any signed key | | `[{method, label, available, reason?, limit_note}]` |
| POST `/api/deal/pay` | the buyer who owes it | `{reference, method, amount_paise}` | `{paid: true, utr, bank}`; 422 `PART_PAYMENT` if the amount is not the full amount due; 422 `METHOD_LIMIT` |
| POST `/api/deal/lots/{lot_id}/walk` | the chosen buyer, before the last load is loaded | `{}` | `{forfeited_paise, to: "farmer"}` |
| GET `/api/deal/buyer` | registered buyer | | list, newest first, one row per lot he touched (below) |
| GET `/api/deal/case/{cid}` | the lot's farmer | | the farmer's view (below) |

`virtual_account`: `{account_no, ifsc, beneficiary: "Bele sale <public lot id>", bank, simulated: true}`. One per sale,
derived from the public lot id (deterministic).

### GET /api/deal/buyer row

```
{lot_id, crop, quantity_qtl, area,
 visit: {visit_id, status: "requested"|"allowed"|"refused"|"done", village_cluster|null},
 bid: null | {price_per_qtl, quantity_qtl, binding: true,
              status: "deposit_due"|"in_round"|"won"|"standby"|"released"|"forfeited"},
 deposit: null | {reference, amount_paise, state: "due"|"held"|"released"|"forfeited"|"to_farmer"},
 loads: [] | [{n, of, quantity_qtl, amount_paise, reference,
               state: "not_due"|"due"|"paid"|"truck_booked"|"picked_up"|"delivered", due_at|null, utr|null}],
 next: null | {what: "pay_deposit"|"pay_load"|"wait", reference, amount_paise, due_at},
 virtual_account, can_walk: bool, walk_costs_paise,
 ledger: [{at, what, amount_paise, from, to, note}] }
```
Never: the farmer's name, phone, dues, lender, his trader's quote, another buyer or any other bid.

### GET /api/deal/case/{cid}

```
{deal_lock: true, public_lot_id, virtual_account,
 visits: [{visit_id, buyer_name, buyer_kind, status}],      // names as the farmer already sees bidders
 deposits_held: n,                                           // a count while the round is open, never an amount per buyer
 buyer: null | {name, deposit_paise, deposit_state},         // the chosen buyer, after the farmer's yes
 standby: null | {name, held: bool},
 loads: [{n, of, quantity_qtl, amount_paise, state, paid_at|null}],
 forfeits_to_you_paise, 
 ledger: [{at, what, amount_paise, from, to, note}]}         // same lines the buyer sees for this sale, in the farmer's language under `text`
```

### Farmer planning (same build, not deal lock)

| GET `/api/farmer/outlook?crop=&mandi=` | registered farmer (person key) | | `{crop, mandi, as_of, forecast: [{weeks, low, high, held_out_coverage, n}], seasonal: [{month, low, median, high, years}], labels: {forecast, seasonal}, source}`. `forecast` is the calibrated range (4 and 8 weeks). `seasonal` is observed history by calendar month from the real Agmarknet rows, labelled "history, not a forecast". A crop with no data returns empty lists and says so. |
| GET `/api/farmer/prices?crop=&quantity_qtl=&mandi=` | registered farmer | | `{as_of, age_days, rows: [{market, distance_km, price_per_qtl, freight_per_qtl, net_per_qtl, net_to_hand_rupees, estimate}], source}` ranked by net to hand after freight, from the research store or the snapshot. |
