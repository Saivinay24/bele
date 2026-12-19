# Forecast plan (19 Dec 2026)

Follows `docs/FORECAST_REVIEW_2026-12-19.md`. State lives here; results go to `evidence/` and are summarised at the end.

## Pre-registered rules (written before any run; never changed after a result)

- **Test window:** forecast origins every 2 weeks from 2023-01-01 to 8 weeks before the last price. Nothing in this
  window is used to fit, calibrate, choose features or choose models. Choices are made on a **validation window**
  2019-01-01 to 2022-12-31 only.
- **Markets scored:** the 7 cluster yards (`bele.geo.MANDIS`), at origins where the app itself would forecast (as
  `eval/forecast_recent.py`). Outer yards and other states may be used as inputs, never scored.
- **Horizons:** 4 and 8 weeks. **Target coverage:** 80% (10 to 90 range).
- **Baseline to beat:** persistence (price stays as last week), always reported beside every model.

| Phase | Done when (on the test window) | Fail means |
|---|---|---|
| 1. Recalibration | Range coverage 78% to 82% at both horizons, no single year below 70% | keep the band, report the miss honestly |
| 2. Drivers | Mid price MAPE at least 10% lower than persistence at 4 weeks (e.g. 5.0% to 4.5% or better), with phase 1 coverage still held | the app keeps phase 1 ranges and says "price may move either way"; no direction claim |
| 3. Rupees | Decision backtest reported (sell-or-hold vs sell today, after costs), whatever the sign | n/a: it is a measurement |

**Phase 3 rules (written 19 Dec before it first ran).** Test window, 7 cluster yards, h = 4 and 8, on the same rows as
phase 2. Holding h weeks costs, per quintal, with m = h x 7 / 30.4 months and the app's own maize profile
(`bele.constants`): storage Rs 10 x m, shrink 0.5% x m of the sale price, money tied up at 12.5% a year
(`WAREHOUSE_LOAN_RATE_PA`) on today's price. Gain of holding = price at h x (1 - 0.005 m) - 10 m - today x 0.125 m / 12
- today. Policies scored by mean Rs per quintal against selling today (= 0): always hold; the phase 2 chosen model's
mid ("hold if the mid after costs beats today"); the same model's low end ("hold only if even the 10% low after costs
beats today"); Chronos mid; and perfect foresight as the ceiling. Also reported: how often each holds, and the share of
holds that lost more than Rs 50 a quintal. No threshold is tuned.

Anti-gaming: no deleting origins or markets after seeing scores; no refitting on test; every run's JSON is kept, a
worse later run does not replace an earlier one; a feature that needs data after the origin is a leak and voids the run.

## Negative scope

NO UI changes, NO deploy, NO change to what the live app shows until a phase passes its bar and Vinay says go.

## Data inventory

| # | Data | Source | Status |
|---|---|---|---|
| 1 | Karnataka maize prices, 18 yards, 2008 to today | Agmarknet mirror + data.gov.in (own key) | done 19 Dec (23,885 recent rows) |
| 2 | Maize prices, all of India (other states move first) | data.gov.in same resource, no state filter | |
| 3 | Arrivals (tonnes) after 2017 | Agmarknet / KSAMB | |
| 4 | Rainfall by district | IMD via data.gov.in | |
| 5 | Maize MSP by year | CACP / PIB | |
| 6 | Sowing area | Karnataka agri dept / DES | |

## Log

(appended as each step finishes)
- **19 Dec 15:34, phase 1: FAIL.** `evidence/R-forecast-recal_maize_20261219-1534.json`. Validation (2019 to 2022)
  chose a rolling 52-week window (79.7% / 79.0%). On test (2023 to 2026) it holds 77.9% at 4 weeks and 72.3% at 8
  weeks; 2026 alone 66.7%. Today's fixed calibration: 77.2% / 71.6%. Every window was below 78% at 8 weeks on test,
  so no choice of window would have passed. Reading: width is not the problem; 2026 prices moved in ways a price-only
  model cannot see. Point forecast on the same origins: Chronos 5.56% vs persistence 5.04% at 4 weeks (test).
- Data 19 Dec: data.gov.in full 18-yard history (own key); MSP 2013 and 2017 to 2027, each year sourced
  (`data/national/maize/msp.csv`); NASA POWER daily rain at 7 district centres since 2005 (IMD has no working API);
  CEDA Ashoka district arrivals + 10 big-state prices and arrivals (fetching). All-India per-market fetch stopped at
  159/1640 pages (too slow, redundant with CEDA states); resumable.
- **19 Dec 15:58, phase 2: FAIL (close).** `evidence/R-forecast-drivers_maize_20261219-1558.json`. Validation chose
  "drivers" (4-week MAPE 6.95% vs persistence 7.65%, 9% better; price-only was worse than persistence). On test (2023
  to 2026): 4.90% vs persistence 5.04%, only 2.8% better (bar 10%). Chronos 5.56%. Direction right 60% of the time
  (price-only and coin flip: 50%). Ranges with phase 1's widening: 80.9% at 4 weeks (inside 78 to 82), 77.4% at 8 weeks
  (just under). By year at 4 weeks, drivers vs persistence: 2023 4.51 vs 4.67, 2024 4.11 vs 4.63 (11% better), 2025
  3.04 vs 3.35 (9%), **2026 7.43 vs 6.95 (worse)**. Data cause found before reading the result, logged here: the CEDA
  mirror ends 2025-10-30, so every 2026 test row ran with no arrivals and no other-state prices. Not refitted, not
  re-chosen.
- **19 Dec 15:58, phase 3 (measurement).** Same file. Rupees per quintal against selling today, test window, after
  storage, shrink and interest:

  | Policy | 4 weeks | 8 weeks | holds that lost > Rs 50 (4w / 8w) |
  |---|---|---|---|
  | Always hold | +1.1 | -3.5 | 33% / 45% |
  | Drivers model mid | **+11.7** | **+16.3** | 21% / 37% |
  | Drivers model low end | 0 (never holds) | 0 | n/a |
  | Chronos mid (today's app) | -3.9 | +2.5 | 47% / 43% |
  | Perfect foresight (ceiling) | +59.0 | +85.1 | 0% |

  Reading: the drivers model is the only policy that pays on both horizons, but the gain is small (about 20% of the
  ceiling) and a third of its 8-week holds still lose. Not enough to tell a farmer "hold".
