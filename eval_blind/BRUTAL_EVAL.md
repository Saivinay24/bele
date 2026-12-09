# Bele: brutal blind evaluation (hack-verify stage 5)

Judge stance: hostile, brief-first. Brief read first: PS 6.1 (`research/problem-statements.txt`), judging criteria (`research/CONTEXT.md`), idea-round promises (`docs/FORM_ANSWERS.md`), then the README / CLAIMS / GAPS / HONEST_LOG as the team's user-facing claims. Blind tests t1 to t8 were written against the public HTTP API (routes from `/openapi.json`) before any `src/`, constants or `eval/` code was read. White-box follow-ups are in a separate, labelled section.

Target: `bele-app`, FastAPI + React, `uv run --extra forecast uvicorn bele.api.app:create_app --factory --port 8123`, default sqlite DB (`bele-app/bele.sqlite3`).

**The target moved during the eval.** Commits `675db6f` and `e154dd1` (slip rounding fix, harness rerun) landed at 20:00 while the first run was in progress. Every suite was re-run on HEAD `e154dd1` after a restart. All findings below reproduce on HEAD (`raw/head/*`).

## Results at a glance

| Suite | What it attacks | HEAD result |
|---|---|---|
| t1_farmer_flow | sell path, no-dues, tomato, store, then relist and sell | 34/35 |
| t2_approval_gates | consent, option bounds, identity of approver, forged channel, cosign, stale choice, demo controls | 11/19 |
| t2b_gates_rerun | option bounds and a 16-thread payout race, one fresh case per probe | 7/10 |
| t3_money | 36 random lots: conservation, trader first, what the farmer is told vs what is paid | 158/174 |
| t4_privacy | canary names, phones, Aadhaar, GPS as extra fields and free text; buyer views, public views, DB, log | 23/27 |
| t5_restart | SIGKILL mid-case at 4 gates, restart, compare, finish | 19/20 |
| t6_bad_input | 49 malformed listings, bids, uploads, traversal | 31/49 |
| t7_evidence | panel and README numbers vs evidence files, and the words used for them | 14/20 |
| t8_recovery | buyer backout, truck cancel, late payment, loan reject, all buyers back out | 13/16 (3 are detector misses, see below) |

Raw outputs: `eval_blind/raw/*.json`, `raw/*_stdout.txt`, `raw/head/`, `raw/probe_*.txt`, `raw/server.log`.

## 1. Disqualification check

