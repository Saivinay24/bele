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

## Phase 2b: off-the-shelf models (rules written 19 Dec, before any of them ran)

Asked for by Vinay ("Both"). Same scored rows, same validation / test split, same bar as phase 2.
**Disclosure:** the test window was already scored once, by phase 2. Phase 2b adds candidates and scores the test
window a second time, so its result counts as weaker evidence than a first look; it is reported as such.

| Candidate | What goes in | Weights |
|---|---|---|
| `tirex2` | price only, last 156 reporting weeks (the context the app gives Chronos) | NX-AI/TiRex-2, Apache 2.0 |
| `toto2` | price only, same context | Datadog/Toto-2.0-313m, Apache 2.0 (largest size that runs on the M4 CPU in reasonable time; fixed before running) |
| `tirex2_cov` | same context + past covariates on the same weeks: Karnataka median price, district arrivals (log), Maharashtra, MP and Andhra state prices, rain over the last 4 weeks | NX-AI/TiRex-2 |
| `chronos2_cov` | same context + the same covariates | amazon/chronos-2 (already cached) |
| `ens` | mean of the LightGBM drivers mid and the mid of whichever of the four above has the lowest validation 4-week MAPE; band = mean of the two bands | none |

Covariates: value on or before each context week (no look-ahead), forward-filled within the window, any gap left filled
with that window's mean. Each model's 10/50/90 at weeks 4 and 8 are used as returned; ranges widened with phase 1's
rolling 52-week method. Choice: lowest validation 4-week MAPE among all five plus phase 2's LightGBM. Test scored once
with that choice. Pass: 4-week MAPE at least 10% below persistence and coverage 78% to 82% at both horizons.

## Phase 2c (waits on data)

Rerun phase 2 and 2b unchanged once 2026 arrivals exist. CEDA ends 2025-10-30. Agmarknet 2.0
(api.agmarknet.gov.in/v1) serves per-market arrivals from 2021 to today, but its report sits behind a CAPTCHA, and its
other reports need a login token. We do not go around either. Ways in: Vinay downloads the Karnataka plus state maize
"price and arrivals" CSVs from agmarknet.gov.in by hand (one per year since 2021), or requests API access.
- **19 Dec 16:25, phase 2b: FAIL.** `evidence/R-forecast-fm_maize_20261219-1625.json` (second look at the test window,
  see disclosure). One change from the rules, made before scoring: Toto needs a context length divisible by 32, so the
  156 weeks were left-padded to 160 with the 4 padded weeks masked as missing.

  | Model | Val 4w | Test 4w | Test 8w | Range cover 4w / 8w |
  |---|---|---|---|---|
  | Persistence | 7.65% | 5.04% | 7.55% | n/a |
  | LightGBM drivers (phase 2) | 6.95% | 4.90% | 7.26% | 80.9% / 77.4% |
  | TiRex-2 | 7.50% | 5.28% | 7.92% | 78.6% / 71.6% |
  | Toto 2.0 313m | 7.56% | 5.20% | 7.97% | 77.6% / 69.3% |
  | TiRex-2 + covariates | 7.50% | 5.23% | 7.87% | 77.2% / 70.6% |
  | Chronos-2 + covariates | 6.88% | 5.33% | 7.85% | 79.2% / 72.0% |
  | **Ensemble LightGBM + Chronos-2 cov (chosen)** | 6.69% | 4.92% | 7.30% | 80.5% / 76.0% |

  Reading: every off-the-shelf model loses to persistence on the test years, with or without covariates, which matches
  the IISc mandi benchmark ("negligible" for maize). The ensemble wins validation but on test it equals LightGBM alone
  (2.4% better than persistence; bar 10%). By year (ensemble, 4w): 2023 4.22 vs 4.67, 2024 4.34 vs 4.63, 2025 3.46
  vs 3.35, 2026 7.39 vs 6.95. Model choice is not the bottleneck; missing 2026 drivers are (phase 2c).

### Phase 2c rules (written 19 Dec, after the data arrived and before any rerun)

Data: Agmarknet 2.0 "Daily Arrival Report", maize, Karnataka + Maharashtra + MP + Andhra + Tamil Nadu, every market,
2021-01-01 to 2026-12-19, downloaded by Vinay by hand (CAPTCHA), files kept as downloaded in
`data/national/agmarknet_manual/`. Check against CEDA 2021 to Sep 2025: monthly median ratio 1.000 in all five states
and in Davangere and Shivamogga districts (same underlying data); CEDA is missing most of Jun to Sep 2024 and 2025 for
Karnataka, which Agmarknet 2.0 has.

1. **Slip cap (looks only backwards):** a market's day above 15 x the 95th percentile of that market's own previous
   365 days, and above 500 t, is a data-entry slip and is capped to that 95th percentile x 15. Markets with fewer than
   60 earlier reporting days are not capped. (Example: Sira, 10 Jul 2024, 9,486 t against a typical 8 t.)
2. **Join:** arrivals up to 2020-12-31 from CEDA, from 2021-01-01 from Agmarknet 2.0. District mapping to phase 2's
   Census 2011 districts: Davanagere = Agmarknet "Davangere"; Shimoga = "Shivamogga"; Bellary = "Bellary" +
   "Vijayanagara" (carved out in 2021).
3. **National arrivals** = the five states above in both sources (was ten states in phase 2), so the year-on-year
   ratio compares like with like across the join.
4. **Neighbour-state prices** (Maharashtra, MP, Andhra): CEDA up to 2025-10-30, then data.gov.in daily median of
   market modal prices (`scripts/fetch_state_prices_recent.py`), level-checked on the Aug to Oct 2025 overlap (amended before any rerun: Mondays and Thursdays only, because one call per date ran at about 20 calls a minute) and
   scaled by the overlap's median ratio if it differs by more than 2%. Telangana and Bihar stay CEDA-only.
5. Everything else unchanged: same features, same fixed LightGBM settings, same rows, same choice rule and bar. Phase
   2b's ensemble is rerun on the new data too. Third look at the test window; reported as such.
- **19 Dec 17:05, phase 2c: FAIL (third look at test).** `evidence/R-forecast-drivers2c_maize_20261219-1705.json`,
  `evidence/R-forecast-fm2c_maize_20261219-1709.json`. Data: `scripts/build_arrivals.py` (25 slip days capped, 47,739 t
  of 35.8 million), state prices joined with no scaling (overlap ratios 0.985 to 1.008). LightGBM drivers, test:
  4-week 4.90% vs persistence 5.04% (2.8% better, bar 10%); 8-week 7.07% vs 7.55% (6.4% better); direction right 63% /
  64%; range cover 81.2% / 75.3%; hold rule +Rs 16.7 / +21.3 a quintal (ceiling 59 / 85). By year at 4 weeks: 2023
  4.42 vs 4.67, 2024 4.05 vs 4.63, 2025 3.19 vs 3.35, 2026 7.54 vs 6.95. With full 2026 arrivals and state prices,
  2026 is still worse than persistence: the 2026 moves were not visible in these drivers either. Phase 2b on the same
  data: every off-the-shelf model still loses to persistence; the rule picks the ensemble (4.92% / 7.22%), within
  0.02 points of LightGBM at 4 weeks. The app's Measured panel shows the LightGBM drivers model (it is the one with
  the rupee backtest and needs no foundation model), with its real numbers and the persistence comparison beside them.
