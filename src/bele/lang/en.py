"""English: the mirror for the JanAI Cafe operator and the jury (MESSAGES), and, at the end of this file, English as a
farmer language (LANG, in bele.lang.REGISTRY, offered only when BELE_LANGS names "en"). Same keys as every farmer
language. A few mirror keys carry a detail the farmer's line leaves out (the vehicle class, the yearly rate);
bele.lang.EN_ONLY_PLACEHOLDERS lists them, and FARMER_LINES below gives the English farmer his own line for each."""

from bele.lang import Language

CROPS = {"maize": "maize", "onion": "onion", "tomato": "tomato", "potato": "potato", "ragi": "ragi", "tur": "tur"}

MESSAGES = {
    # ---- the read-back before anything is shared
    "consent_heard": "I heard: {qty} quintal {crop}.",
    "consent_moisture": " Moisture {pct}%.",
    "consent_quote": " Your trader quoted you {quote} a quintal.",
    "consent_claim": " {t} has told the JanAI Cafe that you owe him {total}.",
    "consent_agreed": " You owe {t} {total} in all.",
    "consent_dues": (" You owe {t} {principal}, at {rate} rupees per hundred per month, for {months} months. "
                     "With interest that is {total} today."),
    "consent_rate_assumed": " You did not say the interest, so I used {rate} rupees per hundred per month. Tell me if it is different.",
    "consent_book": " If {t}'s book says something different, tell me now.",
    "consent_no_dues": " I have noted that you owe no trader anything.",
    "consent_ask": (" If this is right, shall I ask nearby buyers for prices? They will not get your name, village, phone "
                    "number or what you owe."),
    # ---- the lender: his own question, his own yes
    "ask_tell_trader": ("One more question. Shall I ask {t} himself to confirm what you owe? If I do, then once the other "
                        "prices are in he also gets one chance to pay more than the best of them, and you can sell to him if he "
                        "does. For this, he will know you are taking other prices. If you say no, I tell him nothing now; he "
                        "will know only when his dues reach him from the sale."),
    "last_look_skipped": "All right. I will not tell {t} anything now. I am asking buyers.",
    "trader_agreed": "{t} has confirmed the figure: {total}.",
    "dues_dispute": ("{t}'s book says {his}. You said {mine}. Which amount should the sale pay him? One: your "
                     "figure, {mine}. Two: his figure, {his}. If you say one, the difference is written on the slip "
                     "as disputed and I do not pay it."),
    "dues_dispute_his": "All right. The sale pays {t} his figure, {paying}.",
    "dues_dispute_mine": ("All right. The sale pays {t} {paying}. The further {disputed} he claims is between the two of "
                          "you; it is written on the slip."),
    # ---- the bid round
    "bids_open": "Sent to {n} buyers. I will tell you when the sealed bids are in. No buyer sees another's price.",
    "widened": "Too few bids. I am asking buyers a little further away.",
    # ---- the offers
    "days_same": "the same day",
    "days_in_1": "in {n} day",
    "days_in_n": "in {n} days",
    "first_bank": " The bank loan takes {amount} first.",
    "first_trader": " {t} gets {amount} first.",
    "first_truck": " Truck {amount}.",
    "options_none": "There are no offers right now.",
    "below_min": " (below your minimum)",
    "options_best": "Best offer: {buyer}, {price} a quintal.{first} {in_hand} reaches you, {when}{low}.",
    "options_dues_left": " {left} would still be owed to {t}.",
    "options_others": " Other offers: ",
    "options_other": "{i}. {buyer}, {in_hand} reaches you, {when}{low}.",
    "options_reserve": " None of these reaches the minimum of {reserve} you set. You can still pick one, or say no.",
    "options_matched": " Seeing the other prices, {t} has offered more than the best of them.",
    "options_store": (" If you store, after {days} days you would likely get at least {low} a quintal "
                      "(8 times in 10 within this range). A warehouse loan is available."),
    "options_wait_risky": " Waiting might get more, but the price could also fall. Selling now is the safe choice.",
    "options_sell_now": " Waiting does not look worth it; selling now is better.",
    "options_say_one": " Say one to take it.",
    "options_say_two": " Which one? Say one or two.",
    "options_say_three": " Which one? Say one, two or three.",
    "village_load_1": ("{n} more farmer from your village is selling the same crop. If the lots go to {buyer} on one "
                       "truck, the truck costs you {gain} less, and that much more reaches you."),
    "village_load_n": ("{n} more farmers from your village are selling the same crop. If the lots go to {buyer} on one "
                       "truck, the truck costs you {gain} less, and that much more reaches you."),
    "quote_is_better": ("Note: the {quote} a quintal your own trader quoted leaves you more in hand than any offer here. "
                        "You do not have to take any of these."),
    "dues_not_covered": "Note: you owe {t} {dues}. This sale will not clear all of it; about {carried} stays owed.",
    # ---- his choice, read back for the second yes
    "confirm_sale": ("You chose {buyer}. {qty} quintal at {price}: {gross} in "
                     "all.{first} {in_hand} reaches you, {when}. The truck comes only after "
                     "the buyer's money is in. The crop is weighed and its moisture read at your farm before loading; if that "
                     "differs from what you told me, I read you the new figure before any money moves. Shall I confirm this sale?"),
    "confirm_store_loan_1": ("You chose to store. The crop goes to the warehouse and is pledged for a loan of {loan} at "
                             "about {m} rupee per hundred per month ({r}% a year)."),
    "confirm_store_loan_n": ("You chose to store. The crop goes to the warehouse and is pledged for a loan of {loan} at "
                             "about {m} rupees per hundred per month ({r}% a year)."),
    "confirm_store_trader": " {amount} of it goes to {t} first.",
    "confirm_store_end": (" {to_farmer} reaches you now. The loan and its interest come off the sale later. The JanAI Cafe "
                          "operator signs only as a witness that this was read to you; he does not guarantee the loan. "
                          "Shall I confirm?"),
    # ---- the sale, the money, the truck
    "sale_agreed": ("Sale agreed with {buyer}. He has to pay into settlement {by}. No truck comes until his money is "
                    "in. Until the truck is loaded you can still cancel."),
    "by_today": "today",
    "by_within_1": "within {n} day",
    "by_within_n": "within {n} days",
    "funds_in": "{buyer}'s money is in settlement. Booking the truck now.",
    "payment_chased": "The buyer's money has not arrived, so no truck has been sent. Your crop is with you. Reminder {n} sent.",
    "buyer_did_not_pay": "{buyer} did not pay in, so his offer is dropped. Your crop is still with you.",
    "buyer_backed_out": "{buyer} backed out. Here are the remaining options again; you choose.",
    "sale_cancelled": "The sale to {buyer} is cancelled. Your crop is with you.",
    "offers_expired": "These offers are more than two days old. I am asking buyers again.",
    "clock_morning": "morning",
    "clock_afternoon": "afternoon",
    "clock_evening": "evening",
    "clock_night": "night",
    "clock_time": "{part} {h}:{mm}",
    "truck_booked": "Truck booked ({vehicle}).{when}{extra}",
    "truck_when": " Pickup at {clock}.",
    "truck_shared_1": " Shared with {n} neighbour to cut the cost.",
    "truck_shared_n": " Shared with {n} neighbours to cut the cost.",
    "truck_rebooked": "The truck cancelled. I booked another one; nothing for you to do.",
    # ---- the slip and the payout
    "slip_weighed": "Weighed {weighed} quintal (you said {declared}). ",
    "slip_moisture": ("Moisture read {pct}%: the price is cut {cut}% by the table buyers "
                      "were shown before bidding. "),
    "slip_claim": "The buyer asked for a bigger cut at his gate. It is not applied; the Cafe has it as a dispute. ",
    "slip_total": "Total sale {gross}.",
    "slip_loan": " The warehouse loan with interest, {amount}, is repaid to the bank first.",
    "slip_trader_part": (" {t}'s dues with interest are {dues}. {amount} goes to him from this sale; "
                         "{owed} is still owed."),
    "slip_trader_full": " {t}'s dues with interest, {amount}, are paid first, in full.",
    "slip_after_loan_paid": " The rest of {t}'s dues left after the loan, {amount}, is paid too.",
    "slip_after_loan_owed": " {amount} is still owed to {t}.",
    "slip_disputed": " The further {amount} that {t} claims is disputed and is not paid.",
    "slip_truck": " Truck {amount}.",
    "slip_to_you": " To your account {amount}.",
    "slip_to_you_payee": " To your account {amount} (the account in the name of {payee}).",
    "slip_told": " (When you chose, I said {amount}.)",
    "slip_ask": " Shall I release the money?",
    "payout_held": ("All right, nothing has been paid to anyone. The money is held safely. The JanAI Cafe operator will "
                    "call you. Say yes when you agree."),
    "paid_credited": "{amount} credited to your account.",
    "paid_receipt_full": " {t} has received {amount} and given a receipt that your account is settled in full.",
    "paid_receipt_part": " {t} has received {amount} and given a receipt for it as part payment.",
    "paid_no_receipt": (" {amount} has been sent to {t}. He has not acknowledged it yet; bank reference "
                        "{utr} is your proof, and the Cafe will follow up."),
    "paid_thanks": " Thank you.",
    # ---- storage
    "loan_slip_receipt": "Warehouse receipt {ewr}. Loan of {loan} approved.",
    "loan_slip_trader_part": (" First {amount} goes to {t}. {owed} is still owed to him; it is paid from "
                              "the sale of the stored crop, after the bank."),
    "loan_slip_trader_full": " First {t}'s dues of {amount} are cleared in full.",
    "loan_slip_ask": " You get {amount}. Shall I release it?",
    "stored_owed": ("The crop is safe in the warehouse. {owed} is still owed to the trader and comes off "
                    "the sale. I will tell you when the price is right."),
    "stored_clear": "The crop is safe in the warehouse and the trader is cleared. I will tell you when the price is right.",
    "loan_rejected": "The warehouse loan was declined. Here are the options to sell now.",
    # ---- stops
    "stopped": "I am stopping here and handing over to the JanAI Cafe operator: {reason}.",
    "need_approval": "I need your yes for this ({reason}).",
}


