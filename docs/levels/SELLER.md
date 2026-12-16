# L2 Seller agent

The farmer's own trader, in the market every day and working only for him. Package `src/bele/levels/seller/`,
sentences `src/bele/lang/more/seller.py`, tests `tests/test_seller.py`, attacks `eval/attacks_seller.py`.
Built 16 Dec 2026 on branch `l2-seller` against the final spec contract (sections 4 F1 to F3 and 5 "L2").

## What it does

| Part | What happens | Starts only when |
|---|---|---|
| Outreach log (F1) | For every invited buyer: the message he was sent (channel `message`), whether he answered, and a call only if he did not, with its minutes. Buyers who bid on their own Bele screen are listed with channel `app`. Counts per round: messages, answered by message, calls, calls answered, call minutes, bids | Every round that closes on the app. Written once per round at the close (event `outreach_logged`, `sent_at` = the time the round opened) |
| Bargaining (F2) | One counter-ask to the top two bidders. The ask is computed by code. A buyer's answer is a revised bid that passes the ordinary bid checks, replaces his bid, and the lot is ranked again by `domain/ranking.py`. He is told in one line how many were asked and how many raised | The farmer set a minimum price or said his own trader's quote, and the best offer's price is below the higher of the two. Never on a default lot, never on a crop sold from storage, at most once per round |
| Standby (F3) | When the winner backs out after the farmer's confirm, or never pays in, the best remaining offer is put to him at once as the named standby: buyer, price and until when it holds. His yes is still needed through the same gate as any sale | The engine's own buyer recovery (`_recover_buyer`), and only while the offers are inside `BID_VALID_HOURS`; after that the engine asks buyers again, as before |
| Steps | Every step the agent took on his lot, in his language, each tagged `ai`, `rule`, `farmer` or `party` | Read from the case events |
| Fair Price Receipt | One page: mandis checked and when, freight, forecast range with its calibration, quotes collected, the ranking after the close, why this buyer, the gap to his own trader's quote, bargaining, the standby, a receipt id that is a hash of the content | Once the lot has gone to buyers |
| Honesty score | How often the forecast range held and how often the recommendation was beaten, from every source that has data, each with n and its file. No blended score | Always (public) |
| His own questions | A typed or spoken question picks one of seven fixed intents; code builds the answer from his own data | A registered farmer (person key) |

What the engine already did before this level, and still does: on a buyer backout or a missed pay-in it ranks the
remaining offers, sends the case back to the farmer and reads him the options (`agent/orchestrator.py`
`_recover_buyer`). The standby adds the named line and the event; it switches nothing.

## AI versus rules

| Step | AI (the model) | Rules (code) |
|---|---|---|
| Message to traders | Words the message when live, from the meaning and named slots only. It is told no figure and no private fact | Fills every slot (crop, quintals, area, closing time, ask). Refuses the model's text if it has a digit of any script, a number word (English or any word in the language tables' number lists), a slot it was not asked for, or, once filled, any of the farmer's canaries. Then the template from the language table is sent and the label says `fallback` with the reason |
| Who answered, who was called | Nothing | Simulated from the level's own seeded stream; whether a buyer bid is read from the case file |
| Counter-ask price | Nothing | `min(floor rounded up to Rs 5, bid x 1.05 rounded up to Rs 5)`, never his trader's quote to the rupee (Rs 5 less) |
| A raised bid | Nothing | Bid band check (0.6 to 1.5 of the reference price), never above the ask, same quantity; ranked again by take-home |
| Standby | Nothing | The top of the remaining ranking; his yes through `domain/approvals.py` |
| Steps tags | `ai` only where a model did the part: his voice note understood, a message worded live, the Chronos-2 price range | Everything else is `rule`, `farmer` or `party` |
| Receipt | The forecast range (Chronos-2, calibrated) | Every figure, the ranking, the reason codes, the hash |
| His question | Picks one intent from a fixed list when live | Keyword fallback from the language tables; the answer and every figure in it come from his own data. No intent, or a tie: "I did not understand", never a guess |

## Endpoints

| Method | Path | Who | Never returns |
|---|---|---|---|
| GET | `/api/cases/{cid}/steps` | the lot's farmer (lot key) | any bid price while the round is open (a bid is "a buyer sent a sealed bid") |
| GET | `/api/cases/{cid}/receipt` | the lot's farmer (lot key); 409 before the lot has gone to buyers | any bid price while the round is open: no ranking, why, gap, bargaining, standby or forecast then |
| GET | `/api/honesty` | public | a case id, a farmer, a village, dues, a quote, a bid |
| POST | `/api/farmer/ask` | a registered farmer (person key) | another farmer's data (it reads only his own lots); a bid price while the round is open |

Every other key on the two farmer GETs answers 401 or 403. `GETS` in the package declares them for the privacy
matrix in `eval/http_attacks.py`.

New case events: `outreach_logged`, `bargain_asked`, `bargain_reply`, `standby_promoted`. A raised bid is an
ordinary `bid_received` (with `counter_ask: true` and `revised_from`), followed by an ordinary `ranked`. None of the
four new events folds into the case view (`agent/case.py` is unchanged): the endpoints read them from the event list.

## The default sale does not move

