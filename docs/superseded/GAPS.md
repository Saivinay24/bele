# Gaps (parked, with why)

Rewritten 9 Dec 2026 after a blind jury review (`../docs/JURY_REVIEW_FABLE.md`). What code could fix is fixed (`docs/FIX_REPORT_2026-12-09.md`). This file is what is left.

## Not solved. Code cannot solve these alone

| Gap | Why it matters | What exists today | What would close it |
|---|---|---|---|
| **Next-season credit** | A lender paid off in November may not advance seed in June. Freedom for one harvest is not freedom | A dated record of the sale and the lender's receipt, which a bank or society can read. The farmer can also keep the lender in: the last look is his to allow | A lender, society or FPO willing to give input credit against that record. Ask real lenders first (HUMAN_TODO H3) |
| **Who holds the money** | Collecting from a buyer and splitting to three payees is escrow or payment aggregation. Bele must not hold money | Settlement is simulated and labelled | A bank or licensed escrow partner |
| **Law and licences** | Four open questions: trade outside the yard under Karnataka's APMC law as it stands; holding buyers' money; a platform that pays an informal lender his interest; a fee for sourcing loans | Written out in `docs/BUSINESS.md` "Law and licences". No legal opinion has been taken | One hour with counsel (HUMAN_TODO H13) |
| **Same-day cash** | The lender pays on the day. Three of the simulated buyers pay in 2 to 14 days, and the truck waits for their money | Pay day is on every offer and priced into the ranking | A partner who advances against money already in escrow |
| **The size of the tied-sale gap** | The thesis says the debt costs him money. No public dataset measures it and neither have we | The instrument: he is asked what his trader quoted, and each lot logs it beside the best take-home | Real lots, or a slip audit of past sales (HUMAN_TODO H11) |
| **A debt nobody declares** (S48) | The farmer can list with no dues and keep the sale | The read-back says "you owe no trader anything" aloud; a lender can lodge a claim through the Cafe and it is put to the farmer (S47) | Lenders actually using the claim route |
| **A buyers' ring** (S51) | Six repeat buyers in a taluk can bid low together | A floor, not a detector: his own trader's quote and his stated minimum; he is told when no offer beats them | Bid history across lots, published match rates, buyers from outside the taluk |
| **A coerced yes** (S52) | Someone stands next to him | Two-step choice, cancel until loading, hold at the slip | A private call-back to his own number (needs telephony) |
| **A plausible mishearing** (S22) | "20" heard as "25" passes every check | The read-back | A second listen on numbers, or a spoken digit-by-digit confirm |
| **Small lots** | Feed mills and starch units buy truckloads. A firm bid on 20 quintal unseen is an assumption | Shared trucks; moisture and grade on the listing; fixed terms shown before bidding | Pooling village lots to a truckload before the auction, through an FPO or the Cafe. Not built |
| **Warehouse loan on 20 quintal** | Handling, travel, minimum lot rules and booking cost may make it unworkable. On real data Bele never advised storing | The path exists and is tested with a simulated warehouse and bank | One lender saying what the smallest lot is |

## Needs a team decision or account

| Gap | Why parked | What unblocks it |
|---|---|---|
| Fresh prices (2024 to 2026), onion and tomato | Mirror ends June 2017; data.gov.in needs a registered key | A team member registers on data.gov.in (free) |
| Human voice recordings | Synthetic speech is cleaner than a farmer on a phone, and the same vendor speaks and listens | 20 real Kannada notes with consent (HUMAN_TODO H12) |
| Phone-call channel (missed call, call back, IVR with speech), WhatsApp voice | Needs a telephony or WhatsApp Business number. The web page is the Cafe's screen and the smartphone farmer's; the farmer without a smartphone is not served yet | Pick a provider. The turns are already one question each, spoken, which is the shape a call needs |
| Real SMS | One-time codes and written slips are simulated | An SMS gateway account; implement `send` in one class (`api/app.py` `SimulatedSms`) |
| Public hosting | Needs an account and a decision to expose the Gemini key server-side | Pick host; key stays server-side only |
| Lyzr, Sarvam, AI4Bharat (named in the idea form) | Not used: our own state machine, and Gemini for speech | Said so in the prototype form |

## Tier 2

- Cancel when the truck is already shared with a neighbour (today the Cafe handles it by phone).
- A fee for a farmer who cancels after the buyer has paid in. Today it is free, which a real buyer will not accept.
- More than one lender per farmer, and lenders other than the one simulated (`T01`).
- Leftover dues after a sale carry no further interest on the slip.
- Self-host the speech models (cost, data residency; today the voice note goes to Google, and the phone says so before he records).
- Offline queue for voice notes, 3G throttle test, self-hosted font.
- Speech-to-text error on the public IndicVoices Kannada set.
- Postgres instead of SQLite (the store is behind one interface).

## Known limits we accept for the prototype

- Every counterparty is simulated and labelled: buyers, lender, truck, weighbridge and moisture meter, warehouse, bank, settlement, SMS.
- The simulated buyers do not change their bids when a last look applies. We have no data on how much a last look shades real bids, so we did not invent an effect. The farmer can switch the last look off.
- The moisture cut (1.5% of price per point above 14%) and the tractor cost to the home mandi (Rs 25 a quintal) are assumptions.
- Distances are straight-line × 1.3, not routed.
- One crop (maize) has real forecast and replay numbers. The other five run end to end on illustrative prices, labelled.
- The demo forecasts from the last real week in the data (June 2017), where the range happens to clear the bar for some lots. The store path is shown because it is a real path, not because waiting usually pays.
