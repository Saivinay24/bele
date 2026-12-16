# Every number we chose, and where it came from

First written against commit `4b3ee80` (8 Dec 2026). The table "Changed on 9 Dec 2026" below brings it to the current code. Code is referenced by file and function; line numbers were dropped because they move. Constants are in capitals as they appear in `src/bele/constants.py` unless another file is named.

## The final spec levels (16 Dec 2026): where their numbers live

Every number a level added lives in that level's own `params.py`, next to its source, its date, and the word
"assumed" when it is assumed (contract invariant 6). This file does not repeat them; the level documents list them in
a table with the source of each.

| Level | Numbers | Constants (count) | Lines marked assumed | Table with sources |
|---|---|---|---|---|
| L1 research | `src/bele/levels/research/params.py` | 16 | 5 | `docs/levels/RESEARCH.md`, "Parameters" |
| L2 seller agent | `src/bele/levels/seller/params.py` | 10 | 6 | `docs/levels/SELLER.md`, "Parameters" |
| L3 quality | `src/bele/levels/quality/params.py` | 19 | 7 | `docs/levels/QUALITY.md`, "Parameters and sources" |
| L4 buyers | `src/bele/levels/buyers/params.py` | 25 | 14 | `docs/levels/BUYERS.md`, "Parameters" |
| L4b escrow | `src/bele/levels/escrow/params.py` | 18 | 15 | `docs/levels/ESCROW.md`, "Parameters" (none could be cited to a published source) |
| L5 retention | `src/bele/levels/retention/params.py` | 22 | 6 | `docs/levels/RETENTION.md`, "Parameters and sources" |
| L6 business model | `docs/BUSINESS.md` (the repo's summary) and the project's `docs/BUSINESS_MODEL.md` | | | every rate with source and date; measured costs in `evidence/C-cost_*.json` |

Counts are of upper-case names assigned at the top level of each file, and of lines containing "assumed", read on
16 Dec 2026; they are a pointer, not a measure of quality. Engine numbers the levels read (loan to value, buyer fee,
storable crops, moisture base) stay in `src/bele/constants.py` and the step sections below.

## Changed on 9 Dec 2026 (after the jury review)

The step sections below were written on 8 Dec for the old flow. These values were added or changed on 9 Dec; where a step section disagrees with this table, this table is right. The 8 Dec text is also kept in `superseded/PARAMETERS_2026-12-08.md`.

| Value | Where it acts | Number | Provenance |
|---|---|---|---|
| MOISTURE_BASE_PCT | a bid is priced for moisture up to this (`constants.py`, read in `orchestrator._on_sell_arranging`) | maize 14% | **research**: the maximum in the Government of India uniform (FAQ) specification for maize; to re-check against the current notification |
| MOISTURE_CUT_PER_POINT | `price × (1 − cut × points above base)` on the slip | 1.5% a point | **assumed**: a placeholder to agree with buyers. What matters is that buyers see it before bidding |
| MOISTURE_REJECT_PCT | above this at pickup the lot is not loaded and the buyer is refunded | maize 18% | **assumed** |
| WEIGH_TOLERANCE_PCT | weighed more than this far below the declared quantity: not loaded, list again | 2% | **ours** |
| PAYMENT_CHASE_HOURS | now counted from the day the buyer promised to pay in, **before** any truck. After the last one his bid is dropped | 2, 24, 48 h | **ours** (same numbers, new meaning) |
| OTP_TTL_MINUTES, OTP_MAX_TRIES | one-time code to bind a key to a mobile number | 10 min, 5 tries | **ours** |
| TIED_SALE_DISCOUNT | the simulated lender's opening quote when the farmer did not say what he was quoted | 7% | **assumed, simulation only** (was tagged research; it is not evidence of anything) |
| Bag size when unsaid | no longer assumed. Bags with no weight are asked back (`voice/gemini.py` `plausibility`). If he still confirms without one, 100 kg is used | | **ours** |
| Months outstanding when unsaid | no longer assumed at 90 days. The field is left empty and must be filled before he can go on (`api/app.py` voice route, `Phone.tsx`) | | **ours** |
| DEFAULT_TRADER_RATE_PA | still used when he does not say the rate, and now said aloud: "You did not say the interest, so I used 2 rupees per hundred per month" | 24% a year | **research** (lower end of 24 to 36%) |
| Spoilage while waiting | new term in take-home: `spoilage_per_day × days until the buyer pays in × price` (`domain/ranking.py`). The crop stays on the farm until the money is in | per crop | uses the existing crop table |
| HOME_TRACTOR_RS_PER_QTL | replay variant only: cost of a tractor trip to the home mandi (`eval/replay_where_when.py`) | ₹25 a quintal | **assumed**: the reviewer's figure, not sourced |
| Approval gates | six, was five: `tell_trader` added (`domain/approvals.py`) | | **ours** |
| Operator signature on a loan | a witness signature that must come after the farmer's own yes; not a guarantee | | **ours** |
| Simulated lender behaviour | disputes the figure by +15 to +40% when that failure is injected; refuses a receipt when that failure is injected (`adapters/simulated.py`) | | **sim** |
| Simulated weighbridge | exact weight and base moisture unless a failure is injected: 0.5 to 1.5% short, or 1 to 3 points wet | | **sim** |
| Simulated buyer's gate claim | claims a 7.5% cut when that failure is injected; never applied | | **sim** |

## The count

| Area | Named values | File |
|---|---|---|
| Money and credit | 7 | `constants.py` |
| Transport | 4 | `constants.py` |
| Crop profiles (6 crops × storable flag + 3 rates) | 6 rows, 24 values | `constants.py` |
| Auction, agent and input bounds | 13 | `constants.py` |
| The wait rule | 3 | `constants.py` |
| Voice plausibility (and typed listing bounds) | 2 | `constants.py` |
| **Total in constants.py** | **29 named + the crop table** | |
| Geography | 2 + 7 mandi coordinates | `geo.py` |
| Approval policy | 1 (which gate needs a co-sign) | `domain/approvals.py` |
| Forecast service and model | 4 | `forecast/service.py`, `forecast/model.py` |
| Backtest protocol | 6 | `eval/forecast_backtest.py` |
| Data cleaning | 3 | `forecast/data.py` |
| Replay protocol | 3 | `eval/replay_where_when.py` |
| Inline numbers in the agent | 2 (radius doubling, step cap) | `agent/orchestrator.py` |
| Simulated world (buyers, trader, lender) | 13 buyers × 6 fields + 8 behaviour numbers; illustrative prices for 5 crops | `adapters/simulated.py`, `wiring.py` |
| Voice client | 6 | `voice/gemini.py` |
| Buyer market screens and acres (added 16 Dec 2026, not in the total above) | 5 named + 11 yard coordinates | `constants.py`, `market.py` |

Honest summary: **29 named product constants plus a 6-row crop table** decide every rupee. None is dead (the two unused ones, `FORECAST_HORIZON_DAYS` and `INTERVAL_ALPHA`, were removed). The trader's simulated quote and the lender's rate, which sat inline, now read from `constants.py`; two loop-shaping numbers stay inline and are listed below.

## Provenance tags

| Tag | Meaning |
|---|---|
| **brief** | Taken from the PS 6.1 text |
| **research** | From a cited source in `../research/DEEP_6_1.md` (the `constants.py` docstring says `bele-research/research/*.md`; the files actually live in `../research/`) |
| **ours** | A product choice we can defend in one sentence, not measured |
| **assumed** | A placeholder; a field visit should replace it |
| **harness-tuned** | Chosen by a sweep on the 2012 to 2014 calibration years, never on the held-out 2015 to 2017 years |
| **sim** | Only shapes the simulated world; never touches a real decision |

## Step by step

### Step 1. Hear (voice note to draft lot)

**2 named values + 6 client values. Computes:** quantity in quintal from what was said, and whether each field is trustworthy.

| Value | Formula it lives in | Number | Provenance |
|---|---|---|---|
| LOT_QTL_MIN | flag if `qty < 2` (`voice/gemini.py`) | 2 qtl | **assumed**: below about 2 qtl a farmer sells at the village shop (comment, `constants.py`) |
| LOT_QTL_MAX | flag if `qty > 500` | 500 qtl | **assumed**: about 7 full trucks, beyond a holding under 2 ha. Added **after** voice case 7 (HONEST_LOG 11), so the rescore that shows it working is not an independent test |
| Bag size when unsaid | `qty = bags × (bag_kg or 100) / 100` (`voice/gemini.py`) | 100 kg | **ours** (a common maize bag is 100 kg; 50 kg bags exist, see S22) |
| Tonne | `qty = tonnes × 10` | 10 | unit fact |
| "₹2 per 100 per month" | `= 24% a year` (prompt, `voice/gemini.py`) | 12 × | unit fact, how farmers state rates |
| Model order | Gemini 3.8 Flash, then 2.5 Flash (`voice/gemini.py`) | | **ours** |
| Retries | 3 tries per model on 429/500/503, sleep 1.5 s × attempt () | | **ours** |
| Temperature | 0 () | 0 | **ours**: same audio, same parse |
| TTS output | 24 kHz mono 16-bit if raw PCM comes back () | | model output format |

**How it helps:** a field that the farmer did not actually say, or a lot size no single farmer brings, is read back to him instead of being acted on. Known hole: a plausible mishearing (20 heard as 25) passes both checks (S22). Typed listings are held to the same 2 to 500 qtl at the API door (422, S34).

### Step 2. Consent

**1 value. Computes:** whether a yes is still valid.

| Value | Formula | Number | Provenance |
|---|---|---|---|
| APPROVAL_TTL_MINUTES | valid if `0 <= now - yes_time <= 60 min` and bound to case, gate, exact amount, unused (`domain/approvals.py`) | 60 | **ours**: one market session; after that prices and options may have moved |
| NEEDS_OPERATOR_COSIGN | `{STORE_AND_PLEDGE}` (`domain/approvals.py`) | 1 gate | **ours**: a loan is a legal commitment he may not read |

**How it helps:** a yes cannot be replayed, moved to another lot, reused for a different amount, or used after an hour (S19, S33; 451/451 in the harness). Who may give it is checked first: signed role keys, 43/43 HTTP attacks held.

### Step 3. Sealed bid round

**4 named + 2 inline. Computes:** who is invited and when the round closes.

| Value | Formula | Number | Provenance |
|---|---|---|---|
| INVITE_RADIUS_KM | `radius = 60 × 2^(round-1)` (`agent/orchestrator.py`) | 60 km | **ours** |
| Doubling, max rounds | widen once if too few bids, then stop () | ×2, 2 rounds | **ours** (inline, not in constants) |
| BID_ROUND_MINUTES | `closes_at = now + 240 min` () | 240 | **ours**: same-day answer |
| MIN_BIDS_TO_RANK | rank only if `bids >= 2` () | 2 | **ours**: one bid is not a market |
| ROAD_FACTOR | `road_km = haversine × 1.3` (`geo.py`) | 1.3 | **assumed**: common rural detour factor; no routing API |
| BID_VALID_HOURS | offers older than this are not shown; buyers are asked again (`_offers_expired`) | 48 h | **ours**: two market days |
| BID_PRICE_BAND | a bid outside `0.6 × to 1.5 ×` the reference price is refused (API) | 0.6 to 1.5 | **ours**: wide enough for grade differences, narrow enough to stop a ₹99,999 bid |
| BUYER_KINDS | trader, fpo, processor, bulk | 4 | **ours** |
| One live bid per buyer per lot | a newer bid replaces the older one (case fold) | 1 | **ours** |
| FARM_TO_LOCAL_MANDI_KM | `farm_to_mandi = 15 + road_km(home, target)` (`geo.py`); the same leg is the harvest machine's distance to the farm, `farm_to_mandi_km(home mandi, machine base mandi)`, so a machine at the lot's own mandi is 15 km, not 0 (`api/machines.py`, the farmer's list, the owner's bookings and the ordering) | 15 km | **assumed**: farmer lives 10 to 20 km from his mandi |

**How it helps:** enough buyers to make a market, fast enough for a cash-hungry farmer.

### Step 4. Take-home ranking

**8 named values. Computes**, per quintal (`domain/ranking.py`):

```
take_home = price
          - transport            trips × max(TRUCK_MIN_FARE, km × TRUCK_COST_PER_KM) / load   (0 if buyer collects)
          - commission           COMMISSION_PCT_FARMER × price
          - weighment            WEIGHMENT_LOSS_PCT × price
          - waiting for payment  price × INFORMAL_RATE_PA × payment_delay_days / 365
          - spoilage on road     spoilage_per_day_ambient × (km / KM_PER_TRANSIT_DAY) × price
trips = ceil(load / TRUCK_CAPACITY_QTL)
```

| Value | Number | Provenance |
|---|---|---|
| TRUCK_COST_PER_KM | ₹32/km | **assumed**: "Karnataka 2026 hire rates ₹28 to 38/km" in the comment, no source file |
| TRUCK_MIN_FARE | ₹1,500 | **assumed**. Any trip under 46.9 km costs this, so for a 20 qtl lot the home-mandi truck is ₹75/qtl (seen in S03) |
| TRUCK_CAPACITY_QTL | 70 qtl | **assumed**: a 7 t light truck |
| COMMISSION_PCT_FARMER | 0 | **ours**: Karnataka APMC puts grain commission on the buyer; bids are quoted net of it |
| WEIGHMENT_LOSS_PCT | 1% | **assumed** |
| INFORMAL_RATE_PA | 36% a year | **research**: modal informal rate for small and marginal farmers, RBI study on NSSO 70th round (`DEEP_6_1.md:43`) |
| KM_PER_TRANSIT_DAY | 300 km | **ours** |
| spoilage_per_day_ambient | maize 0.05%, ragi and tur 0.03%, potato 0.4%, onion 0.5%, tomato 6% | **research/assumed** (comment, `constants.py`; no per-number source) |

Worked numbers: ₹1,675 bid, 15 km, 20 qtl, paid same day: truck ₹75 + weighment ₹16.75 + spoilage ₹0.04 = take-home ₹1,583.21 (S03 ranking row). A 7-day payer on ₹1,600 costs ₹11.05/qtl in waiting.

**How it helps:** a far buyer's higher price can lose to a near buyer (`test_far_higher_price_can_lose_to_near_lower_price`), which is what the farmer actually experiences.

### Step 5. Match or release

**2 named + 1 inline. Computes:** trader's last look and the settlement split.

| Value | Formula | Number | Provenance |
|---|---|---|---|
| MATCH_WINDOW_MINUTES | `closes_at = now + 120 min` (`agent/orchestrator.py`) | 120 | **research**: "say 2 hours" (`DEEP_6_1.md:84`). The simulated trader answers at once, so the window only matters if he never answers |
| Match price | the price, delivered at the home mandi, that leaves the farmer at least the best bid's take-home (`_match_price`) | computed | **ours**: the last look is on take-home, not a copied headline price |
| TIED_SALE_DISCOUNT | trader's own quote = `reserve or (1 - 0.07) × best price` | 7% | **sim**. Not measured; `docs/superseded/GAPS.md` says to record the real quote in a pilot |
| MAX_DUES_RUPEES, MAX_TRADER_RATE_PA | listing refused above ₹10 lakh dues or 60% a year | | **ours**: input bounds, not prices |
| DEFAULT_TRADER_RATE_PA | used when the farmer states no rate (`agent/orchestrator.py`) | 24% | **research**: lower end of 24 to 36% commission-agent rates (`DEEP_6_1.md:44`) |
| Interest | `principal × rate × days // 360`, then rounded **down** to a whole rupee (`domain/settlement.py`) | | **ours**: simple interest, in the farmer's favour, so slip lines add up (HONEST_LOG 15) |
| Order | trader (or bank), then truck, then farmer (`domain/settlement.py`) | | **ours**, from the brief's "debt tie" |

**How it helps:** the trader is made whole to the paisa; the farmer gets the market price instead of the debtor's price. Property-tested on 400 random cases.

### Step 6. Sell now or store (the wait rule)

**3 named values. Computes** (`domain/decision.py`), for each horizon h in {28, 56} days:

```
months      = h / 30
stored_net  = price × (1 - shrink_per_month × months)
            - sale_cost                                  # today's price - today's take-home
            - storage_cost_per_qtl_month × months
            - WAREHOUSE_LOAN_TO_VALUE × best_now × WAREHOUSE_LOAN_RATE_PA × h / 365
STORE   if  stored_net(low end) - best_now >= MIN_STORE_GAIN_PER_QTL   # best_now = today's take-home   (best horizon by low end)
SPLIT   only if ALLOW_SPLIT (it is not)
else SELL_NOW
```

| Value | Number | Provenance |
|---|---|---|
| MIN_STORE_GAIN_PER_QTL | ₹50/qtl | **ours, not tuned.** With like-for-like costs the calibration sweep (`R-where-when_maize_20261208-2131.json`, `policy_sweep_on_calibration_2012_2014`) scores every margin from ₹0 to ₹200 the same, ₹0.0, because no margin ever says wait on 2012 to 2014. ₹50 is a stated prudence margin (about 3% of the price), not a value the data chose |
| ALLOW_SPLIT | False | **harness-tuned**: every split policy lost money on calibration (₹-5.01 to ₹-0.12/qtl). HONEST_LOG 3 |
| SPLIT_MIN_FRACTION | 25% | **ours**. Dormant while ALLOW_SPLIT is False |
| WAREHOUSE_LOAN_RATE_PA | 12.5% | **research**: Arya 12.5 to 12.8%, company-sourced (`DEEP_6_1.md:44`). The simulated lender reads the same constant |
| WAREHOUSE_LOAN_TO_VALUE | 70% | **assumed**: banks lend 60 to 75% against eNWRs |
| storage_cost_per_qtl_month | maize, ragi, tur ₹10; onion ₹20; potato ₹35 (cold); tomato 0 | **assumed** |
| shrink_per_month_stored | maize 0.5%, onion 2%, potato 1.5%, ragi and tur 0.3%, tomato 100% | **research/assumed** ("1 to 2%/month is the usual planning figure" for onion) |
| storable | False only for tomato | **ours** |
| Horizons used live | 4 and 8 weeks (`forecast/service.py`) | | **ours** |

The rule compares like with like: `best_now` is today's take-home after truck and weighment, and the future range now has the same per-quintal selling cost (today's price minus today's take-home) taken off before storage, shrink and interest (`recommend(..., sale_cost_per_qtl)`). Before 8 Dec it did not, and that gap made 6 held-out waits look right (HONEST_LOG 18, S35).

Known small mismatch: the rule charges interest on 70% of today's take-home; the actual loan is 70% of today's headline price. A few rupees per quintal, in the direction of not waiting.

**How it helps:** on held-out 2015 to 2017 Bele never said wait (0 of 427), and always storing 8 weeks would have lost ₹18.1/qtl. The value is in stopping a costly store, not in finding a good one.

### Step 7. Store and borrow

**Uses Step 6's loan values. Computes:** `loan = floor(0.70 × best headline price × qty)` in whole rupees (`agent/orchestrator.py`); trader gets `min(dues, loan)` first, the farmer the rest (). Later sale: the bank is repaid `loan × (1 + 12.5% × days / 365)` first ().

Dues above the loan are carried: said aloud at the loan, and paid from the later sale after the bank, before the farmer (S07).

### Step 8. Truck, payment, recovery

| Value | Formula | Number | Provenance |
|---|---|---|---|
| MAX_RECOVERY_ATTEMPTS | stop if `recovery events >= 3` (`agent/orchestrator.py`) | 3 | **ours**. Counts every recovery kind together (buyer, truck, loan, late payment) |
| PAYMENT_CHASE_HOURS | payment checked at pickup, then at 2, 24 and 48 h after pickup; a reminder each time it is missing; then the Cafe (`_on_settling`) | (2, 24, 48) | **ours** (S16) |
| PICKUP_LEAD_HOURS | the truck collects at the next loading slot, so later lots to the same mandi can join; joined lots are re-split by weight (`_book_truck`) | 6 h | **ours**: one loading slot per morning or afternoon |
| Pooling | first-fit-decreasing per (village cluster, destination), cost split by weight (`domain/pooling.py`) | uses TRUCK_CAPACITY_QTL | **ours** |
| TRANSPORT_JOB_BLOCK_HOURS | a registered transporter's accepted job blocks his truck for `[pickup_at, pickup_at + 4 h)`; accepting a job whose block overlaps one he holds is refused (`domain/schedule.py`). One fixed block per job, not a travel-time estimate; overlap check only (added 16 Dec 2026) | 4 h | **assumed** |
| HARVEST_DAY_START_HOUR | a harvest machine booked for a day starts its fixed block at this hour (`api/machines.py`, `day_block`) | 07:00 | **assumed** (added 16 Dec 2026) |
| HARVEST_JOB_BLOCK_HOURS | an accepted harvest booking blocks the machine for `[date 07:00, + 10 h)`, one block per booking day; the owner cannot accept a booking that overlaps one he has accepted, and a request for a day he has accepted is refused (`domain/schedule.py`, the transporter's check). Not a work-time estimate; overlap check only. The hire shown is the owner's posted rate x acres, an estimate, paid to him outside the settlement slip (added 16 Dec 2026) | 10 h | **assumed** |
| Transporter radius | a job is on a registered transporter's board when every lot's home mandi is within this road distance of his base mandi, and the load fits his capacity (`api/transport.py`) | INVITE_RADIUS_KM, 60 km | **ours**: the same ring buyers are invited from |
| run() step cap | at most 50 moves per call (`agent/orchestrator.py`) | 50 | **ours**, a loop guard |

### Step 8b. Where he can sell, and lots near a buyer (added 16 Dec 2026)

Read-only buyer screens (`api/market.py`, `market.py`). Every figure below is an estimate and is labelled `estimate: true` in the JSON.

| Value | Formula | Number | Provenance |
|---|---|---|---|
| LOT_ACRES_MAX | acres on a listing, typed only (never heard from the voice note): above 0, at most this | 500 | **ours** |
| Distance to a buyer or a yard | `FARM_TO_LOCAL_MANDI_KM + great-circle(home mandi, yard town centre) x ROAD_FACTOR`, rounded to 0.1 km; for a cluster yard this is `geo.farm_to_mandi_km`, the distance a bid is ranked on | 15 km + 1.3 x | **assumed** (both already in `geo.py`) |
| Freight per quintal | `domain/ranking.transport_per_qtl(distance, lot quantity)` for the distance as shown, rounded to the paisa | TRUCK_* above | **assumed**, the same truck model the ranking uses |
| Where-to-sell basis | `pickup_by_buyer=true` or no truck parameter: `farm_gate_own_vehicle`, the distance and freight above (farm to yard). `pickup_by_buyer=false`: `delivered_at_<mandi>`, his price is at his delivery mandi (default his registered mandi), freight 0 there, and to any other yard `transport_per_qtl(great-circle(delivery mandi, yard) x ROAD_FACTOR, lot quantity)`, no farm leg (the farm leg of a delivered bid is paid out of the sale) | | arithmetic on the values above |
| Net at market | `modal_price_per_qtl - freight_per_qtl`, rounded to the paisa | | arithmetic |
| Estimated margin | per quintal `net_at_market - his price` (paisa); for the lot `round(margin per quintal x lot quintals)` (whole rupees). Before Bele's buyer fee, loading and any yard charges (a Karnataka yard's commission is paid by the yard's buyer) | | arithmetic |
| Market price | the yard's arrivals-weighted weekly modal price, its last week in the Agmarknet data (`forecast/data.market_series`, the same figure the simulated buyers anchor on), committed in `data/market_snapshot_maize.json` by `scripts/build_market_snapshot.py`. Snapshot week: week of 25 Jun 2017. No snapshot for a crop means no markets: an illustrative price is never shown here | real | **real data** |
| MARKET_WINDOW_DAYS | a yard is kept only if it reported a price within this many days of the data's last date (22 Jun 2017) | 28 | **ours** |
| MARKET_BIG_YARDS_TOP | besides the 7 cluster yards and 8 named yards (Bangalore, Hubli, Gadag, Haveri, Ranebennur, Chitradurga, Bellary, Mysore), the snapshot takes this many non-cluster Karnataka yards with the most arrivals in the last 52 weeks (computed: Ranebennur, Hanagal, Haveri, Hirekerur, Kottur) | 5 | **ours** |
| MARKET_ARRIVALS_DAYS | window for the arrivals sum | 364 | **ours** |
| MARKET_BIG_MIN_ARRIVALS_T | a yard is `big` when its maize arrivals in the last 52 weeks of the data reach this. Bangalore (10,630 t) is not big by this rule | 20,000 t | **ours** |
| Yard coordinates | town centres from each town's English Wikipedia page-top coordinates (read 16 Dec 2026), rounded to 3 decimals; never a yard address (`market.YARD_COORDS`) | 11 towns | **public** |

### Step 9. Forecast (Chronos-2 and calibration)

| Value | Where | Number | Provenance |
|---|---|---|---|
| Model | `forecast/model.py` | amazon/chronos-2, zero-shot | **ours** (research picked it; no training on our data) |
| Quantiles | `forecast/model.py` | 0.1, 0.5, 0.9 | **brief**: an 80% range |
| Context | last 156 weeks (`forecast/service.py`; `eval/forecast_backtest.py`) | 3 years | **ours** |
| Backtest horizons | `eval/forecast_backtest.py` | 1, 2, 4, 8 weeks | **ours**, pre-registered |
| Alpha | `eval/forecast_backtest.py` | 0.20 | **brief** (80% range) |
| Calibration years / test years | | origins 2012 to 2014 / 2015 to June 2017 | **ours**, pre-registered |
| Origin step, minimum history | | every 2 weeks, 52 non-missing weeks | **ours** |
| Calibration widening q_hat (fraction of the middle) | fitted (`forecast/model.py`) | 0.58% / 0.47% / 0.84% / 1.68% at 1 / 2 / 4 / 8 weeks, from 649 calibration origins | **fitted** on 2012 to 2014 only (`R-forecast_maize_20261208-0951.json`) |
| Seasonal-naive baseline | `forecast/model.py` | season 52 weeks, level from last 4 weeks | **ours** |
| Gap fill | `forecast/data.py` | forward-fill up to 3 weeks | **ours** |
| Bad-row filter | `forecast/data.py` | modal between 0.5 × min and 2 × max | **ours** |
| Arrivals weight floor | `forecast/data.py` | 0.01 t | **ours** |

Result of record: coverage 84.7 / 82.0 / 81.1 / 82.9% held out (raw 79.6 / 78.3 / 76.7 / 76.5%), 549 test origins per horizon over 9 Karnataka maize markets.

### Step 10. Measurement protocols (not product behaviour)

| Value | Where | Number | Note |
|---|---|---|---|
| Replay lot size | `eval/replay_where_when.py` | 20 qtl | Same as BUSINESS.md |
| Weeks counted | | at least 3 cluster mandis reporting | 910 farmer-weeks |
| Markets in the where/when replay | `geo.MANDIS` | **7** Davangere-cluster mandis | The forecast backtest uses 9 Karnataka markets; the replay uses these 7 |
| Policy grid | | margins 0, 50, 100, 150, 200 × split yes/no | 10 policies |
| Harness | `eval/agent_harness.py` | 40 lots per seed, failure probability 0.25 each, time advanced 6 h at a time through pickup and payment, 70% of lots with dues of ₹5,000 to 60,000 at 24, 30, 36% or unstated, 45 to 150 days | **sim** |

### Simulated world (labelled, never a result)

| Value | Where | Number |
|---|---|---|
| 13 buyers: mandi, payment delay 0 to 14 days, own truck or not, appetite 150 to 1,000 qtl, price spread 2 to 6%, crops they buy (3 vegetable buyers added 8 Dec) | `adapters/simulated.py` | **sim** |
| Chance a buyer skips a round | | 25% |
| Pickup buyers price their truck in; slow payers add a little | | −2%; +0.2% per day of delay |
| Bid rounding | | to ₹5 |
| Buyer invited only if appetite ≥ half the lot | | 50% |
| Trader match chance | | 50%, or 30% when the best bid is 5% or more above his quote. With the default quote 7% under the best bid the gap is 7.5%, so in practice 30% unless the farmer stated a reserve |
| Illustrative prices | `wiring.py` (`ILLUSTRATIVE_PRICES`) | maize ₹1,520 to ₹1,610 when data is missing; onion ₹1,200, potato ₹1,500, ragi ₹1,900, tur ₹5,450, tomato ₹800, spread across mandis like maize; labelled "illustrative" on every bid |

## What was never tuned

Every truck, weighment, storage and shrink number is a placeholder that a field visit should replace. Nothing in Steps 1 to 8 was swept except the wait margin and the split switch; the split switch was decided by the sweep (every split lost money) and the margin was not (every margin ties). We say "hand-chosen, not swept" for the rest.
