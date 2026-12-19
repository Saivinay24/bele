# Forecast review (19 Dec 2026)

What the price forecast does today, how good it measurably is, why, and what data would fix it.
Sources: `src/bele/forecast/*`, `evidence/R-forecast_maize_20261208-0951.json` (record, 2015 to 2017 held out),
`evidence/R-forecast-recent_maize_20261217-0906.json` (same ranges on 2023 to 2026), `data/recent/maize/`.

## How it works now

| Part | What it is |
|---|---|
| Model | Chronos-2 (Amazon), zero-shot. Never trained on our data. Reads one line: weekly modal price of one yard, last 156 weeks |
| Range | Its 10 to 90 band, widened by conformal calibration fitted on 2012 to 2014 origins, never refitted |
| Output | Low / mid / high price at 4 and 8 weeks, fed into sell-or-hold (`domain/decision.py`: storage, shrink, loan, sale cost) |
| Data | Agmarknet maize, Karnataka. 2008 to mid 2017 from a public mirror (with arrivals), mid 2017 to today from data.gov.in (no arrivals) |

## How good it is (measured, not guessed)

| Check | 2015 to 2017 (record) | 2023 to 2026 (recent) | Verdict |
|---|---|---|---|
| Mid price error at 4 weeks (MAPE) | 5.4% | 5.6% | |
| Same, "price stays as last week" | 5.5% | **5.0%** | the model loses to doing nothing |
| Mid price error at 8 weeks | 6.9% | 8.3% | |
| Same, "price stays as last week" | 7.4% | **7.5%** | loses again |
| Range holds the real price (target 80%) at 4 weeks | 81% | 77% (2026 alone: **67%**) | drifting below promise |
| Same at 8 weeks | 83% | **72%** | below promise |
| Range width at 4 weeks | 18% of price | 20% | about Rs 1,980 to 2,420 on a Rs 2,200 price |
| Range width at 8 weeks | 26% | 29% | too wide to decide on |

**Bottom line:** the middle price adds nothing over "last week's price", and the ranges are honest-ish but wide and now
miss more often than they say. The UI is not the problem; the signal is.

## Why

1. **One input.** The model sees only past prices of one yard. It does not know harvest season, arrivals (supply),
   rain and sowing, MSP, prices in other states, or demand shocks (poultry feed, the ethanol grain policy since 2023).
   Maize price moves are mostly these. A price-only model cannot see them coming, so it learns "about the same".
2. **Holes in recent data.** History after 2017 was fetched with the public sample key (10 rows a call), so:
   - 11 of the 18 yards only go back to Aug 2026.
   - Reporting weeks a year, 2021 to 2025: Honnali 3 to 13, Harihara 3 to 34, Shimoga 15 in 2025. Davangere is the only
     yard close to full (40 to 53).
   - The model glues the remaining weeks together as if unbroken.
3. **No arrivals after mid 2017.** data.gov.in resources do not carry tonnes. Arrivals are the best short-term signal.
4. **Stale calibration.** The widening was fitted on 2012 to 2014 and never moves, so when markets get more volatile
   (2026) the range keeps its old width and misses.
5. **Wrong scorecard.** We score MAPE and coverage. The farmer's question is "should I sell now or wait", so the real
   test is rupees: does following Bele's sell-or-hold beat selling today, across history. That has never been measured.

## What to fix, in order

**Phase 1: data and honesty (no new model).** Done-state: full 2017 to 2026 history for all 18 yards; calibration
refitted on a rolling recent window and re-checked every week (adaptive conformal), coverage back to 78 to 82% on
2023 to 2026. NOT this phase: new features, new model, UI.

**Phase 2: give the model the drivers.** Chronos-2 takes covariates natively, so no new model is needed to start:
arrivals, week of season, MSP, neighbour-yard prices, other-state maize prices, rainfall. A LightGBM model on the same
features is the second contender. Pre-registered bar, fixed before the first run: beat "last week's price" by at
least 10% MAPE at 4 weeks on 2023 to 2026, coverage 78 to 82%. If nothing clears it, we say so and keep the ranges.

**Phase 3: score it in rupees and say less.** A decision backtest: every week since 2018, would a farmer following
sell-or-hold have earned more than selling that day, after storage, shrink and interest? Report the rupee gain and the
share of weeks it was right. If the mid price stays weak, show a direction ("likely up / flat / down", with its
measured hit rate) instead of a wide band.

## Data I need from you

| # | Data | Where | Why | Effort |
|---|---|---|---|---|
| 1 | Your own data.gov.in API key | data.gov.in, free sign-up, "My Account > API key" | Full 2017 to 2026 history for all 18 yards; fixes the holes in one night of fetching | 5 min |
| 2 | Daily arrivals (tonnes) per yard, 2017 to 2026 | Karnataka: KSAMB Krishi Marata Vahini (krishimaratavahini.kar.nic.in) price + arrival reports; or agmarknet.gov.in "Price and Arrival" report, CSV | The best supply signal; missing since 2017 | 1 to 2 hours of downloads |
| 3 | Maize prices in other big markets | Agmarknet, same report: Nizamabad (Telangana), Gulabbagh (Bihar), Davangere peers in Maharashtra | Maize is a national market; other states move first | 1 hour |
| 4 | Rainfall by district, weekly | IMD district-wise rainfall (or data.gov.in IMD resources) for Davangere, Shimoga, Haveri | Monsoon decides supply months ahead | 30 min |
| 5 | Kharif and rabi sowing area for maize | Karnataka agriculture dept weekly crop progress; or the national DES area estimates | How big the coming harvest is | 30 min |
| 6 | Any event list you know of | your notes: ethanol policy dates, export bans, poultry demand news | Shock markers the model can be told about | optional |

MSP per year I can collect myself.
