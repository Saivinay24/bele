# L4: the buyer agent, accounts and identity

Level `buyers`, branch `l4-buyers`, 16 Dec 2026. Code in `src/bele/levels/buyers/`, numbers in `params.py`, sentences in `src/bele/lang/more/buyers.py`, tests in `tests/test_buyers.py`.

Buyers are traders, aggregators, FPOs, processors and supermarkets, all as ordinary buyers (kinds `trader`, `fpo`, `processor`, `bulk`, `retailer`). Traders keep their place: this level gives them more lots to bid on and a way to state needs by voice in their own language.

## What it does

1. **Accounts by phone and one-time code (decision F9).** A buyer or a transporter registers himself with his phone number and a six-digit code. It is the farmer's own one-time-code machinery (`ServerStore.put_otp` and `try_otp`, the same expiry and lockout, the same simulated SMS outbox), not a copy. The code is handed back on screen only in demo mode, exactly as the farmer route does. The record is made through the existing `server.add_buyer` / `server.add_transporter`, so every existing screen and check works on it, and the key is the ordinary role key (`buyer.<id>.<sig>`, `transporter.<id>.<sig>`).
   - **Demo mode:** the account is active at once and the key comes back in the same reply.
   - **Otherwise:** the account is **pending**. No buyers or transporters record exists yet and **no key is handed out**. The JanAI Cafe approves (or rejects) it; after approval he signs in again with a fresh code and gets his key. A pending person can do nothing: even a correctly signed key for a pending account is refused (403) by every route that checks registration (tested on the buyer and transporter routes).
