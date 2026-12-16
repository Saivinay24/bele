# L5 Time and retention

Package `src/bele/levels/retention/`, mounted by `bele.levels.mount_levels`. `api/app.py`, `settle()` and the case state
machine are not edited. Nothing in this level opens a round, moves money or changes a case's state.

## What it does

| Part | What the farmer gets | How |
|---|---|---|
| **Standing crops and the agenda** (F11) | He enters a crop before harvest (crop, acres, expected harvest date, home mandi). The agenda shows each crop and lot with its phase (`growing`, `pre_harvest`, `selling`, `stored`, `done`), the next action and its alerts. | Alerts are written on clock ticks: weekly while growing; daily in the 14 days before harvest (the price near him, the forecast range for harvest week, how many buyers need the crop); daily while a lot is stored (the existing sell-or-store rule, `domain/decision.recommend`). Ticks are caught up when the agenda is read, or for every farmer on `POST /api/retention/tick` after the stage clock moves. One alert per item per day, at most 14 written on a catch-up, the rest counted. |
| **An alert never acts** | An alert tells him. It never opens a round, moves money or changes state. | It writes one row in `retention_alerts` and nothing else. Tests and the attack script compare every case file before and after (40 days of ticks: no event). |
| **Split plan** | Sell part now, store the rest, as figures: quintals each way, rupees now, the stored part's net range, the 70% loan now. | `recommend(..., allow_split=True)` and `store_value` from the existing rule. The sale itself still runs with `ALLOW_SPLIT = False`, and the response shows both. **One-tap split is not built**: to act he lists part of the lot and stores the rest as two lots. |
| **Sales statement for credit** | Income by season (agricultural year July to June, kharif half and rabi half) for himself, or for a bank holding the passbook key he shared. | Sums of the existing passbook entries (`records.passbook`). Buyer names and case ids are left out. |
| **Floor guarantee calculator** (F7) | A quote: 90% of the 30-day average modal price, on at most 50 quintals, carried out as a warehouse receipt plus a 70% loan. | Refused with a reason when the crop does not keep (`NOT_STORABLE`), he has no sale on Bele (`NO_SALE_ON_APP`), his last finished lot was not a closed sale (`LAST_SALE_NOT_CLOSED`), or there is no price history (`NO_PRICE_HISTORY`). Every response is `plan: true`, `no_money_moves: true`, `bele_buys: false`. Who pays the gap if the price ends below the floor is not decided. |
| **Crop advisor** (F8) | A question by text, photo or voice. An answer from official guides with the source and date, a confidence, and the line that it is not a diagnosis. Otherwise the Kisan Call Centre number. | Retrieval by code over `data/advisor/corpus.json` (26 passages, 7 official sources). Below the threshold, or a photo or voice note with no key, it escalates to KCC. A code filter blocks any answer naming a pesticide on the PPQS banned list. **Only for farmers who sell on Bele**: a registered farmer with at least one lot shared with buyers on Bele, or a sale closed on Bele (`ADVISOR_FOR_SELLERS` otherwise). |
| **Gains** | What each party gains, public. | Built from the engine's rules (`bele.constants`) and the numbers of record, each read from its evidence file at request time. No new number: a missing file shows null with "evidence file not found". |

## AI versus rules

| Decision | Who decides | Notes |
|---|---|---|
| Phase, next action, when an alert is due | Rules (`agenda.py`) | Dates and case state only. |
| Sell, store or split, and every figure | Rules (`domain/decision.py`) | Same rule as the sale. The model never decides money. |
| Season totals | Rules (`statement.py`) | Sums of passbook entries. |
| Guarantee eligibility, floor, cap, loan | Rules (`guarantee.py`, params) | `plan: true`. |
| Which passages answer a question, the confidence | Rules (`advisor.py`, idf score with a threshold) | The model's opinion of its own answer is never used. |
| Whether a pesticide may be named | Rules (`banned.json`, whole-token match, aliases) | Applied to the passages and to the model's wording. |
| Search terms from a photo, a voice note or a question not in English | Model, live mode only (`advisor_terms`) | The terms go to the same retrieval and threshold. Without a key: escalate to KCC. |
| The wording of an answer | Model, live mode only (`advisor_word`) | Used only if it cites only passages it was given and names no active ingredient the passages do not name, and no banned one. Otherwise the passages are returned as stored, labelled `passages_as_stored`. |
| Gains figures | Rules and evidence files | No model. |

## Endpoints

| Method and path | Who | Never returns |
|---|---|---|
| `POST /api/farmer/crops` | Farmer (person key, or a key of one of his lots) | Another farmer's crops. |
| `GET /api/farmer/agenda` | Farmer | Another farmer's crops or lots, a bid, a buyer's name. |
| `POST /api/retention/tick` | Cafe operator key, or the demo key in demo mode | Whose alerts: counts only (`today`, `farmers`, `alerts_written`, `acts: false`). |
| `GET /api/farmer/split` | Farmer; `case_id` must be his own lot (404 otherwise) | An instruction that acts. |
| `GET /api/passbook/statement` | Farmer, or a bank with his shared passbook key | A case id or buyer name to anyone; another farmer's sales. |
| `GET /api/guarantee/quote` | Farmer | A commitment: every field is under `plan: true`. |
| `POST /api/advisor/ask` | Farmer who sells on Bele | A banned pesticide; model wording not grounded in the cited passages; a diagnosis. |
| `GET /api/gains` | Public | Any farmer, case, phone or name. |

