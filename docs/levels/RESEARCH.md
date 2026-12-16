# L1 Research: the shared price research engine

Package `src/bele/levels/research/`. Branch `l1-research`. Checked and written 16 Dec 2026.

## What it does

Once a day, for each crop and each of 18 mandis, Bele asks every price source it has, folds the answers into one row
per mandi with its date and source, and fills a mandi that did not report with a flagged estimate. One store on the
app's own database serves every user: a farmer, a buyer, a transporter and the Cafe all read the same rows.

The 18 mandis are the yards of the where-to-sell snapshot: the 7 Davangere cluster mandis (`geo.MANDIS`) and 11 other
Karnataka maize yards (`market.YARD_COORDS`).

"Today" in the prototype is the date of the cached real snapshot, 22 Jun 2017 (decision F10). Every answer that
carries a price prints `as_of`, the server's `today`, `age_days`, and a label: "real cached snapshot of Agmarknet
prices, not today's market".

## AI or rules

| Part | Who decides | Note |
|---|---|---|
| Asking each source for the day | rules | fixed list of adapters |
| Folding variety rows into one daily figure | rules | modal weighted by arrivals, the `forecast.data.market_series` daily step |
| Filling a gap | rules | own last real price within 7 days, else same-day neighbours weighted 1/km, else no row |
| The weekly figure beside each row | rules | the where-to-sell rule: mean of the yard's real days in its latest Monday to Sunday week |
| Any language model call | none | the level never calls the model; `llm_tokens` is 0 on every run and a test checks the meter |

The final spec lists "daily price research across sources, filling gaps flagged as estimates" under AI. In this build
the gap filling is a stated rule, not a model. That is on purpose: an estimated price is a money figure, and the model
never decides money.

## Store