2. **One identity per buyer.** A buyer account needs his phone, bank account and licence number. Each is checked for **format only** and stored as a salted hash plus its last four characters. **No KYC provider is connected**: the screen and every account reply say so (`kyc`). A second buyer with any of the three is refused `409 DUPLICATE_IDENTITY` with the field named (`phone`, `bank_account` or `licence`), never whose it is. Spacing and letter case do not make a new identity. A buyer the Cafe registered before this level links his identity once (`POST /api/buyer/identity`, phone proved by its code). A refused duplicate is written down for the Cafe (see ring flags).
3. **Needs by voice or text.** He says or types what he needs ("50 quintal maize next week"). Code turns it into a draft (crop, quintals, week), Bele reads it back in his language (Kannada, Telugu, Hindi or English), and only his yes posts it, through the **ordinary needs route** (`POST /api/buyer/needs`: his registered crops, the week window, and no price field). A price he says is dropped; a draft never carries one.
4. **The buyer agent** (`GET /api/buyer/agent`). For each open need: the shared, unsold lots that match it (same crop, home mandi within 60 km by road of his base mandi, harvest date unknown or within 14 days of the need's week), ranked by a stated rule (below). If he set a private **max landed price** for that need, code computes a proposed bid. **The agent never bids on its own**: he places the proposal with one tap (`POST /api/buyer/agent/place`), which recomputes it by code at that moment and calls the ordinary bid route with all its checks. Truck and payment for lots he won are already on `GET /api/buyer/won`; the agent links there and copies nothing.
5. **Ring-pattern flags.** A detector over closed bid rounds writes rows to `ring_flags` for a person at the JanAI Cafe to look at. A flag never blocks a bid, never drops a buyer, never changes a ranking and never touches an account; nothing in the bid path reads it.
6. **Reputation and the wider radius** already exist; this level reads them (written check below) and exposes what the Fair Price Receipt needs (`reputation.receipt_inputs`).

## What is AI and what is rules

| Part | AI (language model, through `ctx.ai.ask_json` only) | Rules (code) |
|---|---|---|
| Need from speech | Hears the recording (or reads typed words) and returns crop, quintals, weeks from now, and the words heard | The crop must be one Bele knows; the quantity must be in the words heard (the listing check's own number reader) or it is asked back; the week must be this week to 8 weeks ahead. Nothing is posted without his yes, and the ordinary needs route decides the rest |
| Need, no key | Not used; the reply says `mode: fallback` | Typed reader: crop by name in any table, digits next to a quintal word (or the only number said), this week unless he says next week or gives a week. A recording with no key is not guessed at: he is asked to type it |
| The proposal | Words the one-sentence explanation, when a key is set | Every figure: freight, ceiling, proposed price, landed price, the band check. A model sentence holding any figure code did not compute is thrown away and the template is used (`model_text_rejected`) |
| Accounts and identity | None | All of it |
| Ring flags | None | All of it, by the stated thresholds |

Every response part a model produced carries `{"ai": true, "mode": "live" | "fallback"}`; the typed reader says `{"ai": false, "mode": "rule"}`.

## The proposal rule (code)

Basis: **his own vehicle** (pickup at the farm gate), so the truck from the farm to his mandi is his and the freight model matters.

- freight = Bele's truck cost model (`domain/ranking.transport_per_qtl`) for the farm-to-his-mandi distance (`geo.farm_to_mandi_km`) and the quantity;
- ceiling = his max landed price minus that freight;
- market net = the reference price at his mandi (the same price book the bid route checks against) minus that freight, which is what the farmer would net from a market-rate bid delivered at his mandi;
- proposed price = the lower of ceiling and market net, rounded **down** to 5 rupees; quantity = the lower of the lot and his need; payment on pickup;
- no proposal (`none` with a reason) when he set no ceiling, the round is not open, there is no reference price, or the price falls below the bid route's band (0.6 x reference).

Example (tested): 20 quintal near Davangere, buyer at Davangere, ceiling Rs 1,550: freight Rs 75.00, ceiling Rs 1,475, market net Rs 1,515, proposal **Rs 1,475**, landed Rs 1,550.

**His max landed price is shown to nobody else, ever.** It is kept in its own table, read only by his own `GET /api/buyer/agent`, never put on a bid, an event, a ranking, a log line or a model prompt. A canary test reads every screen of the farmer, another buyer, the transporter and the Cafe after he placed the proposal and the round ranked, and the case events table, and finds it nowhere. The bid he places is an ordinary bid: its price is seen by the farmer as every bid is.

## The ranking rule (code)

Open for bids first; then the harvest date nearest the start of his need's week (lots with no date last); then the nearest by distance from his base mandi; then the larger quantity; then the lot id.

## Ring-pattern flags (code, thresholds assumed)

| Pattern | Rule | Thresholds (all assumed) |
|---|---|---|
| `tight_band_under_research` | The same group of buyers, on several closed rounds, each bid under the research price at its own mandi by about the same margin | at least 3 buyers, at least 3 rounds, each at least 1.0% under, gaps within 0.5 percentage points of each other |
| `fixed_step_winner` | One buyer tops round after round, each time by the same step over the next price | at least 3 rounds topped, step above zero, the same within Rs 1 |
| `shared_identity` | A registration refused as a duplicate; or two buyers whose bank account and licence both end in the same four characters while the full values differ | (rule) |

Research price: the research level's price store (`price_obs`, contract L1) when that level is installed and its table exists, else the committed Agmarknet snapshot (`bele/market.py`). Each flag says which was used. A flag carries the pattern, the buyers (id and name), public lot ids, the rule, and measures in percent or a step in rupees. Never a bid price, a farmer, a case id or a debt (tested). The Cafe writes an outcome on it: `no_ring`, `watch` or `referred`; none of them blocks or punishes anyone. A rescan never reopens a reviewed flag.

**Scenario S51 measured** (`eval/buyers_s51.py`, evidence `evidence/R-buyers_20261216-1343.json`): 4 lots near Davangere, the same four simulated buyers bidding their yard's research price minus Rs 30, the others bidding as usual. **Raised as a flag: yes** (one `tight_band_under_research` flag naming all four, median 1.9% under research). Every round still ranked as before. On **100 ordinary simulated lots with no ring, 0 flags** were raised (false-flag rate on this simulator; real buyers may differ). `eval/scenarios.py` S51 is unchanged: it tests the selling engine, which still does not detect a ring by itself; the detector is this level, run by the Cafe.

## Reputation and the wider radius: written check of what exists

Checked against the code on 16 Dec 2026. Nothing was added to either.

- **Reputation.** `domain/records.py buyer_standing()` reads, per buyer, lots won, paid on the promised day, paid after a reminder and never paid (with when) off the case files. `agent/orchestrator.py _rank()` puts it on every option the farmer hears (`buyer_standing`) without changing the order. `records.cooling_off()`: a buyer who won and never paid in is not invited for 30 days (event `bid_not_invited`). `GET /api/buyer/supply` shows a buyer his own standing; `GET /api/buyer/agent` now shows it too (`your_standing`).
- **Wider radius when bids are thin.** `_invite()` invites within `INVITE_RADIUS_KM` (60 km). `_on_bidding()`: when fewer than `MIN_BIDS_TO_RANK` (2) bids came in, the farmer is told (message `widened`) and buyers are invited once more at twice the radius (120 km); a second thin round stops and hands the lot to the Cafe. Each round's radius and invitees are on its `bids_invited` event.
- **For the receipt (L2).** `levels/buyers/reputation.py receipt_inputs(view, standing)` returns the rounds (radius, how many invited, widened or not), whether the radius was widened, how many buyers were not invited for a missed pay-in, and the chosen (else top ranked) buyer's standing. No price.

## Endpoints

| Method | Path | Who | Never returns |
|---|---|---|---|
| POST | `/api/accounts/otp` | anyone | the code, outside demo mode |
| POST | `/api/accounts/verify` | anyone with the code | a key for a pending or rejected account; a raw phone, bank account or licence; on a 409, whose identity it is |
| GET | `/api/accounts/me` | buyer, transporter | raw identity values |
| POST | `/api/buyer/identity` | registered buyer (once) | raw identity values; whose identity a duplicate is |
| GET | `/api/operator/accounts` | operator | raw identity values (last four only) |
| POST | `/api/operator/accounts/{id}/approve`, `/reject` | operator | |
| POST | `/api/buyer/needs/voice` | registered buyer | a price |
| POST | `/api/buyer/needs/voice/{draft}/confirm` | the buyer whose draft it is | |
| GET | `/api/buyer/agent` | registered buyer | the farmer's name, phone or village, the case id, dues, other bids; his ceiling to anyone but him |
| POST | `/api/buyer/agent/ceiling` | registered buyer, own need | |
| POST | `/api/buyer/agent/place` | registered buyer (his tap) | takes no price from the client |
| POST | `/api/operator/ring-flags/scan` | operator; demo key in demo mode | |
| GET | `/api/operator/ring-flags` | operator | a bid price, a farmer, a case id, a debt |
| POST | `/api/operator/ring-flags/{id}/review` | operator | |

GET endpoints are declared in the package's `GETS`, so the privacy matrix reads them: 145/145 held (was 125; 4 new GETs x 5 roles).

## Parameters (`src/bele/levels/buyers/params.py`, read 16 Dec 2026)

| Name | Value | Source |
|---|---|---|
| Phone format | 10 digits starting 6 to 9 | the farmer route's own rule (`api/app.py OtpIn`) |
| Bank account format | 9 to 18 digits | assumed: no single published standard found to cite |
| Licence format | 6 to 20 of A-Z 0-9 / -, with a digit | assumed: formats differ by state and body |
| Kept in clear | last 4 characters | ours |
| Draft need valid | 30 minutes | assumed |
| Harvest window for a match | 14 days either side of the need's week | assumed |
| Proposal step | rounded down to Rs 5 | the simulated buyers bid in Rs 5 steps |
| Ring thresholds | see the table above | assumed |
| One-time code expiry, tries | `C.OTP_TTL_MINUTES`, `C.OTP_MAX_TRIES` | the farmer's, reused |
| Price band | `C.BID_PRICE_BAND` | the bid route's, reused |

## What is simulated or in fallback

- The SMS gateway (simulated; the code is on screen only in demo mode).
- Identity: format checks only, no KYC provider, no bank or licence lookup.
- Needs from a recording need a model key; without one the reply is the labelled prototype fallback and he types it.
- The S51 ring and the ordinary rounds of the measurement are simulated buyers.

## Measured

| What | Result | Evidence |
|---|---|---|
| Attack probes on this level | 82/82 held | `evidence/H-buyers_20261216-1345.json` (an earlier run of 81 probes, before the canary was re-read after the round closed: `H-buyers_20261216-1344.json`) |
| S51 as a flag, false flags on 100 ordinary lots | raised; 0 | `evidence/R-buyers_20261216-1343.json` |
| Tests | 29 in `tests/test_buyers.py` | |

## What is not built

- No KYC: no check that a bank account or licence is real or belongs to him.
- No re-registration of a rejected account by the same phone (it stays rejected; the Cafe can register him directly).
- The detector runs when the Cafe (or the stage demo) presses scan; there is no schedule.
- No screen yet (wave 2, L7 web).
- The agent proposes only on the own-vehicle basis; he can still bid any other way through the ordinary bid route.
- `GET /api/buyer/lots` (an existing route) checks a key's signature only, not registration; this level therefore hands no key to a pending account. A one-line hook there would close it for good; it was not made, to keep shared files untouched.
