# Gaps (parked, with why)

## Needs a team decision or account (cannot be done by the build alone)

| Gap | Why parked | What unblocks it |
|---|---|---|
| Fresh prices (2024 to 2026), onion and tomato | Mirror ends June 2017; data.gov.in needs a registered key | A team member registers on data.gov.in (free) |
| Full voice eval (30 notes) | Gemini TTS daily quota hit while generating test audio | Rerun after the quota resets: `uv run python eval/voice_eval.py` (cached audio is reused) |
| Human voice recordings | Synthetic speech is cleaner than a farmer on a phone | 10 to 20 real Kannada notes from family or a village visit, with consent |
| Public hosting | Needs an account choice (free tier) and a decision to expose the Gemini key server-side | Pick host; key stays server-side only |
| Lyzr (named in the idea form) | Not used: the orchestrator is our own state machine with approval gates, which is what the harness verifies | Decide whether to drop it from the form answers or wrap one step in it |
| Sarvam / AI4Bharat speech (named in the idea form) | Gemini used for both listening and speaking | Same: update form wording or add as an alternate provider |

## Tier 2 (only after Tier 1 is green)

- Real WhatsApp channel (Business API needs a verified number).
- IVR for feature phones.
- 3G throttle test and an offline queue for voice notes (L13).
- Self-host the Anek Kannada font (Google Fonts adds a third-party request and weight on slow networks).
- Cafe operator creates a listing for a walk-in farmer, with the farmer's spoken consent recorded (L14).
- Speech-to-text error on the public IndicVoices Kannada set.
- Ask the farmer what his trader quoted and log it beside the best bid (measures the debt discount). Today the trader's own quote in the last look is simulated as 93% of the best bid, or the farmer's reserve.
- Flag a number misheard as another plausible number ("20 heard as 25", scenario S22). Today only the read-back before consent catches it.
- Leftover dues after a sale carry no further interest in the slip; the real arrangement with the trader decides that.
- Collusion among real licensed buyers is not detected; the Cafe's onboarding is the identity check.
- Demo mode hands the Cafe key to the one demo screen. Real deployments run without `BELE_DEMO`.
- Postgres instead of SQLite (the store is behind one interface; SQLite is enough for a prototype).
- Field test with farmers near Davangere.

## Known limits we accept for the prototype

- Buyers, trader, truck, warehouse, lender and settlement are simulated. Every response is labelled.
- Distances are straight-line × 1.3 road factor, not routed.
- One crop (maize) has real forecast and replay numbers. Onion, potato, ragi, tur and tomato run end to end on illustrative prices, labelled as such.
- On the held-out years Bele never advised waiting. The demo forecasts from the last real week in the data (June 2017, shown as "as of" on screen), where the calibrated range happens to clear the bar for some lots. The store path is shown because it is a real path (receipt, co-signed loan, trader cleared first), not because waiting usually pays.