| Table | Columns |
|---|---|
| `price_obs` | crop, market, district, obs_date, modal, min, max, arrivals_t, source, source_url, fetched_at, estimate, method. One row per crop, market and day (UNIQUE). `CHECK (estimate IN (0,1))`, `CHECK (length(method) > 0)`: the table itself refuses an estimate with no method |
| `research_runs` | day, crop, started_at, seconds, http_calls, bytes (network), disk_bytes, rows_real, rows_estimated, rows_missing, llm_tokens, sources (each source's status, rows, calls, bytes) |

Idempotent: a crop already run for a day is not fetched again (`already_run: true`). A real row is never replaced. An
estimate is replaced only by a real report for the same day. An estimate is never built from another estimate.

## Gap filling (every estimate says `estimate: true` and its method)

1. `own_last_real(<date>, <n> days before)`: the mandi's own last real modal price, if at most 7 days old.
2. `neighbours_idw(1/km, same day: <yard> <km>, ...)`: at least 2 other yards that reported the same day within 150 km
   of estimated road distance, weighted 1/km.
3. Otherwise no row. The mandi counts as `rows_missing`. No price is invented.

An estimated row has `source: "bele estimate"`, no source URL, and no min, max or arrivals.

## Sources

| Source | Real | State on 16 Dec 2026 | Checked |
|---|---|---|---|
| `agmarknet_mirror` | yes | runs: the downloaded Agmarknet history under `data/raw/maize`, public mirror github.com/iancovert/Agmarknet, 2008 to 22 Jun 2017. This is the prototype's snapshot | files on disk |
| `data_gov_in` | yes | **not run: no key**. Runs only with `DATA_GOV_IN_KEY` in the environment | see below |
| e-NAM | | no adapter: no public price endpoint answered | see below |
| Karnataka state site (KRAMA) | | no adapter: no per-mandi, per-day endpoint | see below |

**data.gov.in daily Agmarknet resource.** Page
https://www.data.gov.in/resource/current-daily-price-various-commodities-various-markets-mandi answered 200 on 16 Dec
2026. Title "Current Daily Price of Various Commodities from Various Markets (Mandi)", resource id
`9ef84268-d588-465a-a308-a864a43d0070`, publisher Directorate of Marketing and Inspection, licence Government Open
Data License India. Documented fields: State, District, Market, Commodity, Variety, Grade, Arrival_Date,
Min_x0020_Price, Max_x0020_Price, Modal_x0020_Price. The API at `https://api.data.gov.in/resource/<id>` without a key
answered 400 "Authorization field missing". The parser reads the documented field names and the lower-case spelling
(state, market, arrival_date, modal_price ...). **It was tested only against those field names, in code. It has never
read a live response: there is no key on this machine.** The filter parameter names (`filters[state]`,
`filters[commodity]`, `filters[arrival_date]`) are not verified either. The resource is a current daily price feed, so
it is expected to answer for recent days only, not for the 2017 snapshot. The key is sent only in the request; it is
never stored in a row, a run log, a status or an error message (test).

**e-NAM.** https://enam.gov.in/web/dashboard/trade-data and a POST to
https://enam.gov.in/web/Ajax_ctrl/trade_data_list both returned the same 31,378 byte HTML site shell on 16 Dec 2026,
no price data. Not verified, no adapter.

**Karnataka Department of Agricultural Marketing.** https://krama.karnataka.gov.in/ price reports are ASP.NET form
pages with no documented API (checked 16 Dec 2026). Its dashboard web service
`https://krama.karnataka.gov.in/WebService/srvGraph.asmx/GetData` answers a POST `{name:'Cereals'}` with state-wide
minimum and maximum per commodity, but no market, no date and no modal price. It cannot fill a per-mandi daily row, so
no adapter.

## Mandi to district: Gramhal-Foundation/bolbhav-data

https://github.com/Gramhal-Foundation/bolbhav-data, licence CC0-1.0 (GitHub licence API, read 16 Dec 2026), last push
24 Mar 2023, data "last updated in Jan 2023" by its README. All 7 cluster mandis and all 11 other yards are in its
Agmark mandi list under the exact Agmarknet names, each with the same district as the price data (test). **Used** for
mandi to district: the 18 rows, plus the district neighbour rows for their districts, are in
`data/research/bolbhav_karnataka.json` with the SHA-256 of the two files read. **Not used** for distance: it has no
coordinates, and its neighbour map uses the new district names (Davanagere, Shivamogga, Ballari, and Vijayanagara,
split from Ballari in 2021), so `geo.py` town centres stay the basis of the neighbour estimate.

## Endpoints

| Method | Path | Who | Returns | Never returns |
|---|---|---|---|---|
| GET | `/api/research/prices?crop=maize&mandi=&radius_km=` | any signed Bele key (farmer, buyer, transporter, Cafe, demo) | per yard: district, distance (when a mandi is given), the latest row with its labels, the weekly figure; `as_of`, `today`, `age_days`, label, real and estimated row counts | a farmer, a lot, a bid, a buyer, dues, a key |
| GET | `/api/research/status` | public | each source and its state, the other sources checked, the mapping, as_of, age, real and estimated rows, the last run's cost, `model_used: false` | any price |
| POST | `/api/research/run` `{day?, crops?}` | the Cafe's key, or the demo key in demo mode | with no day: the snapshot window (34 days ending on the snapshot date), else that one day; idempotent | as above |

`radius_km` needs a `mandi` and is 0 to 500. The first read of a crop fills the store from the snapshot once; later
reads reuse it. Errors are `{"error": {"code", "message"}}`: 401 without a valid key, 403 for a role that may not run,
422 for a bad crop, mandi, radius or day.

## The snapshot week equals where-to-sell

For every one of the 18 yards, the research weekly figure (week and price) equals the where-to-sell modal price and
week in `data/market_snapshot_maize.json`, both from the store directly and over HTTP against the buyer's
where-to-sell rows for a real lot (`tests/test_research.py`).

## Parameters (`params.py`)

| Name | Value | Source |
|---|---|---|
| `OWN_LAST_DAYS` | 7 | spec L1 |
| `NEIGHBOUR_RADIUS_KM` | 150 | assumed |
| `NEIGHBOUR_MIN` | 2 | assumed |
| `NEIGHBOUR_POWER` | 1 (weight 1/km) | assumed |
| `SEED_EXTRA_DAYS` | 6 (window 28 + 6 days) | ours: covers the full week of every yard's last report |
| `SERVER_PRICE_INR_PER_HOUR` | 4.1623 | Azure retail prices API, Linux Standard_B2s, Central India, pay as you go, effective 1 Oct 2025, read 16 Dec 2026. Reference size assumed |

## Measured

`uv run python eval/research_cost.py` wrote `evidence/R-research-cost_20261216-133658.json`: one daily run (22 Jun
2017, maize, 18 yards), 5 repetitions on a laptop (not the server), median 0.0198 s, max 0.0279 s; 0 http calls, 0
network bytes, 2,630,869 bytes read from disk; 5 real rows, 12 estimated, 1 missing; 0 model tokens. Cost per crop per
day at the reference server price: about Rs 0.000023, shared by every user. The live data.gov.in fetch was not
measured (no key), so its calls and bytes are 0 because it did not run, not because it is free.

`uv run python eval/attacks_research.py` wrote `evidence/H-research_20261216-133810.json`: 115/115 held (keys 14,
run 9, input 21, labels 55, privacy 13, side effects 3). An earlier file, `H-research_20261216-133758.json`, shows
114/115: its "no price in status" probe matched the word "modal" in the description of the state site and was
rewritten to look for price fields and stored price values instead.

## Simulated or fallback

- Nothing here is simulated. The prices are real Agmarknet figures from 2017, labelled with their date and age.
- `data_gov_in` is "not run: no key". With a key it fetches; that path is tested only with a stand-in response.
- Estimates are rules, labelled.

## Not built

- No e-NAM or state-site adapter (no usable public endpoint found).
- Commodity names for crops other than maize are not verified, so the live adapter asks only for maize; other crops
  have no history on disk and get no rows.
- No scheduler: a run happens on the first read, on `POST /api/research/run`, or from a cron calling it. A daily
  timer is not wired.
- Screen text in Kannada, Telugu and Hindi: the responses carry English notes like the where-to-sell route. The web
  level (L7) words them for each language.
- The where-to-sell route still reads the committed snapshot file, not this store (that file is shared and was not
  edited). They agree for the snapshot week by test.
