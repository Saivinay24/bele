# Call Bele from the app (levels/voicecall)

A live voice call with the Bele voice agent, from the farmer's own phone, in Kannada, Telugu, Hindi or English. Real audio and a real model (Lyzr Voice, realtime engine `openai/gpt-realtime-2.1`, over LiveKit WebRTC). There is no telephone number: the phone line stays simulated (`api/call.py`, `docs/CALL_CHANNEL.md`).

## What happens

1. On Home, the farmer taps **Talk to Bele**. He is signed in (his number proved by a one-time code), so Bele knows who is calling.
2. The server starts the Lyzr session with `POST /v1/sessions/start` and the agent id. It sends Lyzr only an opaque id: a keyed hash of his farmer id, never his name, number or farmer id. The Lyzr key never leaves the server. The browser gets the room URL, a short-lived token, his language and the time limit, and nothing else.
3. The agent greets him in Kannada and replies in whatever language he speaks. It explains how Bele works using only our reviewed facts (the sealed round, money in hand, the deposit, market price, the Cafe), then asks for the crop, the quantity, when it is ready and whether he owes a trader.
4. He hangs up and taps **Fill my sale from this call**. Only **his own lines**, as the call transcribed them, go to `POST /api/voicecall/listing`.
5. The server reads them with the same listening rules as a voice note (`call_listing_prompt`, the same schema) through the AI door (Lyzr `bele-seller` when `BELE_LYZR=1`, otherwise Gemini). Every field must point to the exact words it came from, and those words must be in **his lines as the server received them**, not in the model's copy of them. Every figure must be in its span, and number words count (Telugu ముప్పై is 30).
6. A draft the checks are sure of goes to the same one-line read-back and his own **Yes** as typing. Anything unsure (a quantity not found, a debt word) opens the form with that field highlighted. **The call lists nothing.**

## Rules the agent is given (Lyzr Studio, agent "Bele Phone Line", id `6b262ab4493709a478c89446`)

- Never says a price, rate, amount, date or number of buyers he did not say himself.
- Never says a sale or auction has started. Never promises a buyer, a price or a payment day.
- Never tells him to sell, hold, accept or reject.
- Never asks for Aadhaar, a bank account, an OTP, a PIN or a password, and stops him if he starts to give one.
- Never asks for his name, number or village (the app already knows who he is).
- Sends anything outside selling a crop to the JanAI Cafe.

These are instructions to a model, not code checks. What code guarantees: nothing he says on the call is listed without the checks above and his own Yes, and the model never gets his identity.

## Endpoints

| Endpoint | Who | What |
|---|---|---|
| `POST /api/voicecall/session` | his verified number | starts a call: room URL, token, language, minutes |
| `POST /api/voicecall/end` | his verified number | ends **his own** call (404 for anyone else's room) |
| `POST /api/voicecall/listing` | his verified number | his lines from the call into the listing drafts, checked |

Limits (`levels/voicecall/params.py`): 6 calls an hour per farmer, one open call per farmer (a new call closes his old one), 15 minutes per call, 4,000 characters of his lines.

## Setting

`LYZR_API_KEY` and `BELE_VOICE_AGENT_ID` in the environment. Without them the button answers "the call could not start" and the server says `VOICE_AGENT_OFF` (503). The WebRTC client loads only when Home shows the card (a separate 158 kB gzip chunk).

## A real phone number, later

Lyzr Voice does not sell numbers. Its Telephony page connects your own Telnyx, Twilio or Plivo account, or a SIP trunk, and assigns a number to a voice agent (inbound and outbound). The identity design for that line already exists in Bele's simulated phone line: the farmer sets a 4-digit call PIN once (in the app, or at the JanAI Cafe with an operator), proved by a one-time code to his own number. A call opens his sale only with caller id plus that PIN **typed on the keypad**, never spoken, and 3 wrong tries lock it. Bele never asks for an OTP on a call. Not built yet: the carrier account, keypad (DTMF) entry through Lyzr Voice, and the agent calling Bele's endpoints as tools.

## Measured (19 Dec 2026, local, live Lyzr)

- Session start and end from the server: room, LiveKit URL and token returned.
- Browser call from Home: joined the room, the agent's Kannada greeting arrived live as transcript. (The test browser blocks the microphone, so the farmer side was not heard there. Vinay tested the agent by voice in Lyzr's Playground and it spoke Telugu well.)
- Fill from call lines, live `lyzr:openai/gpt-4o`: Kannada "20 quintal maize, ready next week" read as maize, 20, ready next week, nothing unsure. Telugu "thirty quintal onions" in words read as onion, 30, nothing unsure.

## Open items

- The farmer side of a real call (his speech heard by the agent and transcribed) has been tried only in Lyzr's Playground, not through the app on a phone yet.
- The cost per call minute in Lyzr credits is not measured yet.
- A "no loan" said on the call trips the debt-word check and opens the form instead of the one-tap read-back (same careful rule as a voice note).
