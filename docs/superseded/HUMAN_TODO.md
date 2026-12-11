# What only people can do (and how each result feeds back)

Code cannot talk to a farmer, a trader, a buyer or the mentor. The jury review of 9 Dec says the same thing in its last line: with real conversations Bele moves up; without them a weaker build with one real pilot beats it. Nothing below has been done yet. Nothing in the repo, the deck, the films or the form claims it has.

Order is by value for the 15 Dec submission, then the 27 Dec finale.

## Before 15 Dec (submission)

| # | Do this | Exactly how | Where the result goes |
|---|---|---|---|
| H1 | **Fill the two brackets in field 7** | `../../docs/MENTOR_AND_SUBMIT.md` section C: `[crops]` and `[district or region]` with what the family actually grows and where. If it is not maize near Davangere, say so plainly; the text already says the prototype is built on maize data from the Davangere cluster | Field 7 of the form |
| H2 | **Five farmers, by phone, this week** | Through the family. Ask the brief's six questions: where did you sell last season and why there; how did you learn the day's price; do you owe the trader and does that decide where you sell; what storage is near you and what does it cost; how much spoiled last harvest; would you wait if you could borrow against the stored crop. Add two of ours: "what did your trader quote, and what did you hear others got that day?" and "would you want him told that you are asking other buyers?" Write the answers down the same day. Ask each person whether you may use their first name, village and one sentence | A new section "What we heard" in `docs/JURY_QA.md`; one line each in field 7 (only people who said yes to being named); the tied-sale gap in `PARAMETERS.md` gets its first real numbers |
| H3 | **Two lenders (commission agent or village trader)** | Ask: "If a farmer's crop is sold to someone else and you get your principal and interest the same day, with a receipt, do you still lend to him next June?" "Would you confirm the amount he owes if an app asked you?" "Is the man who lends the same man who buys, or is the lot tendered at your shop?" | `docs/JURY_QA.md` "The trader he owes will just refuse"; `GAPS.md` next-season credit row; deck slide 9 |
| H4 | **One buyer (feed mill, starch unit or FPO)** | Ask: "Would you bid on 20 quintal you have not seen, on a moisture reading taken at the farm?" "Would you pay into an escrow before lifting?" "What is the smallest lot you care about?" "What moisture cut per point do you use?" | `constants.py` `MOISTURE_CUT_PER_POINT` (now an assumption); `BUSINESS.md` kill tests; `GAPS.md` pooling row |
| H5 | **Mentor** | Send the email in `MENTOR_AND_SUBMIT.md` section A after the YouTube link exists. Do not write anything about his view until he has replied | One sentence in field 7, only if he replies before submission |
| H6 | **A native Kannada reader goes through every line Bele says** | Run the app, play one sale and one store, read each bubble. Also read the number-word list in `src/bele/voice/gemini.py` (`_kn_number_words`). Note any line that sounds wrong or stiff | Fix the template in `src/bele/agent/messages.py`; rerun `uv run pytest -q`; recapture the films only if a line on screen changed |
| H7 | **Record one real voice note for the film** | A family member says the sample lot in their own words on a phone: crop, quantity, who they owe, how much, the interest, since when, what the trader quoted. Save as `video/bele-demo/assets/audio/farmer_real.m4a`. Get their consent to use their voice in a public film | Replace `farmer_note.wav` in `gen.py` (one line), re-render, and change the film's label from "test voice (synthetic)" to "a farmer's own voice note" |
| H8 | **Upload the demo film to YouTube as Unlisted** | `video/Bele_demo.mp4` | Field 11; mentor email |
| H9 | **Deck: look at every slide once in Canva** | Design DAHdJs1EOoQ. Check nothing overflows after the text changes | `docs/Bele_Tech4Bharat_2026.pdf` re-export if anything moved |
| H10 | **Dhanyatha submits** | `MENTOR_AND_SUBMIT.md` section D checklist | |

## Before 27 Dec (finale)

| # | Do this | Why | Where the result goes |
|---|---|---|---|
| H11 | **Slip audit: 20 to 30 real recent sales** | For each: the trader's price, every deduction on the patti, the day paid, and that day's yard price for the same crop. This is the measurement the whole thesis rests on and nobody has it | A table in `evidence/` and the one slide that would win the room. Until then the deck says "not measured" |
| H12 | **20 or more real voice notes, some noisy** | The voice test audio is synthetic speech, made and heard by the same vendor. Put recordings in `eval/human_voice/` with a truth file; score with `eval/voice_eval.py` | README Voice row, CLAIMS L12. Report accuracy on the debt fields separately |
| H13 | **A legal read, one hour with someone who knows Karnataka agri trade** | Four questions in `docs/BUSINESS.md` "Law and licences": trade outside the yard, holding buyers' money, collecting an informal lender's interest, sourcing loans | `BUSINESS.md`; `JURY_QA.md` |
| H14 | **One bank, society or FPO on who would hold the money for two days** | Bele must not hold money itself | `BUSINESS.md` |
| H15 | **data.gov.in key for fresh prices and one more storable crop** | Prices end June 2017; onion is where waiting sometimes pays | Rerun `eval/forecast_backtest.py` and `eval/replay_where_when.py` |

## Things a human should know before speaking for Bele

- The headline gain is **Rs 16 to Rs 37 a quintal on realistic assumptions, up to Rs 72 as a hindsight bound, median zero**. Say it that way.
- Bele never advised waiting on the held-out years. The store path in the demo is a real path, not evidence that waiting pays.
- Four situations are not handled and are recorded as failures in our own suite: a plausible mishearing, a debt nobody declares, a buyers' ring, a coerced yes.
- The moisture cut (1.5% a point) and the tractor cost (Rs 25 a quintal) are assumptions.