# --- demand view ---
# who needs his crop this week, said once before the consent question. A count by kind; never a name, never a price
DEMAND_MESSAGES = {
    "demand_line_1": "This week {n} buyer within {km} km needs {crop}: {kinds}. Prices come only in the sealed bids.",
    "demand_line_n": "This week {n} buyers within {km} km need {crop}: {kinds}. Prices come only in the sealed bids.",
    "demand_none": ("No buyer within {km} km has posted a need for {crop} this week. I will still ask all nearby "
                    "buyers."),
    "demand_trader_1": "{n} yard trader",
    "demand_trader_n": "{n} yard traders",
    "demand_processor_1": "{n} mill",
    "demand_processor_n": "{n} mills",
    "demand_fpo_1": "{n} farmers' company",
    "demand_fpo_n": "{n} farmers' companies",
    "demand_bulk_1": "{n} bulk buyer",
    "demand_bulk_n": "{n} bulk buyers",
    "demand_retailer_1": "{n} store",
    "demand_retailer_n": "{n} stores",
}
MESSAGES.update(DEMAND_MESSAGES)

# --- call channel ---
# What Bele says only on a phone call (P1-B; the telephone line is simulated in this prototype). The sale itself is
# read with the same sentences as the app above; these are the call's own lines: greeting, PIN, tone, hold, the key
# menus, what is not on the call, goodbye.
MESSAGES.update({
    "call_hello": "Hello, this is Bele. I help you sell your crop.",
    "call_pin": " Please type your {n} digit call PIN on the keypad.",
    "call_pin_wrong": "That PIN is not right. Please type it again.",
    "call_pin_locked": ("After {n} wrong tries the call PIN for this number is now locked. Set a new one at the JanAI Cafe "
                        "with a code sent to your phone, then call again. Goodbye."),
    "call_no_pin": ("No call PIN is set for this number, so I cannot open your sale on a call. Set a PIN at the JanAI "
                    "Cafe or in the Bele app, then call again. Goodbye."),
    "call_not_registered": "This number is not registered with Bele. Please come to the JanAI Cafe. Goodbye.",
    "call_say_lot": ("After the tone, say what you want to sell: the crop, how much, when it is ready, and if you owe a "
                     "trader, how much and at what interest."),
    "call_say_again": "I could not be sure of everything you said. Please say it once more, after the tone.",
    "call_go_cafe": ("I still could not be sure of what you said, so I have listed nothing. Please go to the JanAI Cafe; "
                     "they will help you. Goodbye."),
    "call_hold": "Please hold on, I am listening to what you said.",
    "call_keys_yes_no": " Press 1 for yes, or 2 for no. You can also say it.",
    "call_keys_choose_1": " Press 1 to take it. You can also say it.",
    "call_keys_choose_n": " Press the number of the offer you want, 1 to {n}. You can also say it.",
    "call_repeat": "Sorry, I did not get that. ",
    "call_too_many": "I could not understand, so nothing has been done. Please call again, or go to the JanAI Cafe. Goodbye.",
    "call_wait_bids": (" The buyers' prices take a few hours. Call this number again after that; I will carry on from "
                       "where we stopped. Goodbye."),
    "call_wait_money": " Call this number again later; I will carry on from where we stopped. Goodbye.",
    "call_not_on_call": "For that, please use the Bele app or the JanAI Cafe. Goodbye.",
    "call_store_at_cafe": (" Storing the crop with a warehouse loan is also possible, but that choice is made at the "
                           "JanAI Cafe, not on the call."),
    "call_dispute_cafe": "{t}'s book and your figure are different. Please settle it at the JanAI Cafe. Goodbye.",
    "call_goodbye": " Goodbye.",
})

