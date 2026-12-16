# Call Bele: the phone call channel

**Telephone line simulated.** There is no real phone number, no telephony provider, no SIP and no provider account. The handset is drawn in the browser (`web/src/Call.tsx`) and talks to the same server as the app. Nothing here is a claim about real farmers' speech or real phone audio, and no real number is promised.

Call Bele is a third way in, beside tap and voice. It drives the same engine and passes the same consent gates. A call cannot approve anything the app could not: every approval goes through `apply_reply` with channel `call`, and there is no second path that approves.

## What the call carries

| Call | What happens |
|---|---|
| 1st call | Greeting in his stored language, call PIN, "say your lot after the tone", the same read-back as the app (1 yes, 2 no, or spoken), the lender question, then "call this number again" |
| 2nd call | The offers read as what reaches your hand (1, 2, 3), the sale read-back, then the truck and money lines |
| Later call | The payout slip question |

- A wrong key or an unclear answer repeats the question, at most 3 times. After that the call ends with nothing committed.
- A lot the grounding check could not confirm is asked once more. If it is still not confirmed, nothing is listed and he is sent to the JanAI Cafe.
- A second call resumes where the case stands. If the case moved on elsewhere (for example he answered in the app), an old question is not applied: the new question is asked instead.

## What the call does not carry

A short line points to the app or the Cafe for each of these:

- the passbook
- the storage loan (the store option is not read out; if storing is the advice, the call says that choice is made at the Cafe)
- the supply calendar and village load
- a dispute of the lender's figure (the call ends and says it is settled at the Cafe)
- the "who needs this crop this week" line (it is on the case file and in the app; the call does not read it)
- cancelling an agreed sale (app or Cafe only)

## Identity

- **Caller id plus PIN, always.** A call needs both. There is no number-only fallback.
- **Setting the PIN.** `POST /api/farmers/call-pin {"pin"}` with his person key (from the app's one-time code sign-in). It is 4 digits, stored only as a keyed hash; the digits are never kept.
- **Weak PINs refused.** One repeated digit, a straight run (1234, 9876) or the last 4 digits of his own number are refused (`422 WEAK_PIN`).
- **Changing it needs a fresh code.** Once a PIN exists, changing it needs a fresh one-time code as well as the person key (`403 CODE_NEEDED`, `403 BAD_CODE`).
- **Lockout.** 3 wrong PINs in a row, counted across calls, lock it. A locked PIN ends every call until he sets a new one with a fresh one-time code.
- **No PIN set.** The call says so, points him to the app or the Cafe, and ends.
- **The call key.** It has role `call`, is bound to one call, lasts 15 minutes on the server clock, and is refused on every other endpoint.
- **Replay.** Every answer carries the call's current turn number. An old turn is refused (`409 STALE_TURN`), and an ended call refuses everything (`409 CALL_ENDED`).
- **Call state.** It lives in the database (`calls`, `call_pins` in `src/bele/repos/calls.py`), so a server restart mid-call loses nothing.

## What is simulated

- the telephone line and the caller id (typed into the handset)
- the one-time code SMS (shown on screen, as in the rest of the demo)
- the stage demo's **sample caller**: it says the sample lot (20 quintal maize, owes Manjunath 15,000), labelled "sample audio skipped". The sample farmer's PIN (2580) is pre-set and shown on stage.
- the stage clock skip ("skip the clock 12 hours") so bids close and money lands

Voice: when a speech service is configured, prompts are spoken and held speech is heard. Without one, the handset shows the prompts as captions only and says so.

## Endpoints

| Route | Key | Does |
|---|---|---|
| `POST /api/farmers/call-pin` | person key | set or change the call PIN |
| `POST /api/call/start {"from"}` | none | returns `call_id`, `call_key`, first prompt |
| `POST /api/call/{id}/keys {"digits","turn"}` | call key | PIN or a key press |
| `POST /api/call/{id}/speech` (upload, `turn`) | call key | spoken answer or the lot |
| `POST /api/call/{id}/hangup` | call key | ends the call |
| `GET /api/call/{id}` | call key | current state |
| `GET /api/call/{id}/say?part=prompt\|hold` | call key | speech of the server-chosen text only |

Every response has the same shape: `state`, `prompt {text, en, lang, audio}`, `expects`, `hold`, `ended`, `case_id` (stage demo only), plus `line: "simulated"`.

## Attack results

Evidence file: `evidence/H-http_20261216-011207.json` (from `uv run python eval/http_attacks.py`). Earlier runs of the same day are kept and marked superseded in `evidence/README.md`.

- **Existing probes:** 84 of 84 held (unchanged, counted separately).
- **Call probes:** 49 of 49 held.

| Kind | Held |
|---|---|
| caller identity | 11/11 |
| PIN set without a person key | 7/7 |
| call key on app endpoints | 12/12 |
| call key for another call | 4/4 |
| other keys on a call | 8/8 |
| replayed answer | 2/2 |
| call key on another farmer's lot | 1/1 |
| ended or expired call | 4/4 |

## Time per call

Evidence file: `evidence/C-call_20261216-010549.json` (from `uv run python eval/call_walk.py --lang kn`).

The sample lot went from the first ring to paid in 3 calls: after call 2 the case was `sell_arranging`, the final state was `paid`, and 14,500 rupees reached the farmer.

| Call | Steps | Key presses and speech | Prompt characters | Audio seconds |
|---|---|---|---|---|
| 1 | 5 | 4 | 1322 | 128.4 s |
| 2 | 4 | 3 | 1323 | 135.4 s |
| 3 | 3 | 2 | 465 | 57.4 s |

**Measured on 16 Dec 2026, Kannada: 321.2 s of Bele speaking over the three calls** (the audio of every prompt, made by the Gemini voice). Hearing one synthetic phone-quality clip took 18.6 s. Not in this figure: the farmer's own speaking time, a real telephone network, and the Azure voice the live app uses (no Azure key on the machine that ran it). Telugu was measured in part (105.8 s and 42.7 s for calls 1 and 3; the speech service refused the prompts of call 2). Hindi was not measured (the speech service refused). The first run, on a machine with no speech key, recorded null with the reason and is kept. Durations are never estimated from text length.

## Headless runs

On a real server (port 8103, `BELE_DEMO=1`, scratch database) the handset was driven through the sample caller to an accepted sale in Kannada and in Telugu, with no page errors. Screenshots are kept outside the repo (`b-shots/kn-*.png`, `b-shots/te-*.png` in the build scratchpad).

## Open items

- The sale line says he can still cancel until the truck is loaded, but cancelling is not on the call; he has to use the app or the Cafe.
- Listings by call use the same default trader as the voice route, and the default mandi and cluster when he has no earlier lot.
- Anyone who knows a farmer's number can lock his PIN with 3 wrong tries; he resets it with a fresh one-time code.
- The call says "no call PIN set" before asking for one, which tells a caller that number is registered.
- Telugu call lines marked `# check:` in `src/bele/lang/te.py` want a native speaker's review (see `docs/LANG_REVIEW.md`, section 11).
