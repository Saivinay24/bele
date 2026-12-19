# Forecast prior art: what already exists that we can use instead of building it (19 Dec 2026)

Goal: don't build what already exists. For each thing we need, this lists the best existing option, what the evidence
says about it on Indian mandi prices, and what we do with it. Read with `docs/FORECAST_PLAN_2026-12-19.md`.

## 1. The closest existing work: IISc benchmark on Indian mandi prices (Dec 2026)

[arXiv 2612.05503](https://arxiv.org/html/2612.05503), "Benchmarking Deep and Foundation Models for Agricultural Crop
Price Forecasting and Market Interventions". Read with a web reader in two passes; part of the middle of the paper was
only seen as a summary, so the maize figures below still need checking against the PDF tables.

| What | What they did |
|---|---|
| Data | Agmarknet daily modal prices 2014 to 2025, 10 crops x top 3 states; maize case study is **Davanagere**, our yard |
| Models | 7 zero-shot foundation models (Toto 2.0, Timestral, TiRex-2, TimesFM-2.5, Moirai 2.0, Chronos-2, Timer-S1), 5 deep models, linear, gradient boosting |
| Inputs | **Price only.** No arrivals, rain, MSP or other states. They name these as future work |
| All crops, MASE vs persistence (1.00) at 30 days | Toto 2.0 0.89, Timestral 0.91, TiRex-2 0.93, TimesFM-2.5 0.97, Chronos-2 0.98, gradient boosting 1.22 |
| Maize | Foundation-model edge "negligible for Soyabean, Maize, and Groundnut". Two read passes gave conflicting maize tables (one has gradient boosting best at 0.865 with Toto 0.870), so this is unverified |
| Davanagere 2025 crash | Moirai 2.0 MAPE 6.3 to 7.3% at 7 to 30 days; the configuration was picked after the fact on the same window |
| Code / data | No code link found; data "on request" from the IISc lab |

**What it means for us.**
- It matches our phase 1 finding: on maize, a price-only model barely beats "price stays the same".
- Nobody has published foundation models plus drivers (arrivals, rain, other states) on Indian mandi maize. Our phase 2
  fills that gap.
- If phase 2 passes, that result is new and defensible, not a copy.

## 2. Forecasting models we can take off the shelf

| Model | Licence | Drivers (covariates)? | Evidence on mandi prices | Use |
|---|---|---|---|---|
| **Chronos-2** (Amazon) | Apache 2.0 | Yes, past and future-known (`predict_quantiles` takes a dict) | 0.98 MASE at 30d (IISc) | already in the app; can be fed our drivers with no new install |
| **Toto 2.0** (Datadog) | Apache 2.0, 4M to 2.5B checkpoints | Not in the released weights, per several sources | best zero-shot on IISc mandi benchmark (0.89 at 30d) | strongest price-only candidate |
| **TiRex-2** (NXAI) | Apache 2.0 (the first TiRex had a community licence) | Yes, past and future-known, native | 0.93 at 30d (IISc) | best candidate that takes drivers natively |
| **LightGBM quantile** | MIT | Yes, anything | gradient boosting was top or near top on maize in one IISc read | our phase 2 model; the standard tool that works with drivers |

On general benchmarks (GIFT-Eval) newer entries (Timestral, t0, Morpheus-2.0, TimesFM-3) lead, but GIFT-Eval is mostly
single series where drivers play little role ([TDS comparison](https://towardsdatascience.com/timestral-t0-tabby-and-morpheus-20-compared-on-gift-eval/)).
On Indian mandi data the IISc paper warns that strong results on general benchmarks may not carry over.
Zero-shot strength depends on how close the data is to pretraining ([arXiv 2510.00742](https://arxiv.org/abs/2510.00742)).
So we judge models on our own backtest, not on leaderboards.

**Proposed phase 2b (needs a go, because it downloads model weights).** Add three candidates to the same pre-registered
run, choose on validation 2019 to 2022 only, then score once on test:
1. Chronos-2 with our drivers as covariates (no download; the model is already cached)
2. TiRex-2 with our drivers
3. Toto 2.0 price-only (smallest checkpoint that runs on the M4 CPU)
4. the median of LightGBM and the best foundation model (an ensemble is the usual winner)

## 3. Expert forecasts that already exist (sanity check, not model input)

| Source | What | Use |
|---|---|---|
| TNAU DEMIC ([pre-sowing 2026](https://agritech.tnau.ac.in/tnaupressnotes/pdf/2026/TNAU%20Pre-Sowing%20Price%20Forecast%20for%20Maize%20-%20Eng.pdf), [pre-harvest](https://agritech.tnau.ac.in/tnaupressnotes/pdf/2026/Pre-Harvest%20Price%20Forecast%20for%20Maize%20-%20English.pdf)) | twice-yearly harvest-price range for maize, from 15 to 19 years of Udumalpet prices plus a trader survey; cites Karnataka arrivals as a driver | compare our harvest-time range with theirs; the app could show "university forecast" beside ours, with source |
| ANGRAU AMIC ([maize outlook 2025-26](https://angrau.ac.in/downloads/AMIC/OutlookReports/2025-26/2.%20Maize%20Outlook%20Report-2025-26.pdf)) | seasonal maize outlook (Andhra) | same |
| APEDA MIC ([monthly maize dashboard](https://apeda.gov.in/sites/default/files/2026-08/MIC_May_Monthly_dashboard_Maize_300626.pdf)) | monthly market intelligence | context for big moves (exports, ethanol) |

ICAR-NIAP and the Karnataka Agricultural Price Commission did not show up with a 2026 maize forecast; to check on their
own sites.

## 4. What Lyzr gives us

Lyzr is the agent layer, not a forecasting model. From the docs ([tools](https://docs.lyzr.ai/agent-studio/tools),
[custom tools](https://docs.lyzr.ai/enterprise/architect/integrations/custom-tools/custom-tools),
[data analyst cookbook](https://docs.lyzr.ai/cookbooks/Data%20Analyst%20Agent)):
- **Custom OpenAPI tools:** register our `/forecast` endpoint so the Lyzr agent calls our numbers and never makes them up.
- **Semantic Model knowledge base (text-to-SQL):** a Lyzr agent can answer "what was maize in Davangere last October" by
  querying our price table.
- **RAG knowledge base:** the TNAU / ANGRAU outlook PDFs, so the agent can say what the universities expect, with source.

Rule stays: numbers come from our code and data; Lyzr explains them. No farmer id, name, phone, debt or bid goes to it.

## Sources

- IISc benchmark: https://arxiv.org/html/2612.05503
- Zero-shot domain dependence: https://arxiv.org/abs/2510.00742
- Commodity prices and foundation models: https://arxiv.org/html/2601.06371
- GIFT-Eval comparison: https://towardsdatascience.com/timestral-t0-tabby-and-morpheus-20-compared-on-gift-eval/
- Toto 2.0: https://aihorizonforecast.substack.com/p/toto-20-time-series-forecasting-finally ; covariates: https://www.datadoghq.com/blog/ai/toto-exogenous-covariates/
- Open-weight models 2026: https://presenc.ai/research/best-open-weight-time-series-models-2026
- TNAU DEMIC, ANGRAU AMIC, APEDA MIC: links in section 3
- Lyzr docs: links in section 4