# --- the levels of the final spec: their sentences live in lang/more/, one file per level ---
from bele.lang import more as _more  # noqa: E402

_more.add_to(MESSAGES, "en")


# --- English as a farmer language (17 Dec 2026): for the jury and for testing, offered when BELE_LANGS names "en" ---
# The farmer reads the same sentences as the mirror above, except the few lines where the mirror carries an
# operator-only detail (bele.lang.EN_ONLY_PLACEHOLDERS): his line drops that detail, exactly as the Kannada one does,
# so every English line he is read carries the same placeholders as his Kannada, Telugu or Hindi line would.
FARMER_LINES = {
    "confirm_store_loan_1": ("You chose to store. The crop goes to the warehouse and is pledged for a loan of {loan} at "
                             "about {m} rupee per hundred per month."),
    "confirm_store_loan_n": ("You chose to store. The crop goes to the warehouse and is pledged for a loan of {loan} at "
                             "about {m} rupees per hundred per month."),
    "truck_booked": "Truck booked.{when}{extra}",
    "loan_slip_receipt": "The warehouse receipt is in; its number is in your SMS. Loan of {loan} approved.",
    "stopped": "I am stopping here. The JanAI Cafe helper will call you.",
    "need_approval": "I need your yes for this. Say 'yes'.",
    # the time the way it is said: "2:20 in the afternoon", not "afternoon 2:20" (the mirror keeps HH:MM)
    "clock_time": "{h}:{mm} in the {part}",
}