| Check | Verdict |
|---|---|
| Solves PS 6.1, Agentic track | Pass. Multi-step plan, external (simulated) systems, case memory, recovery, approval gates |
| Simulated integrations disclosed | Pass. Every system event carries `simulated: true`; `/api/meta` lists simulated systems; UI tags them |
| "The farmer makes the call" (brief boundary) | **At risk.** A plain "yes", option 0, or any intent other than "store" at the choose gate sells to option 1; the farmer's own reserve price is ignored (D5, D6) |
| "Every forecast states its uncertainty" | Pass for maize (calibrated 80% range with measured coverage on every recommendation). No forecast exists for any other crop, so nothing to state |
| Promised stack vs delivered | **At risk.** Form names Lyzr AI (the event's AI partner), Sarvam / AI4Bharat speech, WhatsApp, Postgres. None used. GAPS.md admits Lyzr and Sarvam; the form has not been corrected |
| Pre-event code | Pass on dates: all 14 commits are 2026-12-08, inside the prototype window |
| Team work visible | **Perception risk.** 14/14 commits by one member; the registered team leader has none |
| Submission link | Form links `github.com/Saivinay24/bele`; the local repo has **no git remote**. Not checked externally (no outside calls allowed). Confirm it resolves and matches HEAD |

No hard disqualifier found. Three soft ones a strict jury could use: approval-by-anyone at the API, the Lyzr/Sarvam promise, and the onion headline that the prototype cannot sell.

## 2. Estimated score per judging row

Weights are not published; each row is out of 10.

| Row | Score | Reasoning |
|---|---|---|
| Technical: architecture | 6.5 | Event-sourced case file, approval objects bound to gate and amount, labelled adapters, crash restart resumes at the same gate (t5 19/20). But there is no identity layer at all: farmer, buyer, operator and demo controls share one unauthenticated API, and the buyer's `lot_id` is the case id. A global `KeyError -> 404` handler turns real bugs into "no such lot" |
| Technical: quality of AI | 5 | Real Chronos-2 on real Agmarknet with split-conformal calibration and honest side-by-side raw coverage: good. Point forecast loses to persistence at 1 and 2 weeks. The "+71.9/qtl where" result is an ex-post best-of-modal-prices replay, not a test of the ranking on bids. Voice is off on the README command path, eval 9/30 synthetic notes. The "agent" is a hand-written state machine; no LLM decides anything after listing |
| Technical: working prototype | 5.5 | Maize sell, store, relist, recovery and payout all work end to end. 5 of the 6 crops the API advertises (onion, potato, ragi, tur, tomato) get zero bids and stop. Absurd bids and listings are accepted. Payout slip misstates debt |
| Technical: innovation | 7 | Match-or-release settlement that pays the input-credit trader first and breaks the monopoly without stiffing him is a real, brief-specific idea ("Following the money"). Conformal ranges on top of a foundation model is solid but not new |
| Entrepreneurial: problem relevance | 8 | Goes straight at the brief's field question 3 (debt decides where he sells) |
| Entrepreneurial: market | 5 | Holdings and e-NAM numbers sourced; the revenue illustration is ₹2.4 cr/yr at 1% of e-NAM, marked [A]. Thin |
| Entrepreneurial: business model | 4.5 | ₹5/qtl buyer fee and 0.5% loan sourcing are both assumptions; Bele keeps ₹60 to ₹170 per lot. No buyer or lender conversation evidenced. In many debt cases the farmer walks away with ₹0 (t3), which a juror will read as "a debt collector for the trader" |
| Entrepreneurial: scalability | 4.5 | One crop with data, data ends June 2017, one simulated trader (`T01`), sqlite, all counterparties simulated, fresh data blocked on a data.gov.in key |
| Entrepreneurial: job creation | 5.5 | JanAI Cafe operator per taluk, ₹400/day [A]. Plausible, unmeasured, and the operator role is not authenticated in the build |

Rough total: about 51/90, roughly 57%. Strong concept, under-hardened build, entrepreneurial side is assumptions.

## 3. Real defects (blind, reproduced on HEAD)

Severity: **H** = a juror can break a headline claim live; **M** = wrong behaviour a careful juror finds; **L** = hardening.

### D1 (H). No authentication anywhere: anyone can read every case and act as the farmer, the operator and the clock
`lot_id` shown to buyers equals the case id. With only that id:
```bash
B=localhost:8123
curl -s $B/api/buyer/lots                         # lot_id = LXXXXXXX
curl -s $B/api/cases/LXXXXXXX                     # dues, trader name, farmer_id, farmer's utterance, ALL rival sealed bids
curl -s $B/api/cases                              # every case on the server, farmer_id + has_dues
curl -s -XPOST $B/api/cases/LXXXXXXX/reply -H 'content-type: application/json' -d '{"intent":"choose","option":1}'   # sells his crop
curl -s -XPOST $B/api/cases/LXXXXXXX/reply -H 'content-type: application/json' -d '{"intent":"yes"}'                # releases payout
curl -s -XPOST $B/api/cases/LXXXXXXX/operator/cosign -H 'content-type: application/json' -d '{"operator_id":"anyone"}'
curl -s -XPOST $B/api/demo/advance -H 'content-type: application/json' -d '{"minutes":172800}'
```
Evidence: t2 "party other than farmer cannot choose/approve" FAIL (200), t4 case file readable FAIL (dues present, 14 to 16 rival bid prices), case list public FAIL (176 cases), t2 cosign by unknown operator FAIL, demo clock FAIL. This breaks CLAIMS L5, L14 and L15 and the "sealed bid" promise at the only boundary that exists. In a prototype, a login is not expected; a role split (farmer token per case, buyer view that cannot reach `/api/cases/*`, operator allow-list, demo routes behind a flag) is.

### D2 (H). Payout slip tells the farmer his debt is cleared when it is not
When the sale does not cover the dues, the slip says `"<trader>'s dues with interest, ₹X, are paid first"` where X is the amount paid, not the dues, and never mentions what is still owed. Kannada line is the same. 8 of 8 under-water cases in t3, e.g.
`slip says dues ₹31,800, true dues ₹63,550, carried forward ₹31,750, "To your account ₹0"`.
Repro: create a 20 qtl maize lot with `principal_rupees: 60000, days_outstanding: 90`, consent, `advance 300`, choose 1, read `last_message_en` at the payout gate vs `settlement.dues_carried_forward_paise`. The settlement object is correct; the words read aloud to a low-literacy farmer are false. On a product whose whole pitch is the debt, this is the worst sentence to get wrong.

### D3 (H). Only maize can be sold. The form's headline crop cannot
`/api/meta` lists onion, potato, maize, ragi, tur, tomato. Every crop except maize gets 0 bids and ends `stopped: not enough buyers bid, even after widening the radius` (`raw/probe_crops.txt`). The form's example voice note is "20 quintal onion"; the perishability story (tomato sold fast) cannot be shown live. Either remove the crops from `/api/meta` and the UI or give the simulated buyers a reference price for them, and say which.

### D4 (H). Any anonymous bid is trusted: ₹99,999/qtl wins and "pays"
`POST /api/buyer/lots/{id}/bids` with `price_per_qtl: 99999` (about 60x the mandi) is accepted, ranked first ("you keep ₹98,922 per quintal"), chosen, "buyer paid", slip says "To your account ₹19,66,705" (`raw/probe_fake_high_bid.txt`). Same buyer can stack 3 live bids on one lot; quantity above the lot is silently clipped; `buyer_kind: "bank"` accepted. The system holds the mandi reference price and already plausibility-checks voice; it does not check bids. A griefer can win every lot and back out, which on a perishable lot is the farmer's whole harvest.

### D5 (M). "Yes" at the choose gate sells to option 1
`{"intent":"yes"}`, `{"intent":"choose"}` with no option, and `option: 0` all commit the sale (t2b). Option 0 picked the matched trader. The message says "Tell me which one you want"; a voice "haudu" sells to whoever is first without naming him.

### D6 (M). The farmer's reserve price is ignored
Lot with `reserve_price_per_qtl: 1700`: all three options are below it (₹1,520 to ₹1,610), none flagged, and the agent says "Selling now is the safe choice" (`raw/probe_reserve.txt`). Negative and ₹10 lakh reserves are accepted too.

### D7 (M). Voice is off when you follow the README
README: "Voice needs `GEMINI_API_KEY` in `.env`". `.env` holds a 39-character key; `/api/health` returns `"voice": false` and `/api/tts` returns 503. Nothing loads `.env` on the documented command. The voice-first flagship is silently absent for a judge who follows the README.

### D8 (M). The approval audit trail can be forged
`{"intent":"yes","channel":"voice","utterance":"haudu, kalisi (FORGED - no audio)"}` is stored as a farmer approval with `channel: "voice"` and that utterance (t2 F). "His voice yes is logged" is only as true as the client.

### D9 (M). Stale bids are committed without re-confirmation
After 10 idle days (`advance 14400`), choosing option 1 still books the 10-day-old bid straight to the payout gate (t2 I).

### D10 (M). What the farmer is told he keeps is not what he gets
Ranking deducts weighment loss and a waiting-for-payment cost that settlement never charges. In 27 of 27 paid lots the farmer side got ₹97 to ₹3,205 more than the "you keep" figure (t3). The pre-choice warning "about ₹91 stays owed" was followed by a settlement that cleared the dues and paid him ₹425 (first manual case). Under-promising is safer than over-promising, but the ladder is the product's core screen and its numbers do not reconcile with the slip.

### D11 (M). Listing validation is at the wrong layer
Accepted with 200 (t6, `raw/probe_bad_listing_downstream.txt`):
- `home_mandi: "Mumbai APMC"`: created, then consent returns **404 "no such lot"** for a lot that exists; case stuck in draft forever.
- `quantity_qtl: 0.001` (100 g): gets 3 bids, sold for ₹2.
- `quantity_qtl: 1500`: accepted; README says 2 to 500; schema allows 2000.
- `principal_rupees: 1e12`: slip reads "you owe Manjunath ₹10,59,17,80,82,192".
- `rate_pa: 1.2`, unknown `trader_id`, empty `trader_name`, empty `village_cluster`, `ready_date: "yesterday-ish ###"`, negative reserve.

### D12 (M). Shared trucks never happen live
29 own-truck bookings across this eval, 0 with `shared_with` non-empty (`raw/probe_truck_pooling.txt`). The form promises "books a shared truck with neighbours' lots"; CLAIMS L11 rests on unit tests only.

### Low severity
- L1. Two error shapes remain: 400/404/409 use `{"error":{...}}`, 422 uses FastAPI `{"detail":[...]}`. HONEST_LOG #13 says "two error shapes -> one".
- L2. Demo clock offset is not persisted: after a restart time jumps back (40,201 min in t5), event timestamps go backwards, open bid windows reopen for weeks.
- L3. `fail-next` is global: an armed failure fires on whichever case reaches that step next, not the case the demo operator meant (t8 truck_cancel was armed, then fired later on another case).
- L4. Free-text `utterance` is stored verbatim; canary name and phone were found in sqlite and are served back by D1. Minimal-data promise.
- L5. Raw HTML buyer names are stored and would be read aloud by TTS. No XSS in the React UI (no app use of `dangerouslySetInnerHTML` in the bundle).
- L6. Bids after close, unknown lot, unknown mandi, negative and zero prices, non-JSON, traversal and `.env` fetch are all handled cleanly. 16 concurrent payout "yes" produce exactly one payout (t2b). Restart resume is real (t5). Credit where it is measurable.

### Detector misses (not defects)
t8 "failure visible in case file" for buyer_backout: the events are named `recovery` and `bid_withdrawn`, my name heuristic missed them. t8 truck_cancel FAIL: the chosen bid was a buyer pickup, so no truck to cancel; re-run on a non-pickup bid recovered correctly (`raw/t8b_truck_cancel.txt`). Recovery itself works.

## 4. False or overstated claims vs README, CLAIMS, panel, form

| Claim | Where | Reality |
|---|---|---|
| "445/445 forged, **replayed**, expired or wrong-amount approvals refused" | README, panel ("forged or replayed") | Attack mix over 5 seeds: wrong_amount 114, other_case 125, expired 92, operator_only 114, **replay 0**. No identity forgery was attempted. All attacks call the agent in process, skipping the HTTP layer where D1 lets anyone approve |
| Panel 85/85 vs README 445/445 | `/api/evidence` vs README | Panel reads one seed file, README sums five. Same metric, two numbers on two surfaces |
| L15 PASS "buyers never see identity or debt" | CLAIMS | True for `/api/buyer/*` only. The same server serves the full case file to the buyer's lot id (D1) |
| L5 PASS "asks before money" | CLAIMS | Asks someone. Not necessarily the farmer (D1, D8) |
| L14 "operator co-sign required" | CLAIMS | Any string is an operator id |
| "Chronos-2 ties persistence up to 4 weeks (5.44% vs 5.49%)" | README | Persistence wins at 1 week (3.14% vs 3.30%) and 2 weeks (4.04% vs 4.11%). HONEST_LOG #2 says so; README quotes only the 4-week pair |
| "Where to sell ... 9 Karnataka maize markets" | README | The where replay covers 7 home mandis; 9 is the forecast market count |
| "+₹71.9/qtl ... by ranking take-home across nearby mandis" | Panel, deck-facing | Evidence caveat: modal mandi prices stand in for bids. It is the ex-post best of 3 to 7 noisy modal prices net of transport. A max over noisy prices is biased upward; it measures price information, not Bele's ranking on sealed bids |
| "Voice needs GEMINI_API_KEY in .env" | README | `.env` is not loaded on the documented command (D7) |
| "Lyzr AI agents, Sarvam and AI4Bharat Kannada speech, WhatsApp, Postgres" | Form | None used (GAPS.md admits Lyzr and Sarvam) |
| "20 quintal onion" example; "Tomato is sold fast instead" | Form | Onion and tomato get zero bids (D3) |
| "Books a shared truck with neighbours' lots" | Form | Never observed live (D12) |
| "Field test with farmers" in week 3 | Form | Not done; CLAIMS says so honestly |
| "Informal lenders charge 36%" | Form | App default dues interest is 24% p.a. (₹30,000 for 90 days becomes ₹31,775). Fine, but the numbers differ across artifacts |

Things that hold: calibrated coverage 84.7 / 82.0 / 81.1 / 82.9 and raw 79.6 / 78.3 / 76.7 / 76.5 match the file; where mean/median/lot/share/weeks match; when 6/427, 5 paid, +49.4, -18.1 match; 46 tests pass in the log; 94 recoveries sum correctly; latency p95 ≤ 35 ms in file and live create p95 well under it.

## 5. Perception risks

1. **Git history.** 12 of 14 commits land in 42 minutes (09:48 to 10:30, 2026-12-08) for about 2,760 lines of Python, a React UI, five eval harnesses and 46 tests, then two more at 20:00. One author. A juror who opens `git log` reads this as a staged or squashed history or bulk-generated code. Have the story ready (work happened elsewhere and was committed in milestones) or make sure the public repo's history matches reality.
2. **Team leader has zero commits.** Two-person team, one committer.
3. **"Agentic" is a state machine.** No LLM plans, chooses or recovers; plans are fixed step lists. Defensible (safety, verifiability), but the form says "Lyzr AI agents". Say it first, before a juror does.
4. **Prices are 2017.** Health says `now: 2026-12-08`, reference price "week of 2017-06-25". Labelled, but a ₹1,600/qtl maize price in 2026 will be noticed.
5. **Farmer ends with ₹0 in most debt cases.** All proceeds go to the trader; the agent never asks how much he wants to repay now versus carry, despite the brief's "urgent need for cash".
6. **Everything except the forecast is simulated**, one trader (`T01`) exists. Disclosed, but the demo looks like a single-path script if a juror lists any other crop.
7. **The target was being edited during evaluation** (two commits mid-run). Freeze the build before any judged run.

## 6. White-box follow-ups (read after the blind tests ran)

- `src/bele/api/app.py` `apply_reply`: `n = r.option or 1`, and any intent that is not "no" or "store" at the choose gate goes to the sell branch. Confirms D5. Intent "no" only emits a "said" event and returns; it does not stop the case.
- Same file: approvals take `r.channel` and `r.utterance` straight from the client (D8); `cosign` records `body.operator_id` as the operator with no check (D1).
- Same file: `place_bid` checks only state and mandi; no price sanity, no per-buyer dedupe, quantity clipped with `min` (D4).
- Same file: `@app.exception_handler(KeyError)` maps every KeyError to 404 "no such lot", so the unknown-mandi geo lookup surfaces as a missing lot (D11).
- Same file: voice is enabled only if `os.environ.get("GEMINI_API_KEY")`; no dotenv load anywhere in `src/` or `scripts/setup.py` (D7). `BELE_DB` env var exists but is undocumented in the README.
- `src/bele/agent/messages.py` `settlement_slip`: the trader line always says "dues with interest, {trader_amt}" with the paid amount; `dues_not_covered` exists but is used only at the choose step (D2).
- `src/bele/agent/orchestrator.py`: reserve price is used only as the simulated trader's match quote fallback, never in ranking or recommendation (D6).
- `src/bele/adapters/simulated.py` `invite`: a buyer bids only if `prices.reference(crop, mandi)` exists; the price book is built from maize only (D3).
- `eval/agent_harness.py` `attack`: four branches (wrong_amount, operator_only, expired, other_case), no replay branch although the docstring lists one; every attack calls `agent.approve` in process; any exception counts as "refused", so an unrelated crash would score as a defended attack.
- `tests/test_api.py` privacy test greps `/api/buyer/lots` and the bid response only; it never requests `/api/cases/{id}` as a buyer, which is why L15 passes while D1 leaks.

## 7. Minor hardening (cheap, in order of jury value)

1. Fix the slip wording (D2): say the dues, what was paid, and what is still owed, in Kannada and English. One function.
2. Role split (D1): a per-case farmer token returned at creation, buyer lot id distinct from case id, `/api/cases*` refuses buyer tokens, operator allow-list, demo routes behind `BELE_DEMO=1`.
3. Choose gate must name an option (D5); show and enforce the reserve (D6).
4. Bid sanity against the reference price you already hold, one live bid per buyer per lot (D4).
5. Load `.env` (or document `uv run --env-file .env`) (D7).
6. Either give the other crops simulated reference prices or remove them from `/api/meta` and the UI (D3).
7. Validate home mandi, quantity 2 to 500, reserve and dues ranges at the schema (D11). One error shape for 422 too.
8. Fix the harness: add the replay branch it claims, count only `ApprovalNeeded` as a refusal, and add an HTTP-level attack set (approve as buyer, cosign as stranger). Then reword README and panel to what was actually attacked.
9. Reword README forecast line to "loses to persistence at 1 and 2 weeks, ties at 4, wins at 8"; reword the where line to "information gain from seeing nearby modal prices"; say 7 home mandis.
10. Persist the demo clock offset; scope `fail-next` to a case id.