The three behaviours run through two hooks on the agent, `on_round_close` and `on_buyer_recovery`, that only this
level's `mount` (and its `install`, for tests) sets. `wiring.build_agent` leaves both `None`, so the harness, the
scenarios' own agents and the engine tests run byte for byte as before. On the app, a lot with no floor and no
trader's quote gains only the `outreach_logged` event: a test runs the same seeded lot with and without the level
and finds the two case files equal event for event once that event is taken out. The outreach and the counter-ask
answers draw from their own seeded streams, so no bid, confirm or payment draw moves. The sample lot's own quote is
Rs 1,480, below its best bid of Rs 1,620, so it never bargains.

## Parameters (`src/bele/levels/seller/params.py`)

| Name | Value | Source |
|---|---|---|
| `OUTREACH_ANSWER_BY_MESSAGE` | 0.7 | assumed, 16 Dec 2026: no data on how often traders answer a message from an unknown sender |
| `OUTREACH_CALL_PICKED_UP` | 0.6 | assumed, 16 Dec 2026 |
| `CALL_MINUTES` | 1.0 to 3.0, uniform | assumed, 16 Dec 2026 |
| `MESSAGE_MAX_CHARS` | 400 | assumed, one SMS-length screen |
| `BARGAIN_TOP_N` | 2 | final spec F2 |
| `BARGAIN_MAX_RAISE_PCT` | 0.05 | assumed, 16 Dec 2026; inside the bid band buyers already work under |
| `PRICE_STEP` | Rs 5 | the simulated buyers bid in Rs 5 steps |
| counter-ask answer split | 35% accept, 30% half way, 35% hold | assumed (`adapters/simulated.py` `BuyerNetwork.counter`); no data on how traders answer a counter-ask |
| `FORECAST_FILE_OF_RECORD` | `R-forecast_maize_20261208-0951.json` | evidence/README.md (test checks it) |
| `WHERE_WHEN_FILE_OF_RECORD` | `R-where-when_maize_20261210-0923.json` | evidence/README.md (test checks it) |

## What the honesty score says today

| Question | Source | n | Figure |
|---|---|---|---|
| Range held | `evidence/R-forecast_maize_20261208-0951.json`, held-out 2015 to 2017 | 549 per horizon | 84.7 / 82.0 / 81.1 / 82.9% at 1 / 2 / 4 / 8 weeks (target 80%) |
| Range held | this database | 0 | none: a range is scored against a price observed after it, and the prototype's prices end at the forecast's own date |
| Recommendation beaten | this database, paid lots where he said his trader's quote | as many as there are | share where his quote left him more than the first offer |
| Recommendation beaten | where-and-when replay of record | 910 farmer-weeks; 427 sell-now calls | home never beat the recommended market (0.0); storing 8 weeks would have made Rs -18.1 a quintal against the sell-now calls on average. A count of single calls storing beat is not in the file |
| Recommendation beaten | agent harness of record (newest failure-injected run of each of 5 seeds) | 0 | none: harness lots carry no trader quote |

## Simulated or fallback

- Every outreach message, answer and call is simulated (`simulated: true` on the event and on each entry).
- Every counter-ask answer is simulated. A registered buyer who bid on his own screen is asked, but answering on his
  screen is not built: his reply is recorded as `no_answer`.
- With no AI key every message is the template from the language table, labelled `fallback`; a typed question is
  understood by keywords; a spoken question is answered "please type it".
- Mandis checked: the research level (`bele.levels.research`) is read only if it is importable and offers
  `receipt_markets(ctx, crop, home_mandi)`. In this branch it is not, so the receipt uses the committed snapshot of
  real Agmarknet maize prices (`bele/market.py`, week of 25 Jun 2017), with its age in days, and says so.
- The sentences in Kannada, Telugu and Hindi are machine drafted; no native speaker has checked them (stage 13 of
  `docs/LANG_REVIEW.md`).

## Measured

| What | Result | File |
|---|---|---|
| Attacks on this level | 42 of 42 held | `evidence/H-seller_20261216-134531.json` |
| Earlier runs of the same script, kept | 41 of 41, then 41 of 42 (the probe for "the model changes the ask" shared a database file between two agents; the script was fixed, not the product) | `evidence/H-seller_20261216-134453.json`, `-134515.json` |
| Harness, 5 seeds, with this branch | 200 lots, 0 violations, 557 of 557, 175 recoveries; every field equal to the runs before it | `evidence/H-agent_seed*_20261216-1347xx.json` (and the identical `-1339xx`/`-1340xx` runs) |
| HTTP attacks with this level mounted | 84 of 84, call 49 of 49, transporter 97 of 97, market 64 of 64, machine 177 of 177; privacy matrix 140 of 140 (was 125: the three new GETs x 5 roles) | `evidence/H-http_20261216-134754.json` |
| Scenarios | 49 of 53, the same four not handled (S22, S48, S51, S52) | `evidence/S-scenarios_20261216-1347.json` |
| Tests | 530 collected: 529 passed, 1 skipped, twice in a row (26 in `tests/test_seller.py`) | `uv run pytest -q` |

## Not built

- Answering a counter-ask on a registered buyer's own screen.
- A real message or telephone provider for outreach.
- "Haggles at the gate" after loading is still the engine's quality claim to the Cafe; the standby covers a backout
  after the confirm and a missed pay-in.
- The standby is named on the receipt from the confirm onward, but no event is written at the confirm (that path is
  not a hook of this level).
- Scoring this database's own forecast ranges: there is no observed price after them yet.
- Pooling lots is the engine's village load; this level adds nothing to it.
