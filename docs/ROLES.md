# Five roles, one sale

**Since the final spec of 16 Dec 2026: four roles by default.** The harvest machine owner role is switched off behind
`BELE_HARVEST_MACHINES` (off unless set to `1`). Off means `api/machines.py` is not mounted: no machine key is honoured,
no `/api/machine` or `/api/harvest` route exists, `/api/meta` lists four roles and the demo session hands out no machine
key. The code, its tests and its attack list are kept and run with the flag on. The sections on the machine owner below
describe the role when the flag is on.

The farmer, the buyer, the transporter, the harvest machine owner and the JanAI Cafe operator all work on the same lots and the same sale. There is no second system for any of them. The transporter is the truck our sale already books, now with its own screen. The harvest machine owner is the step before the sale: harvest, sale and truck sit on one timeline of the same lot.

Every call carries a signed key (`<role>.<subject>.<signature>`). A key for one role is refused on every other role's endpoints. A buyer, transporter or machine key for someone the Cafe has not registered is refused (403), even when its signature is right.

## What each role can see and do

| Role | Can see | Can do | Never sees |
|---|---|---|---|
| Farmer | His own lot: the read-back, the offers as what reaches his hand, the slip, the case file. When a registered transporter holds his truck, that transporter's name and vehicle (it is his sale) | List a lot after a one-time code, say yes or no at each gate, name an offer, cancel before loading, release or hold the payout, share his passbook | Other farmers' lots; sealed bids while the round is open |
| Buyer | Open lots (crop, quantity, grade, "near <mandi>", the seller's weighing record without a name), every shared and unsold lot of any crop near him by distance (`GET /api/buyer/nearby`), where he could sell a lot (`GET /api/buyer/where-to-sell`), the supply calendar, his own needs, and the lots he won (`GET /api/buyer/won`): his own bid, what he pays in, whether his money is in, how delivery is going, and the village cluster from the farmer's confirm onward | Post a need (no price), place one sealed bid per lot, choose his own truck or "let Bele arrange the truck" (`pickup_by_buyer`) | The farmer's name, phone, dues, the lender, the trader's quote, other bids, the case id; the village until the farmer has chosen him |
| Transporter | Truck jobs near his base mandi: pickup village cluster, nearest mandi, destination mandi, crop, quintals per lot, how many lots, the loading slot, the distance and his hire. His schedule, the weighed quintals at pickup, and his payout | Accept or decline an open job, cancel a job he holds before loading | The case id, the farmer's id, name or phone, the payee, the sale price, any bid, the sale value, dues, the lender, the buyer's name, anything said to the farmer |
| Harvest machine owner | Requests and bookings for his machine: village cluster, nearest mandi, crop, acres, the day and its block, the distance from his base mandi and his hire (his posted rate x acres, an estimate) | Update his free dates and rate; accept or decline a request; mark an accepted booking done | The farmer's name or phone (the Cafe hands the contact on the day), the case id, the farmer id, any price or bid, dues, the lender, the buyer's name |
| JanAI Cafe operator | A need-to-know view of each lot: crop, quantity, home mandi, state, what it waits on, the truck's slot and whether a registered transporter holds it (yes or no, nothing about him), and a harvest booking's status and day only | Onboard buyers, transporters and machine owners, witness a loan after the farmer's yes, record a lender's claim or an advance, relist stored crop | Debts, bids, the ranking, the farmer id, what was said |

The buyer's name is kept from the transporter on purpose: on some lots the buyer is the farmer's own lender, so knowing who bought could reveal a debt.

## The transporter

**Onboarding.** The Cafe registers him: `POST /api/operator/transporters {name, mandi, vehicle?, capacity_qtl?}` (default "7 t LCV", 70 quintals). He gets a key with role `transporter`. Only an operator key can register one.

**A job** is one truck booking: one booking id (never the buyer's own vehicle), the buyer's money already in settlement, not loaded yet. A village load (neighbours' lots from one cluster to one buyer point) is one job with one leg per lot; its hire is the sum of each lot's truck hire, which is what settlement pays the transporter. The job id is a keyed hash of the booking id. It opens nothing else, and a case id or a public lot id used as a job id is not found.

**Near him** means every lot's home mandi is within 60 km by road of his base mandi (the same `INVITE_RADIUS_KM` buyers are invited from) and the load fits his truck's capacity.

**The standby.** Every truck is booked first with the simulated transporter, exactly as before this role existed. If nobody accepts, the simulated transporter keeps the booking and the sale runs as it always did. With no transporter registered, a lot's case file is byte for byte what it was (a test pins two seeded lots against commit `810f18a`).

**Accept.** The booking becomes his on every lot that shares it (event `truck_accepted`, actor `transporter:<id>`). A lot that joins the booking afterwards rides with him. A second transporter who tries gets `409 TAKEN`. The job leaves every other board.

**Decline.** The job is hidden from his board only. Nothing is written to any case file.

**Pickup and payout.** His schedule shows the weighed quintals when the truck is loaded (read from the case's `picked_up` event), and the payout once each lot on the truck is paid (read from that lot's settlement line `transporter`, to the paisa).

## The schedule rule

Each job he holds blocks his truck for a fixed `[pickup_at, pickup_at + 4 h)` (`TRANSPORT_JOB_BLOCK_HOURS`, an assumption: one fixed block per job, not a travel-time estimate). He cannot accept a job whose block overlaps one he already holds: `409 OVERLAP` with `clashes_with` naming the job. Two blocks that only touch do not overlap. An open job on his board already carries `clashes_with` when it would clash.

This is an overlap check and nothing more (`src/bele/domain/schedule.py`). There is no route planning, no travel time, no matching of jobs to transporters and no optimiser. Who takes which job is each transporter's own choice.

## How a cancel flows

There is one path for a cancelled truck, whoever cancels it:

1. `recovery {what: truck_cancel}` and `truck_cancelled` go on the case file. The actor is `transporter:<id>` when a registered transporter cancelled, `system:transport` (simulated) for the simulated transporter or an injected `truck_cancel` failure.
2. A new truck is booked with the standby simulated transporter, and the farmer hears the existing "truck rebooked" line. No new sentence was added to any language.
3. The new booking is a new job, open to every transporter near it.
4. After three recoveries on one lot the agent stops and hands the lot back to the farmer and the Cafe, as before.

When the truck a registered transporter holds is cancelled (by him, or by the injected failure at the loading slot), it is cancelled for every lot on that booking first, then each lot is rebooked, so no lot rejoins the cancelled truck. His schedule keeps the cancelled job with `cancelled.by` = `you` or `simulated_failure`. If the lot leaves the truck for another reason (the farmer cancels the sale before loading, or the lot is not loaded at the farm gate), it shows `sale_cancelled`.

A transporter can cancel only a job he holds and only before it is loaded. Cancelling someone else's job, an open job or a loaded one is not found (404).

## The buyer's market screens

Both are read-only (`src/bele/api/market.py`): nothing on them places, changes or withdraws a bid, and a test checks the case files' event count is unchanged after many calls. Bele suggests; he decides.

**Shared and unsold.** A lot shows on either screen only when the farmer's yes to sharing was taken (`approval_used` for gate `share_lot`) and the lot actually went out to buyers (a `bids_invited` event), and it is not sold: its state is bidding, the lender's last look, awaiting the farmer, or stored, with no sale he has confirmed. A lot in draft, waiting on the lender question or a dues dispute never shows. From the farmer's confirm onward it leaves; if that sale is cancelled and he is back at his offers, it shows again.

**Nearby** (`GET /api/buyer/nearby`). Every such lot, of any crop, nearest first by distance from his base mandi (the flat 15 km farm leg plus the estimated road distance between the two mandis, the same distance a bid is ranked on), then by harvest date (a lot without an ISO date goes last). Per lot: the public lot id, crop, quintals, acres (typed at listing, may be null), harvest date (the lot's ready date when it is an ISO date, else null), "near <mandi>", the distance, `open_for_bids` (the sealed round is open, with its closing time) or `coming_up` (the round has closed and the farmer is deciding, or the crop is in storage), whether he buys that crop, whether he has a live bid on it, and an estimated freight per quintal to him from Bele's truck cost model. The reply carries `today` (the server's date, the clock the stage demo advances), and so do his won rows and the harvest machine list: the screens count "tomorrow", "in N days" and "was N days ago" from it, never from the browser's clock.

**Where to sell** (`GET /api/buyer/where-to-sell?lot_id=<public id>&price_per_qtl=<optional>&pickup_by_buyer=<optional>&delivery_mandi=<optional>`). For one lot he can see: real Agmarknet maize modal prices from a committed snapshot (`data/market_snapshot_maize.json`, week of 25 Jun 2017, the same week the demo's bids are anchored on) for the 7 cluster yards and 11 larger Karnataka yards (Bangalore, Hubli, Gadag, Haveri, Ranebennur, Chitradurga, Bellary, Mysore, Hanagal, Hirekerur, Kottur), each with its own price week. For each yard: a distance, freight per quintal, net at market (price minus freight) and, if he gave his price, the estimated margin per quintal (net minus his price) and for the lot. Which truck leg is his depends on the kind of bid, and the response says which in `basis` and, in plain words, `basis_note`: with `pickup_by_buyer=true` ("I send my own vehicle") his price is at the farm gate, so the distance and freight are farm to yard (the flat 15 km farm leg plus the road distance) and the basis is `farm_gate_own_vehicle`; with `pickup_by_buyer=false` ("Bele arranges the truck") his price is for the crop delivered at his delivery mandi (`delivery_mandi`, one of the seven cluster mandis, default his registered mandi; any other value is 422) and the hire from the farm is paid out of the sale, so freight is 0 at that mandi and, for any other yard, the truck model for the road distance from that mandi to the yard (no farm leg), and the basis is `delivered_at_<mandi>`. With neither parameter the response is the farm-gate one. Example, 20 quintal near Davangere at Rs 1,590: delivered at Davangere, the Davangere yard (Rs 1,596.33) is about +Rs 6 a quintal; with his own vehicle the Rs 75 farm leg makes it about -Rs 69. `big` marks a yard that took at least 20,000 t of maize in the last 52 weeks of the data. Every row carries `estimate: true`; freight is truck hire only, tolls and loading not included; the margin is before Bele's buyer fee and any yard charges (a Karnataka yard's commission is on the yard's buyer). Onion, tomato and the other crops have no market data, so they get no markets and a note: an illustrative price is never shown as a market price. A lot id he cannot see is 404.

**What he never sees on them.** The village, the farmer's name or phone, dues, the lender, the trader's quote, any other buyer's bid, the case id. A privacy canary in `tests/test_market.py` checks the raw text of both responses.

**When he learns the village.** Only on his won lots (`GET /api/buyer/won`, field `village_cluster`), only when the farmer chose his bid, from the farmer's confirm onward, so he knows where to collect. It goes back to null if that sale is cancelled. A buyer who lost never sees it. This keeps the consent line read to the farmer ("buyers will not get your name, village, phone") true for every buyer he has not chosen.

## The buyer's won lots

`GET /api/buyer/won` lists every lot where the farmer chose this buyer's bid, from the confirm onward, newest first: the public lot id, crop, quantity, "near <mandi>", the village cluster (null once that sale is cancelled), his own price and the amount he pays in, `truck` (`own` or `bele`), the pay-in (due, received, when) and delivery (`awaiting_payin`, `truck_booked`, `truck_accepted`, `picked_up`, `settled` or `cancelled`, with the slot, weighed quintals and moisture once loaded, and whether the standby or a registered transporter holds the truck). A buyer who lost sees nothing of it.

## The harvest machine owner

At harvest a farmer needs a combine harvester, a thresher or a maize sheller. This is a step of the sale, not a machinery rental product: nearest free machine first and an overlap check, nothing more. No labour (the farmer arranges it; that is PS 8.2), no routing, no price discovery for hire.

**Onboarding.** The Cafe registers him: `POST /api/operator/machines {name, kind, mandi, village?, rate_rupees_per_acre, free_from, free_to}`, kind one of `combine_harvester`, `thresher`, `maize_sheller`. He gets a key with role `machine`, shown once. Only an operator key can register one. He reads his machine at `GET /api/machine/me` and changes his free dates and rate with `POST /api/machine/me`. The rate is what he posts; Bele never sets it.

**Who may book.** The lot's own farmer key; or a registered buyer whose bid the farmer has chosen for that lot (confirmed, and the choice still stands), and then the buyer pays the machine. Nobody else: not the Cafe operator (a booking commits the farmer's field and money, so it needs his own key), not another buyer, not a transporter, not a demo key. A buyer names the lot by its public lot id only. A lot that is loaded on the truck, paid, stopped or going into storage gets no new booking (409 `LOT_CLOSED`), and a lot has at most one live (requested or accepted) booking at a time (409 `ALREADY_BOOKED`; cancel it first).

**The farmer's list.** `GET /api/harvest/machines?lot=<id>&date=<day>&acres=<n>` lists the machines free on that day, nearest first by the distance from the machine's base mandi to the farm (the same assumed flat 15 km farm leg the truck model uses, `geo.FARM_TO_LOCAL_MANDI_KM`, plus the road distance between the machine's base mandi and his home mandi; a machine at his own mandi is 15 km, not 0, because the farm is not at the mandi; the owner's bookings show the same figure): name, kind, base mandi, distance, rate, and the estimated hire when acres are given. The day defaults to the lot's `ready_date` when that is a date; with neither, nothing is listed. The reply also carries `booking`: the lot's current (requested, accepted or done) booking in the Booking shape, whoever made it, or null; the chosen buyer sees the farmer's booking this way (he is the chosen buyer), so his screen shows its status instead of a second Book action. Never the owner's key and never another lot's booking. A buyer's won rows (`GET /api/buyer/won`) carry the lot's `harvest_date`, `acres` and `harvest: {status, date, booked_by}` (null when there is no booking or it was cancelled or declined); a buyer the farmer did not choose has no won row and gets 403 on the list.

**Booking.** `POST /api/harvest/bookings {lot, machine_id, date, acres}` makes a request. The day must not be before today (server clock) and must be inside his free dates (422 `OUTSIDE_FREE_DATES`). A day that differs from the lot's `ready_date` is allowed; the booking says whether it matches (`matches_ready_date`). The booking id is random and opens nothing else. Whoever booked may cancel a requested or accepted booking (`POST /api/harvest/bookings/{id}/cancel`); anyone else gets 404.

**The owner's moves.** `GET /api/machine/bookings` lists his bookings newest first (a request that would clash carries `clashes_with`). He may accept or decline a request and mark an accepted booking done.

**The schedule rule.** One fixed block per booking: `[date at 07:00, + 10 h)` (`HARVEST_DAY_START_HOUR`, `HARVEST_JOB_BLOCK_HOURS`, both assumed). It is the transporter's overlap check (`src/bele/domain/schedule.py`), reused. A request does not block the day; his accept does. Accept is refused with `409 OVERLAP` and `clashes_with` when the block overlaps a booking he has already accepted (or marked done), and a new request for a day he has already accepted is refused the same way at once. After a cancel the day is free again; a declined request never held it.

**Who pays and why it is outside the slip.** The hire shown is his posted rate x acres, labelled an estimate, paid directly to him by whoever booked (`paid_by`: farmer or buyer). It is not in `settle()`: putting it there would change the slip read aloud in three languages, the ranking and the harness invariants ten days before the finale (decision D6). Paying it from the slip is the next step.

**On the case file.** `harvest_requested`, `harvest_accepted`, `harvest_declined`, `harvest_cancelled` and `harvest_done` go on the lot's case file, the way a bid does. They fold into `harvest` (the latest booking: status, day, machine name and kind, acres, estimated hire, who booked and pays), returned in the farmer's case view. The Cafe's view shows `harvest: {status, date}` only. They never change the lot's state, plan, pending question or settlement: a test runs the same seeded lot with and without a booking at every stage and finds every other event and the slip equal.

## New endpoints per role (final spec levels, 16 Dec 2026)

Each level declares who may read each of its GETs (`GETS` in its package), and the privacy matrix in
`eval/http_attacks.py` calls every GET with every role. The full tables, with what each endpoint never returns, are in
`docs/levels/<LEVEL>.md`.

| Role | New endpoints | Level |
|---|---|---|
| Public (no key) | `GET /api/research/status`, `GET /api/honesty`, `GET /api/gains`, `GET /api/ai/status` | research, seller, retention, AI meter |
| Any signed key | `GET /api/research/prices?crop=&mandi=&radius_km=` | research |
| Farmer (person key or lot key) | `GET /api/cases/{cid}/steps`, `GET /api/cases/{cid}/receipt`, `POST /api/farmer/ask` | seller |
| Farmer | `POST /api/quality/{cid}/start`, `/photo`, `/assess`, `/seal`; `GET /api/quality/{cid}` | quality |
| Farmer | `GET /api/escrow/case/{cid}` (no transporter name, phone or score) | escrow |
| Farmer | `POST /api/farmer/crops`, `GET /api/farmer/agenda`, `GET /api/farmer/split`, `GET /api/passbook/statement`, `GET /api/guarantee/quote`, `POST /api/advisor/ask` (only a farmer who sells on Bele) | retention |
| Bank holding his shared passbook key | `GET /api/passbook/statement` (no case id, no buyer name) | retention |
| Anyone (sign up) | `POST /api/accounts/otp`, `POST /api/accounts/verify` (buyer or transporter; active at once in demo mode, pending until the Cafe approves otherwise) | buyers |
| Buyer, transporter | `GET /api/accounts/me` | buyers |
| Buyer | `POST /api/buyer/identity`, `POST /api/buyer/needs/voice` and `/{draft}/confirm`, `GET /api/buyer/agent`, `POST /api/buyer/agent/ceiling`, `POST /api/buyer/agent/place` | buyers |
| Buyer | `GET /api/quality/lot/{public_lot_id}`, `POST /api/quality/rescan` (the buyer the farmer chose) | quality |
| Buyer | `GET /api/escrow/buyer`, `POST /api/escrow/buyer/{lot_id}/cancel`, `POST /api/escrow/buyer/{lot_id}/delivered` | escrow |
| Transporter | `POST /api/transporter/vehicles`, `GET /api/transporter/vehicles`, `POST /api/transporter/vehicles/draft`, `/draft/audio`, `/draft/{draft_id}/confirm`, `POST /api/transporter/jobs/{jid}/proof`, `GET /api/transporter/ledger`, `GET /api/transporter/return-loads` | escrow |
| Transporter | `POST /api/quality/rescan` (the lot's registered transporter) | quality |
| JanAI Cafe | `GET /api/operator/accounts`, `POST /api/operator/accounts/{id}/approve` and `/reject`, `POST /api/operator/ring-flags/scan`, `GET /api/operator/ring-flags`, `POST /api/operator/ring-flags/{id}/review` | buyers |
| JanAI Cafe | `GET /api/quality/review`, `POST /api/quality/review/{rid}/resolve` | quality |
| JanAI Cafe | `GET /api/escrow/summary` (counts and ledger health only) | escrow |
| JanAI Cafe | `POST /api/research/run`, `POST /api/retention/tick`, `GET /api/ai/usage` | research, retention, AI meter |
| Farmer | `GET /api/farmer/outlook`, `GET /api/farmer/prices`, `GET /api/deal/methods` | deal (planning screens always mounted) |
| Farmer (lot key, `BELE_DEAL_LOCK=1`) | `POST /api/deal/cases/{cid}/visits/{visit_id}/answer`, `GET /api/deal/case/{cid}` (no bid amounts while the round is open), `POST /api/deal/cases/{cid}/part/yes` (his yes to the slip of the loads a buyer took before stopping) | deal |
| Buyer (`BELE_DEAL_LOCK=1`) | `POST /api/deal/lots/{lot_id}/visit`, `/visit/done`, `POST /api/deal/pay`, `POST /api/deal/lots/{lot_id}/walk`, `GET /api/deal/buyer`, `GET /api/deal/methods` (with `reference`: exactly what the pay step accepts), `GET /api/deal/quote` (deposit and loads before a bid) | deal |
| Transporter, JanAI Cafe | `GET /api/deal/methods` | deal |
| Demo key (demo mode only) | `POST /api/research/run`, `POST /api/retention/tick`, `POST /api/operator/ring-flags/scan`, `POST /api/demo/escrow/no-show` | research, retention, buyers, escrow |

Privacy matrix of record with all six levels mounted: 240 of 240 GET calls answered as declared (see `evidence/README.md`).

## What is simulated

- The standby transporter, its booking ids and its cancellations (an injected failure).
- The weighbridge and the moisture meter at the farm gate.
- Settlement and the payout to the transporter. His payout figure is read from the simulated settlement and labelled simulated.
- The demo transporter, "Durga Goods Carriers" at Davangere, created by `POST /api/demo/session` when demo mode is on.
- Lots at other villages (`POST /api/demo/nearby-lots`, the "Lots at other villages" demo control, demo mode only): three invented demo farmers list onion 35 quintal near Harihara (harvest in 3 days, 4 acres), maize 60 quintal near Honnali (in 6 days, 5 acres) and tomato 12 quintal near Davangere (today, 1 acre), each with a yes to sharing and no dues, through the ordinary flow and bid round, so a buyer's nearby list shows its ordering. A farmer who still has a lot open is skipped, so a second press adds nothing. Their ids come from a sequence of their own, so with `BELE_DEMO_IDS` the sample lot keeps its id, bids and ranking whether the control is pressed before, during or not at all (tested).
- The demo machine owner, "Kaveri Harvesters (demo)", a combine harvester at Davangere free for the 30 days from its first call, created by the same demo session. Its rate (Rs 2,500 an acre) is invented for the demo; a registered owner posts his own.

## Evidence

- `tests/test_roles.py`: 21 tests, including a privacy canary that drives a lot with a distinctive lender, dues figure, farmer name, phone and price through accept, cancel, pickup and payout and finds none of them in any transporter response; the same for the buyer's won lots.
- `tests/test_market.py`: 25 tests over the buyer's nearby and where-to-sell screens (both truck bases), the village on won lots, the server's today, the lots-at-other-villages stage control and the price snapshot, including a privacy canary (village, farmer name, phone, lender, dues, trader quote, another buyer's bid, case id) over both responses.
- `tests/test_machines.py`: 20 tests, including every machine endpoint against every other key, the machine key refused everywhere else, who may book, the overlap rule, a privacy canary over the owner's responses and the farmer's list, the no-interference run, and restart.
- `eval/http_attacks.py`, counted on its own under `transporter`: see `evidence/README.md` for the file of record.