Wrong role: 403. No key or a forged key: 401. The privacy matrix in `eval/http_attacks.py` reads the level's `GETS`
and `GET_QUERY` and calls each GET with every role.

## Parameters and sources

All in `src/bele/levels/retention/params.py`. Engine numbers (loan to value 0.70, loan rate, store gain, split
fraction, storable crops and rent, buyer fee) are read from `bele.constants`, not repeated.

| Name | Value | Source |
|---|---|---|
| `PREHARVEST_DAYS` | 14 | Final spec L5: daily in the two weeks before harvest |
| `GROWING_TICK_DAYS` | 7 | Final spec: weekly while growing |
| `DAILY_TICK_DAYS` | 1 | Final spec: daily before harvest and while stored |
| `ALERT_CATCHUP_MAX` | 14 | Ours: bound on rows written after a clock jump |
| `ALERTS_SHOWN` | 10 | Ours |
| `HARVEST_HORIZON_MAX_DAYS`, `HARVEST_PAST_MAX_DAYS` | 120, 30 | Ours: maize is a 90 to 120 day crop |
| `ACRES_MAX` | 500 | Same bound as a listing |
| `GUARANTEE_FLOOR_SHARE` | 0.90 | Final spec L5 |
| `GUARANTEE_WINDOW_DAYS` | 30 | Final spec L5 |
| `GUARANTEE_MIN_DAYS_WITH_PRICE` | 8 | Ours |
| `GUARANTEE_CAP_QTL` | 50 | **Assumed**: about the maize from a 2 ha holding; not from any scheme. A pilot and its funder set the real cap. |
| `AGRI_YEAR_START_MONTH` | 7 | Agricultural year July to June (Ministry of Agriculture crop statistics) |
| `ADVISOR_MIN_SCORE`, `ADVISOR_MIN_TERMS` | 0.34, 2 | Ours; tests hold examples on both sides |
| `ADVISOR_HIGH_SCORE`, `ADVISOR_TOP_K` | 0.60, 3 | Ours |
| `CAFE_SHARE_OF_BUYER_FEE` | 0.40 | **Assumed**, docs/BUSINESS.md |
| `LOAN_SOURCING_FEE` | 0.005 | **Assumed**, docs/BUSINESS.md |

### Prices

From `bele.levels.research` when that level is mounted (its `price_obs` table is read; its code is not imported).
Otherwise: today's price from the committed Agmarknet snapshot (`data/market_snapshot_maize.json`, week of 25 Jun
2017, labelled "not today's price"), and the 30-day average from the Agmarknet daily history in `data/raw/maize`
(last Davangere date 2017-06-22). Every response says which source was used and the date of the data.

### Advisor corpus (`data/advisor/`, 32 KB, fetched 2026-12-16)

| Source | URL |
|---|---|
| NIPHM, IPM package for maize (2014) | https://www.niphm.gov.in/IPMPackages/Maize.pdf |
| DPPQS, fall armyworm advisory (2022) | https://ppqs.gov.in/sites/default/files/faw_advisory0001.pdf |
| DPPQS, fall armyworm advisory (2024) | https://ppqs.gov.in/sites/default/files/faw_advisory.pdf |
| UAS Bangalore, technologies developed 2000 to 2025 | https://www.uasbangalore.edu.in/wp-content/uploads/2026/05/technologies-developed-2000-2025.pdf |
| ICAR-NBAIR, KVK Davangere meet (2019) | https://nbair.res.in/sites/default/files/2019-09/Davangere-meet.pdf |
| DPPQS, pesticides banned, refused, withdrawn and restricted (as on 31.10.2026) | ppqs.gov.in, listed in `banned.json` |
| mKisan, about the Kisan Call Centre | https://mkisan.gov.in/Home/AboutKCC |

Kisan Call Centre: **1800-180-1551**, verified on the mKisan page on 2026-12-16 (6 am to 10 pm, all days). Not
reached: the ICAR-IIMR site (DNS failure). Not found online: the full UAS package of practices chapter for maize, and a
current KVK Davanagere advisory. No passage names a banned pesticide (tested).

## What is simulated

- Prices are 2017 Agmarknet data in fallback mode, labelled with their date. Buyers in "who needs the crop" are the
  simulated buyers.
- The stage clock: `POST /api/demo/advance` moves time; `POST /api/retention/tick` writes the alerts due.
- The advisor without a key is `mode: fallback`: passages as stored, labelled. With a key, live wording, labelled.
  Tests use a fake model; no test needs a key or the network.
- Alerts are written to the agenda, not sent by SMS or voice.

## What is not built

- One-tap split (the plan shows figures only).
- Any guarantee that pays: no fund, no buying, no money moves. Who pays the gap is not decided; the cap is assumed.
- A diagnosis from a photo: a photo is read only for search terms in live mode, and every answer says it is not a
  diagnosis.
- Alerts pushed to the phone (SMS, call or notification).
- Crops other than the ones in `constants.CROPS`; the corpus covers maize only.

## Evidence

- `tests/test_retention.py`: 33 tests.
- `uv run python eval/attacks_retention.py`: writes `evidence/H-retention_<stamp>.json` and prints held/total.
