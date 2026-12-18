# Bele farmer and cafe hunt

Local branch `hunt/opus`, 18 December 2026. 10 bugs fixed in 7 commits, merged into main. Driven in the browser pane (DOM and text reads, mobile viewport) and with curl against port 8301.

## Findings

| # | Where | What the user saw | Fix | Test |
|---|---|---|---|---|
| 1 | agent `_on_bidding`, seller `bargain.py` | A 0.5 qtl tomato lot was offered as "Rs 0 in your hand", confirmed, paid and loaded. Settlement refused it only after pickup | Offers that pay less than the truck costs are dropped at round close. When none are left the case stops before any truck or money moves, with `seller_truck_over_sale` in 4 languages | 2 tests in `tests/test_agent.py`, fail without the fix |
| 2 | `Phone.tsx` | Enter on the typed sale line hid the tab bar for good | A watchdog leaves typing mode once no box has focus | browser |
| 3 | `Phone.tsx` | "I owe a trader" sent an empty lender name, a 422 dead end | Fills the prototype lender; blank amount and months are marked unconfirmed | curl and browser |
| 4 | `LoginFarmer.tsx`, `Phone.tsx` | Grey Sign in and "Correct, go ahead" gave no reason | `login_fill_hint` and `form_fill_hint` say what is empty (4 tables) | browser |
| 5 | `Phone.tsx dec()` | "1.2.3" silently read as no number | Keeps only the first decimal point | browser |
| 6 | `FarmerStart.tsx` | Home's one-tap Yes approved a Cafe-recorded debt the farmer never heard | A lot with dues opens the sale chat, which reads the debt and waits | browser (Rs 8,000 debt) |
| 7 | retention `agenda.py` | kn/te/hi alerts printed "Honnali" and an English price-source note | Both come from `ret_mandi_*` and `ret_src_illustrative` keys | `test_alert_price_line_is_in_the_farmer_language` |
| 8 | `FarmerKit` ErrLine, `FarmerAsk` | Raw server English over stale rows on Prices, Plans, My crops and Ask | 400/422 become `err_check_input`, stale data cleared, date picker bounded | browser (kn) |
| 9 | `Call.tsx` PIN sheet | A weak PIN like 1234 showed the English refusal | Server error codes map to the farmer's language | API returns WEAK_PIN |
| 10 | seller `ask.py` | "onion price" on a maize lot gave the maize figure with no crop named and Davangere in Latin letters | Crop named in all 4 templates, mandi in his script | `test_price_answer_names_the_crop_and_the_mandi_in_his_script` |

## Driven and found fine
OTP with Devanagari digits; full API sales (kn 20 qtl to paid; hi tur 9,999 qtl part sale to paid); lot fuzzing (1e5, NaN, Infinity, bad crop, mandi, lang, odd dues) all 422; operator routes (transporters, advances, claims, buyers, accounts, ring flags, quality review, escrow, AI usage, research run), unknown ids 404; retention routes and Prices math. No 500s found.

## Found, not fixed
- Worktree had no `data/raw`, so bids used the illustrative maize price (~Rs 1,650) while receipt, Prices and Ask used the snapshot (~Rs 3,150). Check on the VM before the demo.
- Advance read-back can say "for 0 months".
- Sale-line crop matching uses substrings ('tur' in "future"); "50 bags of 50 kg" reads as 0.5 qtl (farmer is asked to confirm).
- 5xx error lines still English. "0 days old" on fresh data. Rare English hint "This lot was listed from another phone...".
- Agenda shows a maize crop in "selling" because a draft case exists.
- "Sign out" on the sign-in screen (known). Cafe screen English by design.

## Could not test
Real SMS, payouts, live feeds, real microphone; screenshots (pane hidden).

## Outside the split
No buyer or transporter files edited. Fix 1 changes which bids can win; buyer bidding should be re-driven.