def _number_words() -> dict[str, float]:
    """English number words for grounding typed or spoken amounts: one to ninety nine (a two word number such as
    "twenty five" is summed by bele.voice.gemini.numbers_in, and "twenty-five" splits at the hyphen the same way),
    the multipliers, and the half and quarter used for interest."""
    units = ["one", "two", "three", "four", "five", "six", "seven", "eight", "nine"]
    w: dict[str, float] = {u: i + 1 for i, u in enumerate(units)}
    w.update({"ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15, "sixteen": 16,
              "seventeen": 17, "eighteen": 18, "nineteen": 19, "twenty": 20, "thirty": 30, "forty": 40, "fourty": 40,
              "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90})
    w.update(MULTIPLIERS)
    w.update({"half": 0.5, "quarter": 0.25})
    return w


MULTIPLIERS = {"hundred": 100, "thousand": 1000, "lakh": 100000, "lakhs": 100000, "lac": 100000, "crore": 10000000}
DIGIT_MULTIPLIERS = {"thousand": 1000, "lakhs": 100000, "lakh": 100000, "lac": 100000, "crore": 10000000}
DEBT_WORDS = ("owe", "owed", "owing", "loan", "debt", "dues", "borrowed", "udhar", "udhaar")
LISTEN = {"yes": "yes, yeah, ok, okay, right, go ahead, haan", "no": "no, don't, not now", "choose": "one, first, two, second",
          "cancel": "cancel, undo the sale", "interest": "'two rupees interest'", "half": "'two and a half'", "bag": "bag"}
TAP_WORDS = {"yes": "Yes", "no": "No", "store": "Store it in the warehouse", "payout": "Yes, send it", "cancel": "Cancel",
             "confirm": "Yes, confirm", "mine": "The amount I said", "his": "The amount he said"}

LANG = Language(
    code="en", name="English", name_en="English", script="Latin", script_range=("a", "z"),
    digits="0123456789", region="India", mix="Kannada, Telugu or Hindi",
    number_words=_number_words(), multipliers=MULTIPLIERS, digit_multipliers=DIGIT_MULTIPLIERS, debt_words=DEBT_WORDS,
    listen=LISTEN, crops=CROPS, names={}, tap_words=TAP_WORDS,
    speech_locale="en-IN", voice="en-IN-PrabhatNeural", alt_voice="en-IN-NeerjaNeural", voice_env="AZURE_SPEECH_VOICE_EN",
    messages={**MESSAGES, **FARMER_LINES}, fold=True,
)
