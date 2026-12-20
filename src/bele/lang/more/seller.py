"""Sentences of the seller agent level (L2: bele/levels/seller): the message to traders, the one counter-ask, the
standby, the steps the agent took, the Fair Price Receipt's reasons and the answers to his own questions.

Machine drafted on 16 Dec 2026 in Kannada, Telugu and Hindi; no native speaker has checked any of them. Every key
is listed on docs/LANG_REVIEW.md (stage 13). Figures in {braces} are filled by code, never by a language model.
The `seller_kw_*` entries are not sentences: they are the words the fallback (no AI key) listens for in a typed
question, separated by spaces, to pick one of the fixed intents.
"""

EN = {
    # to traders: model-worded when the AI is live, this template otherwise. Never the farmer's name, village,
    # phone, dues, lender or his trader's quote
    "seller_outreach_msg": ("Bele, for a farmer near {area}: {crop}, {qty} quintal for sale. Sealed bids close at "
                            "{closes}. Send your price per quintal on Bele, or reply to this message."),
    "seller_bargain_msg": ("Bele, about the {crop} lot of {qty} quintal near {area}: your bid is below the "
                           "farmer's price. Can you come up to {ask} a quintal? Reply yes, or with your best price. "
                           "This is the only ask."),
    # to the farmer
    "seller_bargain_told": "No offer reached your price, so I asked the {n} best buyers once to come up. {raised} raised their price.",
    "seller_standby": ("{buyer} is next: {price} a quintal, still open until {until}. Say yes to sell to him, or "
                       "choose another offer."),
    "seller_why_best": "{buyer} leaves the most in your hand after the truck, the wait for payment and the fees: {in_hand}.",
    "seller_why_match": "{buyer} is your own trader. He beat the best open offer, so you keep at least as much: {in_hand}.",
    "seller_why_none": "You have not chosen a buyer yet. The offers are ranked by what reaches your hand.",
    "seller_truck_over_sale": "Every offer is less than the truck costs to carry {qty} quintal, so nothing would reach your hand. I have not sold it; the crop stays with you.",
    # the steps the agent took
    "seller_step_listed": "Your lot was written down: {crop}, {qty} quintal.",
    "seller_step_yes": "You said yes.",
    "seller_step_yes_checked": "Your yes was checked against this lot and this amount.",
    "seller_step_dues": "Your dues were noted.",
    "seller_step_lender": "Your lender was asked.",
    "seller_step_lender_answer": "Your lender answered.",
    "seller_step_demand": "Bele counted who needs this crop near you this week.",
    "seller_step_invited": "Bele invited {n} buyers near you to a sealed bid round.",
    "seller_step_outreach": "Bele sent a message to {messages} buyers and called {calls} who did not answer.",
    "seller_step_bid": "A buyer sent a sealed bid.",
    "seller_step_bid_gone": "A buyer took back his bid.",
    "seller_step_ranked": "The bids were ranked by what reaches your hand.",
    "seller_step_quote": "Your own trader's quote was put beside the best offer.",
    "seller_step_bargain": "Bele asked the best buyers once to come up to your price.",
    "seller_step_bargain_reply": "A buyer answered the ask.",
    "seller_step_options": "The offers and the price range were read to you.",
    "seller_step_choice": "You chose.",
    "seller_step_money": "The buyer was asked to pay into settlement.",
    "seller_step_money_in": "The buyer's money reached settlement.",
    "seller_step_refund": "The buyer's money went back to him.",
    "seller_step_truck": "A truck was arranged.",
    "seller_step_truck_gone": "The truck was cancelled.",
    "seller_step_weighed": "The crop was weighed and checked at your farm gate.",
    "seller_step_slip": "Your slip was drawn up.",
    "seller_step_paid": "The money was paid out.",
    "seller_step_sms": "A written copy was sent to your phone.",
    "seller_step_store": "A warehouse and loan step.",
    "seller_step_problem": "Something went wrong, and Bele handled it.",
    "seller_step_back": "The choice came back to you.",
    "seller_step_standby": "The next best offer was put to you.",
    "seller_step_stopped": "Bele stopped and handed the lot to you and the Cafe.",
    "seller_step_other": "Bele recorded a step.",
    # answers to his own questions
    "seller_ans_unknown": ("I did not understand that question. You can ask about your offers, your lot, the market "
                           "price, the price range ahead, your dues, your payment, or who needs your crop."),
    "seller_ans_no_lot": "You have no lot on Bele yet.",
    "seller_faq_modal": ("A market price is the price at which most lots sold that day in that mandi. It is not an "
                         "offer to you. What reaches your hand after the truck cost is shown with every offer."),
    "seller_faq_how_sale": ("First tell Bele about your crop by voice. Bele reads it back, and nothing happens until "
                            "you say yes. Then buyers bid in a sealed round, and which offer to take is your choice."),
    "seller_faq_deposit": ("Before the truck comes, the buyer pays a deposit. It is released only after your crop is "
                           "weighed and you agree. In this demo there is no real bank."),
    "seller_faq_in_hand": ("Bele shows every offer as the money that reaches your hand after the truck cost, not only "
                           "as a price per quintal. That way you can compare offers fairly."),
    "seller_faq_sealed": ("In a sealed round each buyer gives one price without seeing the others. Nobody sees the bids "
                          "until the round closes, so buyers cannot agree among themselves to keep the price low."),
    "seller_faq_cafe": ("The JanAI Cafe helpers can help you in person: read an offer to you or fill a form. But only "
                        "your own yes counts."),
    "seller_faq_outside": ("Bele has no answer for that here; Bele helps you sell your crop. For that, ask at the "
                           "JanAI Cafe."),
    "seller_faq_store": ("If waiting looks worth it, Bele can put your crop in a government-registered warehouse and get "
                         "you a bank loan on it, so your trader is paid and you are not forced to sell. Bele offers this "
                         "next to your offers, only when even the low end of the price range beats today after all costs. "
                         "In this demo the warehouse and the bank are simulated."),
    "seller_ans_price_day": "Price of {crop} at {mandi}: {price} a quintal, reported on {day}.",
    "seller_ans_price_est": ("Price of {crop} at {mandi}: about {price} a quintal on {day}. {mandi} did not report that "
                             "day, so this is worked out from nearby mandis."),
    "seller_ans_status": "Your lot: {last}",
    "seller_ans_best": "Best offer: {buyer}, {price} a quintal. {in_hand} reaches you.",
    "seller_ans_sealed": "The bids are sealed until the round closes at {closes}.",
    "seller_ans_no_offer": "There is no offer on your lot yet.",
    "seller_ans_price": "Market price of {crop} at {mandi}: {price} a quintal, week of {week}. This is a dated snapshot, not today's price.",
    "seller_ans_no_price": "Bele has no market price for this crop.",
    "seller_ans_forecast": ("In {weeks} weeks the price may be between {low} and {high} a quintal. Ranges like this "
                            "held {held} times in 100 in the past."),
    "seller_ans_no_forecast": "There is no price range for your lot yet.",
    "seller_ans_dues": "Your dues to {lender}: {total} today, as you said them.",
    "seller_ans_no_dues": "You told Bele of no dues.",
    "seller_ans_paid": "Paid: {amount} reached your account.",
    "seller_ans_not_paid": "Not paid yet.",
    "seller_ans_demand": "{n} buyers near you need {crop} this week.",
    "seller_ans_hear_fallback": "Without the AI I cannot hear a spoken question. Please type it.",
    # words the fallback listens for (not sentences)
    "seller_kw_best": "offer offers bid bids best buyer highest",
    "seller_kw_status": "status lot where stage happening update",
    "seller_kw_price": "price rate market mandi today modal",
    "seller_kw_forecast": "forecast future range later wait store weeks",
    "seller_kw_dues": "dues debt loan owe lender interest",
    "seller_kw_paid": "paid payment money account payout",
    "seller_kw_demand": "need needs demand who wants",
    # a no at the read-back: nothing is shared; the form opens with the lot to put right
    "seller_draft_no": "Nothing has gone to any buyer. Fix what is wrong below, and I will read it back to you again.",
}

KN = {
    "seller_outreach_msg": ("ಬೆಲೆ, {area} ಹತ್ತಿರದ ಒಬ್ಬ ರೈತರಿಗಾಗಿ: {crop}, {qty} ಕ್ವಿಂಟಾಲ್ ಮಾರಾಟಕ್ಕಿದೆ. ಮುಚ್ಚಿದ ದರ "
                            "{closes}ಕ್ಕೆ ಮುಗಿಯುತ್ತದೆ. ಕ್ವಿಂಟಾಲಿಗೆ ನಿಮ್ಮ ದರವನ್ನು ಬೆಲೆಯಲ್ಲಿ ಕಳಿಸಿ, ಅಥವಾ ಈ ಸಂದೇಶಕ್ಕೆ ಉತ್ತರಿಸಿ."),
    "seller_bargain_msg": ("ಬೆಲೆ, {area} ಹತ್ತಿರದ {qty} ಕ್ವಿಂಟಾಲ್ {crop} ಬಗ್ಗೆ: ನಿಮ್ಮ ದರ ರೈತರ ದರಕ್ಕಿಂತ ಕಡಿಮೆ ಇದೆ. "
                           "ಕ್ವಿಂಟಾಲಿಗೆ {ask}ಗೆ ಏರಿಸಬಹುದೇ? ಹೌದು ಅಥವಾ ನಿಮ್ಮ ಅತ್ಯುತ್ತಮ ದರ ಕಳಿಸಿ. ಇದು ಒಂದೇ ಕೇಳಿಕೆ."),
    "seller_bargain_told": "ಯಾವ ದರವೂ ನಿಮ್ಮ ದರ ತಲುಪಲಿಲ್ಲ, ಹಾಗಾಗಿ ಉತ್ತಮ {n} ಖರೀದಿದಾರರನ್ನು ಒಮ್ಮೆ ದರ ಏರಿಸಲು ಕೇಳಿದೆ. {raised} ಜನ ದರ ಏರಿಸಿದರು.",
    "seller_standby": ("ಮುಂದಿನವರು {buyer}: ಕ್ವಿಂಟಾಲಿಗೆ {price}, {until} ವರೆಗೆ ತೆರೆದಿದೆ. ಅವರಿಗೆ ಮಾರಲು ಹೌದು ಎನ್ನಿ, "
                       "ಅಥವಾ ಬೇರೆ ದರ ಆರಿಸಿ."),
    "seller_why_best": "ಲಾರಿ, ಹಣಕ್ಕಾಗಿ ಕಾಯುವಿಕೆ ಮತ್ತು ಶುಲ್ಕದ ನಂತರ {buyer} ಅವರಿಂದ ನಿಮ್ಮ ಕೈಗೆ ಹೆಚ್ಚು ಬರುತ್ತದೆ: {in_hand}.",
    "seller_why_match": "{buyer} ನಿಮ್ಮದೇ ವ್ಯಾಪಾರಿ. ಉತ್ತಮ ತೆರೆದ ದರಕ್ಕಿಂತ ಹೆಚ್ಚು ಕೊಟ್ಟರು, ಹಾಗಾಗಿ ನಿಮಗೆ ಕನಿಷ್ಠ ಅಷ್ಟೇ ಉಳಿಯುತ್ತದೆ: {in_hand}.",
    "seller_why_none": "ನೀವು ಇನ್ನೂ ಖರೀದಿದಾರರನ್ನು ಆರಿಸಿಲ್ಲ. ದರಗಳನ್ನು ನಿಮ್ಮ ಕೈಗೆ ಬರುವ ಹಣದ ಪ್ರಕಾರ ಜೋಡಿಸಲಾಗಿದೆ.",
    "seller_truck_over_sale": "{qty} ಕ್ವಿಂಟಾಲ್ ಸಾಗಿಸುವ ಲಾರಿ ಖರ್ಚಿಗಿಂತ ಎಲ್ಲ ದರಗಳೂ ಕಡಿಮೆ ಇವೆ, ನಿಮ್ಮ ಕೈಗೆ ಏನೂ ಬರುವುದಿಲ್ಲ. ನಾನು ಮಾರಿಲ್ಲ; ಬೆಳೆ ನಿಮ್ಮ ಬಳಿಯೇ ಇದೆ.",
    "seller_step_listed": "ನಿಮ್ಮ ಬೆಳೆ ಬರೆದುಕೊಳ್ಳಲಾಯಿತು: {crop}, {qty} ಕ್ವಿಂಟಾಲ್.",
    "seller_step_yes": "ನೀವು ಹೌದು ಎಂದಿರಿ.",
    "seller_step_yes_checked": "ನಿಮ್ಮ ಹೌದನ್ನು ಈ ಬೆಳೆ ಮತ್ತು ಈ ಮೊತ್ತಕ್ಕೆ ಹೊಂದಿಸಿ ನೋಡಲಾಯಿತು.",
    "seller_step_dues": "ನಿಮ್ಮ ಬಾಕಿ ಬರೆದುಕೊಳ್ಳಲಾಯಿತು.",
    "seller_step_lender": "ನಿಮ್ಮ ಸಾಲ ಕೊಟ್ಟವರನ್ನು ಕೇಳಲಾಯಿತು.",
    "seller_step_lender_answer": "ನಿಮ್ಮ ಸಾಲ ಕೊಟ್ಟವರು ಉತ್ತರಿಸಿದರು.",
    "seller_step_demand": "ಈ ವಾರ ನಿಮ್ಮ ಹತ್ತಿರ ಈ ಬೆಳೆ ಯಾರಿಗೆ ಬೇಕು ಎಂದು ಬೆಲೆ ಎಣಿಸಿತು.",
    "seller_step_invited": "ನಿಮ್ಮ ಹತ್ತಿರದ {n} ಖರೀದಿದಾರರನ್ನು ಬೆಲೆ ಮುಚ್ಚಿದ ದರ ಸುತ್ತಿಗೆ ಕರೆಯಿತು.",
    "seller_step_outreach": "ಬೆಲೆ {messages} ಖರೀದಿದಾರರಿಗೆ ಸಂದೇಶ ಕಳಿಸಿತು, ಉತ್ತರಿಸದ {calls} ಜನರಿಗೆ ಕರೆ ಮಾಡಿತು.",
    "seller_step_bid": "ಒಬ್ಬ ಖರೀದಿದಾರ ಮುಚ್ಚಿದ ದರ ಕಳಿಸಿದರು.",
    "seller_step_bid_gone": "ಒಬ್ಬ ಖರೀದಿದಾರ ತಮ್ಮ ದರ ಹಿಂತೆಗೆದುಕೊಂಡರು.",
    "seller_step_ranked": "ದರಗಳನ್ನು ನಿಮ್ಮ ಕೈಗೆ ಬರುವ ಹಣದ ಪ್ರಕಾರ ಜೋಡಿಸಲಾಯಿತು.",
    "seller_step_quote": "ನಿಮ್ಮ ವ್ಯಾಪಾರಿ ಹೇಳಿದ ದರವನ್ನು ಉತ್ತಮ ದರದ ಪಕ್ಕ ಇಡಲಾಯಿತು.",
    "seller_step_bargain": "ಉತ್ತಮ ಖರೀದಿದಾರರನ್ನು ನಿಮ್ಮ ದರಕ್ಕೆ ಏರಿಸಲು ಬೆಲೆ ಒಮ್ಮೆ ಕೇಳಿತು.",
    "seller_step_bargain_reply": "ಒಬ್ಬ ಖರೀದಿದಾರ ಆ ಕೇಳಿಕೆಗೆ ಉತ್ತರಿಸಿದರು.",
    "seller_step_options": "ದರಗಳು ಮತ್ತು ಮುಂದಿನ ಬೆಲೆಯ ವ್ಯಾಪ್ತಿಯನ್ನು ನಿಮಗೆ ಓದಿ ಹೇಳಲಾಯಿತು.",
    "seller_step_choice": "ನೀವು ಆರಿಸಿದಿರಿ.",
    "seller_step_money": "ಖರೀದಿದಾರರಿಗೆ ಹಣ ಕಟ್ಟಲು ಹೇಳಲಾಯಿತು.",
    "seller_step_money_in": "ಖರೀದಿದಾರರ ಹಣ ಬಂದು ತಲುಪಿತು.",
    "seller_step_refund": "ಖರೀದಿದಾರರ ಹಣ ಅವರಿಗೆ ಹಿಂತಿರುಗಿತು.",
    "seller_step_truck": "ಲಾರಿ ವ್ಯವಸ್ಥೆ ಮಾಡಲಾಯಿತು.",
    "seller_step_truck_gone": "ಲಾರಿ ರದ್ದಾಯಿತು.",
    "seller_step_weighed": "ನಿಮ್ಮ ಹೊಲದ ಬಾಗಿಲಲ್ಲಿ ಬೆಳೆಯನ್ನು ತೂಕ ಮಾಡಿ ಪರೀಕ್ಷಿಸಲಾಯಿತು.",
    "seller_step_slip": "ನಿಮ್ಮ ಲೆಕ್ಕದ ಚೀಟಿ ತಯಾರಾಯಿತು.",
    "seller_step_paid": "ಹಣ ಪಾವತಿ ಆಯಿತು.",
    "seller_step_sms": "ಬರಹದ ಪ್ರತಿ ನಿಮ್ಮ ಫೋನಿಗೆ ಕಳಿಸಲಾಯಿತು.",
    "seller_step_store": "ಗೋದಾಮು ಮತ್ತು ಸಾಲದ ಒಂದು ಹೆಜ್ಜೆ.",
    "seller_step_problem": "ಏನೋ ತಪ್ಪಾಯಿತು, ಬೆಲೆ ಅದನ್ನು ಸರಿಪಡಿಸಿತು.",
    "seller_step_back": "ಆಯ್ಕೆ ಮತ್ತೆ ನಿಮ್ಮ ಕೈಗೆ ಬಂತು.",
    "seller_step_standby": "ಮುಂದಿನ ಉತ್ತಮ ದರವನ್ನು ನಿಮ್ಮ ಮುಂದೆ ಇಡಲಾಯಿತು.",
    "seller_step_stopped": "ಬೆಲೆ ನಿಲ್ಲಿಸಿ ಬೆಳೆಯನ್ನು ನಿಮಗೂ ಕೆಫೆಗೂ ಒಪ್ಪಿಸಿತು.",
    "seller_step_other": "ಬೆಲೆ ಒಂದು ಹೆಜ್ಜೆ ಬರೆದುಕೊಂಡಿತು.",
    "seller_ans_unknown": ("ಆ ಪ್ರಶ್ನೆ ನನಗೆ ಅರ್ಥವಾಗಲಿಲ್ಲ. ನಿಮ್ಮ ದರಗಳು, ನಿಮ್ಮ ಬೆಳೆ, ಮಾರುಕಟ್ಟೆ ಬೆಲೆ, ಮುಂದಿನ ಬೆಲೆ, ನಿಮ್ಮ "
                           "ಬಾಕಿ, ನಿಮ್ಮ ಹಣ, ಅಥವಾ ನಿಮ್ಮ ಬೆಳೆ ಯಾರಿಗೆ ಬೇಕು ಎಂದು ಕೇಳಬಹುದು."),
    "seller_ans_no_lot": "ನಿಮ್ಮ ಬೆಳೆ ಇನ್ನೂ ಬೆಲೆಯಲ್ಲಿ ಇಲ್ಲ.",
    "seller_faq_modal": ("ಮಾರುಕಟ್ಟೆ ಬೆಲೆ ಅಂದರೆ ಆ ದಿನ ಆ ಮಂಡಿಯಲ್ಲಿ ಹೆಚ್ಚಿನ ಲಾಟ್‌ಗಳು ಮಾರಾಟವಾದ ಬೆಲೆ. ಇದು ನಿಮಗೆ ಬಂದ ದರ ಅಲ್ಲ. "
                         "ಲಾರಿ ಖರ್ಚು ಕಳೆದು ನಿಮ್ಮ ಕೈಗೆ ಎಷ್ಟು ಬರುತ್ತದೆ ಎಂಬುದು ಪ್ರತಿ ದರದ ಜೊತೆ ಕಾಣುತ್ತದೆ."),
    "seller_faq_how_sale": ("ಮೊದಲು ನಿಮ್ಮ ಬೆಳೆಯ ವಿವರವನ್ನು ಧ್ವನಿಯಲ್ಲಿ ಹೇಳಿ. ನಾವು ಅದನ್ನು ಮತ್ತೆ ಓದಿ ಹೇಳುತ್ತೇವೆ; ನೀವು ಹೌದು "
                            "ಎನ್ನುವವರೆಗೆ ಏನೂ ಆಗುವುದಿಲ್ಲ. ನಂತರ ಖರೀದಿದಾರರು ಮುಚ್ಚಿದ ಸುತ್ತಿನಲ್ಲಿ ದರ ಕೊಡುತ್ತಾರೆ; ಯಾವ ದರ "
                            "ಒಪ್ಪಬೇಕು ಎಂಬುದು ನಿಮ್ಮ ಆಯ್ಕೆ."),
    "seller_faq_deposit": ("ಲಾರಿ ಬರುವ ಮೊದಲು ಖರೀದಿದಾರರು ಠೇವಣಿ ಕಟ್ಟುತ್ತಾರೆ. ನಿಮ್ಮ ಬೆಳೆ ತೂಕವಾಗಿ ನೀವು ಒಪ್ಪಿದ ಮೇಲಷ್ಟೇ ಅದು "
                           "ಬಿಡುಗಡೆಯಾಗುತ್ತದೆ. ಈ ಮಾದರಿಯಲ್ಲಿ ನಿಜವಾದ ಬ್ಯಾಂಕ್ ಇಲ್ಲ."),
    "seller_faq_in_hand": ("ಪ್ರತಿ ದರವನ್ನು ಕ್ವಿಂಟಾಲ್ ಬೆಲೆಯಾಗಿ ಮಾತ್ರವಲ್ಲ, ಲಾರಿ ಖರ್ಚು ಕಳೆದು ನಿಮ್ಮ ಕೈಗೆ ಬರುವ ಹಣವಾಗಿ "
                           "ತೋರಿಸುತ್ತೇವೆ. ಹಾಗಾಗಿ ದರಗಳನ್ನು ಸರಿಯಾಗಿ ಹೋಲಿಸಬಹುದು."),
    "seller_faq_sealed": ("ಮುಚ್ಚಿದ ಸುತ್ತಿನಲ್ಲಿ ಪ್ರತಿ ಖರೀದಿದಾರರು ಬೇರೆಯವರ ದರ ನೋಡದೆ ಒಂದು ದರ ಕೊಡುತ್ತಾರೆ. ಸುತ್ತು "
                          "ಮುಗಿಯುವವರೆಗೆ ಯಾರಿಗೂ ದರಗಳು ಕಾಣುವುದಿಲ್ಲ, ಹಾಗಾಗಿ ಅವರು ಒಳಗೊಳಗೇ ಸೇರಿ ಬೆಲೆ ಇಳಿಸಲು ಆಗುವುದಿಲ್ಲ."),
    "seller_faq_cafe": ("ಜನ್‌ಎಐ ಕೆಫೆಯ ಸಹಾಯಕರು ನಿಮಗೆ ನೇರವಾಗಿ ಸಹಾಯ ಮಾಡುತ್ತಾರೆ: ದರವನ್ನು ಓದಿ ಹೇಳುವುದು, ಫಾರ್ಮ್ "
                        "ತುಂಬುವುದು. ಆದರೆ ನಿಮ್ಮ ಸ್ವಂತ ಹೌದು ಮಾತ್ರ ಲೆಕ್ಕಕ್ಕೆ ಬರುತ್ತದೆ."),
    "seller_faq_outside": "ಆ ಪ್ರಶ್ನೆಗೆ ಇಲ್ಲಿ ಉತ್ತರ ಇಲ್ಲ; ಇಲ್ಲಿ ನಿಮ್ಮ ಬೆಳೆ ಮಾರಾಟಕ್ಕೆ ಸಹಾಯ ಮಾಡುತ್ತೇವೆ. ಅದಕ್ಕಾಗಿ ಜನ್‌ಎಐ ಕೆಫೆಯಲ್ಲಿ ಕೇಳಿ.",
    "seller_faq_store": ("ಕಾಯುವುದು ಲಾಭ ಎನಿಸಿದರೆ, ಬೆಲೆ ನಿಮ್ಮ ಬೆಳೆಯನ್ನು ಸರ್ಕಾರಿ ನೋಂದಾಯಿತ ಗೋದಾಮಿನಲ್ಲಿ ಇಟ್ಟು, ಅದರ ಮೇಲೆ ಬ್ಯಾಂಕ್ ಸಾಲ "
                         "ಕೊಡಿಸುತ್ತದೆ. ಹೀಗೆ ವ್ಯಾಪಾರಿಗೆ ಹಣ ಸಿಗುತ್ತದೆ, ನೀವು ಒತ್ತಾಯದಿಂದ ಮಾರಬೇಕಿಲ್ಲ. ಎಲ್ಲಾ ಖರ್ಚಿನ ನಂತರವೂ ಕಡಿಮೆ "
                         "ಅಂದಾಜು ಬೆಲೆ ಇಂದಿಗಿಂತ ಹೆಚ್ಚಿದ್ದರೆ ಮಾತ್ರ ಈ ಆಯ್ಕೆ ನಿಮ್ಮ ಆಫರ್‌ಗಳ ಜೊತೆ ಬರುತ್ತದೆ. ಈ ಮಾದರಿಯಲ್ಲಿ ಗೋದಾಮು "
                         "ಮತ್ತು ಬ್ಯಾಂಕ್ ನಿಜವಲ್ಲ."),
    "seller_ans_price_day": "{mandi} ಮಾರುಕಟ್ಟೆಯಲ್ಲಿ {crop} ಬೆಲೆ: ಕ್ವಿಂಟಾಲಿಗೆ {price}, {day} ರಂದು ವರದಿಯಾದದ್ದು.",
    "seller_ans_price_est": ("{mandi} ಮಾರುಕಟ್ಟೆಯಲ್ಲಿ {crop} ಬೆಲೆ: {day} ರಂದು ಕ್ವಿಂಟಾಲಿಗೆ ಸುಮಾರು {price}. ಆ ದಿನ ಈ ಮಂಡಿಯ ವರದಿ "
                             "ಬಂದಿಲ್ಲ, ಹತ್ತಿರದ ಮಂಡಿಗಳಿಂದ ಅಂದಾಜು ಮಾಡಲಾಗಿದೆ."),
    "seller_ans_status": "ನಿಮ್ಮ ಬೆಳೆ: {last}",
    "seller_ans_best": "ಉತ್ತಮ ದರ: {buyer}, ಕ್ವಿಂಟಾಲಿಗೆ {price}. ನಿಮ್ಮ ಕೈಗೆ {in_hand} ಬರುತ್ತದೆ.",
    "seller_ans_sealed": "ಸುತ್ತು {closes}ಕ್ಕೆ ಮುಗಿಯುವವರೆಗೆ ದರಗಳು ಮುಚ್ಚಿವೆ.",
    "seller_ans_no_offer": "ನಿಮ್ಮ ಬೆಳೆಗೆ ಇನ್ನೂ ಯಾವ ದರವೂ ಬಂದಿಲ್ಲ.",
    "seller_ans_price": "{mandi} ಮಾರುಕಟ್ಟೆಯಲ್ಲಿ {crop} ಬೆಲೆ: ಕ್ವಿಂಟಾಲಿಗೆ {price}, {week} ವಾರ. ಇದು ದಿನಾಂಕ ಇರುವ ಹಳೆಯ ಪ್ರತಿ, ಇಂದಿನ ಬೆಲೆ ಅಲ್ಲ.",
    "seller_ans_no_price": "ಈ ಬೆಳೆಗೆ ಬೆಲೆಯಲ್ಲಿ ಮಾರುಕಟ್ಟೆ ಬೆಲೆ ಇಲ್ಲ.",
    "seller_ans_forecast": ("{weeks} ವಾರದಲ್ಲಿ ಬೆಲೆ ಕ್ವಿಂಟಾಲಿಗೆ {low} ರಿಂದ {high} ನಡುವೆ ಇರಬಹುದು. ಹಿಂದೆ ಇಂತಹ ವ್ಯಾಪ್ತಿ "
                            "100ರಲ್ಲಿ {held} ಸಲ ಸರಿಯಾಗಿತ್ತು."),
    "seller_ans_no_forecast": "ನಿಮ್ಮ ಬೆಳೆಗೆ ಇನ್ನೂ ಮುಂದಿನ ಬೆಲೆಯ ವ್ಯಾಪ್ತಿ ಇಲ್ಲ.",
    "seller_ans_dues": "{lender} ಅವರಿಗೆ ನಿಮ್ಮ ಬಾಕಿ: ಇಂದು {total}, ನೀವು ಹೇಳಿದಂತೆ.",
    "seller_ans_no_dues": "ನೀವು ಯಾವ ಬಾಕಿಯನ್ನೂ ಬೆಲೆಗೆ ಹೇಳಿಲ್ಲ.",
    "seller_ans_paid": "ಪಾವತಿ ಆಗಿದೆ: {amount} ನಿಮ್ಮ ಖಾತೆಗೆ ಬಂದಿದೆ.",
    "seller_ans_not_paid": "ಇನ್ನೂ ಪಾವತಿ ಆಗಿಲ್ಲ.",
    "seller_ans_demand": "ಈ ವಾರ ನಿಮ್ಮ ಹತ್ತಿರದ {n} ಖರೀದಿದಾರರಿಗೆ {crop} ಬೇಕು.",
    "seller_ans_hear_fallback": "ಎಐ ಇಲ್ಲದೆ ಮಾತಿನ ಪ್ರಶ್ನೆ ನನಗೆ ಕೇಳಿಸುವುದಿಲ್ಲ. ದಯವಿಟ್ಟು ಬರೆದು ಕೇಳಿ.",
    "seller_kw_best": "ದರ ಆಫರ್ ಖರೀದಿದಾರ ಉತ್ತಮ ಹೆಚ್ಚು",  # check: does a farmer say "ದರ" for a bid?
    "seller_kw_status": "ಸ್ಥಿತಿ ಎಲ್ಲಿದೆ ಏನಾಯಿತು ಹಂತ",
    "seller_kw_price": "ಬೆಲೆ ಮಾರುಕಟ್ಟೆ ಮಂಡಿ ಇಂದು ರೇಟು",
    "seller_kw_forecast": "ಮುಂದೆ ಮುಂದಿನ ಕಾಯಬೇಕಾ ಇಡಬೇಕಾ ವಾರ",
    "seller_kw_dues": "ಬಾಕಿ ಸಾಲ ಬಡ್ಡಿ",
    "seller_kw_paid": "ಹಣ ಪಾವತಿ ಖಾತೆ ದುಡ್ಡು",
    "seller_kw_demand": "ಯಾರಿಗೆ ಬೇಕು ಬೇಡಿಕೆ",
    # a no at the read-back: nothing is shared; the form opens with the lot to put right
    "seller_draft_no": "ಯಾವ ಖರೀದಿದಾರರಿಗೂ ಏನೂ ಹೋಗಿಲ್ಲ. ಕೆಳಗೆ ತಪ್ಪಾಗಿರುವುದನ್ನು ಸರಿ ಮಾಡಿ, ನಾನು ಮತ್ತೆ ಓದಿ ಹೇಳುತ್ತೇನೆ.",
}

TE = {
    "seller_outreach_msg": ("బెలె, {area} దగ్గర ఒక రైతు కోసం: {crop}, {qty} క్వింటాల్ అమ్మకానికి ఉంది. మూసిన ధరలు "
                            "{closes}కి ముగుస్తాయి. క్వింటాల్‌కు మీ ధరను బెలెలో పంపండి, లేదా ఈ సందేశానికి జవాబు ఇవ్వండి."),
    "seller_bargain_msg": ("బెలె, {area} దగ్గర {qty} క్వింటాల్ {crop} గురించి: మీ ధర రైతు ధర కంటే తక్కువగా ఉంది. "
                           "క్వింటాల్‌కు {ask}కి పెంచగలరా? అవును అని, లేదా మీ మంచి ధర పంపండి. ఇది ఒక్కసారే అడుగుతున్నాం."),
    "seller_bargain_told": "ఏ ధర కూడా మీ ధరకు చేరలేదు, అందుకే మంచి {n} కొనుగోలుదారులను ఒక్కసారి ధర పెంచమని అడిగాను. {raised} మంది ధర పెంచారు.",
    "seller_standby": ("తర్వాతి వారు {buyer}: క్వింటాల్‌కు {price}, {until} వరకు తెరిచి ఉంది. వారికి అమ్మాలంటే అవును "
                       "అనండి, లేదా వేరే ధర ఎంచుకోండి."),
    "seller_why_best": "లారీ, డబ్బు కోసం ఎదురుచూపు, రుసుముల తర్వాత {buyer} నుండి మీ చేతికి ఎక్కువ వస్తుంది: {in_hand}.",
    "seller_why_match": "{buyer} మీ సొంత వ్యాపారి. ఉత్తమ తెరిచిన ధర కంటే ఎక్కువ ఇచ్చారు, కాబట్టి మీకు కనీసం అంతే మిగులుతుంది: {in_hand}.",
    "seller_why_none": "మీరు ఇంకా కొనుగోలుదారుని ఎంచుకోలేదు. ధరలు మీ చేతికి వచ్చే డబ్బు ప్రకారం వరుసగా ఉన్నాయి.",
    "seller_truck_over_sale": "{qty} క్వింటాళ్ళు తీసుకెళ్ళే లారీ ఖర్చు కంటే అన్ని ధరలూ తక్కువగా ఉన్నాయి, మీ చేతికి ఏమీ రాదు. నేను అమ్మలేదు; పంట మీ దగ్గరే ఉంది.",
    "seller_step_listed": "మీ పంట నమోదు అయింది: {crop}, {qty} క్వింటాల్.",
    "seller_step_yes": "మీరు అవును అన్నారు.",
    "seller_step_yes_checked": "మీ అవునును ఈ పంటకు, ఈ మొత్తానికి సరిపోల్చి చూశాం.",
    "seller_step_dues": "మీ బాకీ నమోదు అయింది.",
    "seller_step_lender": "మీకు అప్పు ఇచ్చినవారిని అడిగాం.",
    "seller_step_lender_answer": "మీకు అప్పు ఇచ్చినవారు జవాబు ఇచ్చారు.",
    "seller_step_demand": "ఈ వారం మీ దగ్గర ఈ పంట ఎవరికి కావాలో బెలె లెక్కించింది.",
    "seller_step_invited": "మీ దగ్గరి {n} కొనుగోలుదారులను బెలె మూసిన ధరల రౌండ్‌కు పిలిచింది.",
    "seller_step_outreach": "బెలె {messages} కొనుగోలుదారులకు సందేశం పంపింది, జవాబు ఇవ్వని {calls} మందికి ఫోన్ చేసింది.",
    "seller_step_bid": "ఒక కొనుగోలుదారు మూసిన ధర పంపారు.",
    "seller_step_bid_gone": "ఒక కొనుగోలుదారు తన ధరను వెనక్కి తీసుకున్నారు.",
    "seller_step_ranked": "ధరలను మీ చేతికి వచ్చే డబ్బు ప్రకారం వరుసగా పెట్టాం.",
    "seller_step_quote": "మీ వ్యాపారి చెప్పిన ధరను ఉత్తమ ధర పక్కన పెట్టాం.",
    "seller_step_bargain": "ఉత్తమ కొనుగోలుదారులను మీ ధరకు పెంచమని బెలె ఒక్కసారి అడిగింది.",
    "seller_step_bargain_reply": "ఒక కొనుగోలుదారు ఆ అడుగుకు జవాబు ఇచ్చారు.",
    "seller_step_options": "ధరలు, ముందున్న ధరల పరిధి మీకు చదివి వినిపించాం.",
    "seller_step_choice": "మీరు ఎంచుకున్నారు.",
    "seller_step_money": "కొనుగోలుదారుని డబ్బు కట్టమని అడిగాం.",
    "seller_step_money_in": "కొనుగోలుదారు డబ్బు చేరింది.",
    "seller_step_refund": "కొనుగోలుదారు డబ్బు అతనికి తిరిగి వెళ్ళింది.",
    "seller_step_truck": "లారీ ఏర్పాటు అయింది.",
    "seller_step_truck_gone": "లారీ రద్దు అయింది.",
    "seller_step_weighed": "మీ పొలం గేటు దగ్గర పంటను తూకం వేసి పరీక్షించాం.",
    "seller_step_slip": "మీ లెక్క చీటీ తయారైంది.",
    "seller_step_paid": "డబ్బు చెల్లించాం.",
    "seller_step_sms": "రాతప్రతి మీ ఫోన్‌కు పంపాం.",
    "seller_step_store": "గిడ్డంగి, అప్పు గురించిన ఒక అడుగు.",
    "seller_step_problem": "ఏదో తప్పు జరిగింది, బెలె దాన్ని సరిచేసింది.",
    "seller_step_back": "ఎంపిక మళ్ళీ మీ చేతికి వచ్చింది.",
    "seller_step_standby": "తర్వాతి మంచి ధరను మీ ముందు ఉంచాం.",
    "seller_step_stopped": "బెలె ఆగి పంటను మీకు, కేఫ్‌కు అప్పగించింది.",
    "seller_step_other": "బెలె ఒక అడుగు నమోదు చేసింది.",
    "seller_ans_unknown": ("ఆ ప్రశ్న నాకు అర్థం కాలేదు. మీ ధరలు, మీ పంట, మార్కెట్ ధర, ముందున్న ధర, మీ బాకీ, మీ డబ్బు, "
                           "లేదా మీ పంట ఎవరికి కావాలో అడగవచ్చు."),
    "seller_ans_no_lot": "మీ పంట ఇంకా బెలెలో లేదు.",
    "seller_faq_modal": ("మార్కెట్ ధర అంటే ఆ రోజు ఆ మండీలో ఎక్కువ లాట్లు అమ్ముడైన ధర. ఇది మీకు వచ్చిన ధర కాదు. లారీ "
                         "ఖర్చు పోగా మీ చేతికి ఎంత వస్తుందో ప్రతి ధరతో పాటు కనిపిస్తుంది."),
    "seller_faq_how_sale": ("ముందుగా మీ పంట వివరాలు గొంతుతో చెప్పండి. మేము దాన్ని మళ్ళీ చదివి చెబుతాము; మీరు అవును అనే "
                            "వరకు ఏమీ జరగదు. తర్వాత కొనుగోలుదారులు మూసి ఉన్న రౌండ్‌లో ధరలు ఇస్తారు; ఏది ఒప్పుకోవాలో "
                            "మీ ఇష్టం."),
    "seller_faq_deposit": ("లారీ రాక ముందే కొనుగోలుదారు డిపాజిట్ కడతారు. మీ పంట తూకం వేసి మీరు ఒప్పుకున్న తర్వాతే అది "
                           "విడుదల అవుతుంది. ఈ నమూనాలో నిజమైన బ్యాంకు లేదు."),
    "seller_faq_in_hand": ("ప్రతి ధరను క్వింటాల్ ధరగా మాత్రమే కాదు, లారీ ఖర్చు పోగా మీ చేతికి వచ్చే డబ్బుగా చూపిస్తాము. "
                           "అలా ధరలను సరిగ్గా పోల్చవచ్చు."),
    "seller_faq_sealed": ("మూసి ఉన్న రౌండ్‌లో ప్రతి కొనుగోలుదారు ఇతరుల ధర చూడకుండా ఒక ధర ఇస్తారు. రౌండ్ ముగిసే వరకు "
                          "ఎవరికీ ధరలు కనిపించవు, కాబట్టి వాళ్ళు కలిసి ధర తగ్గించలేరు."),
    "seller_faq_cafe": ("జన్‌ఏఐ కేఫ్ సహాయకులు మీకు నేరుగా సహాయం చేస్తారు: ధర చదివి చెప్పడం, ఫారం నింపడం. కానీ మీ సొంత "
                        "అవును మాత్రమే లెక్కలోకి వస్తుంది."),
    "seller_faq_outside": "ఆ ప్రశ్నకు ఇక్కడ జవాబు లేదు; ఇక్కడ మీ పంట అమ్మకానికి సహాయం చేస్తాము. దాని కోసం జన్‌ఏఐ కేఫ్‌లో అడగండి.",
    "seller_faq_store": ("వేచి ఉండటం లాభమనిపిస్తే, బెలె మీ పంటను ప్రభుత్వ నమోదిత గోదాములో ఉంచి, దానిపై బ్యాంకు రుణం "
                         "ఇప్పిస్తుంది. దీంతో వ్యాపారికి డబ్బు అందుతుంది, మీరు బలవంతంగా అమ్మాల్సిన పనిలేదు. అన్ని ఖర్చుల "
                         "తర్వాత కూడా తక్కువ అంచనా ధర ఈరోజు కంటే ఎక్కువైతేనే ఈ ఎంపిక మీ ఆఫర్లతో వస్తుంది. ఈ నమూనాలో "
                         "గోదాము, బ్యాంకు నిజమైనవి కావు."),
    "seller_ans_price_day": "{mandi} మార్కెట్‌లో {crop} ధర: క్వింటాల్‌కు {price}, {day} నాటి నివేదిక.",
    "seller_ans_price_est": ("{mandi} మార్కెట్‌లో {crop} ధర: {day} న క్వింటాల్‌కు సుమారు {price}. ఆ రోజు ఈ మండీ నివేదిక "
                             "రాలేదు, దగ్గరి మండీల నుండి అంచనా వేశాము."),
    "seller_ans_status": "మీ పంట: {last}",
    "seller_ans_best": "ఉత్తమ ధర: {buyer}, క్వింటాల్‌కు {price}. మీ చేతికి {in_hand} వస్తుంది.",
    "seller_ans_sealed": "రౌండ్ {closes}కి ముగిసే వరకు ధరలు మూసి ఉన్నాయి.",
    "seller_ans_no_offer": "మీ పంటకు ఇంకా ఏ ధరా రాలేదు.",
    "seller_ans_price": "{mandi} మార్కెట్‌లో {crop} ధర: క్వింటాల్‌కు {price}, {week} వారం. ఇది తేదీ ఉన్న పాత ప్రతి, ఈరోజు ధర కాదు.",
    "seller_ans_no_price": "ఈ పంటకు బెలెలో మార్కెట్ ధర లేదు.",
    "seller_ans_forecast": ("{weeks} వారాల్లో ధర క్వింటాల్‌కు {low} నుండి {high} మధ్య ఉండవచ్చు. గతంలో ఇలాంటి పరిధి "
                            "100లో {held} సార్లు నిజమైంది."),
    "seller_ans_no_forecast": "మీ పంటకు ఇంకా ముందున్న ధరల పరిధి లేదు.",
    "seller_ans_dues": "{lender} గారికి మీ బాకీ: ఈరోజు {total}, మీరు చెప్పినట్లు.",
    "seller_ans_no_dues": "మీరు బెలెకు ఏ బాకీ గురించీ చెప్పలేదు.",
    "seller_ans_paid": "చెల్లింపు అయింది: {amount} మీ ఖాతాకు చేరింది.",
    "seller_ans_not_paid": "ఇంకా చెల్లింపు కాలేదు.",
    "seller_ans_demand": "ఈ వారం మీ దగ్గరి {n} కొనుగోలుదారులకు {crop} కావాలి.",
    "seller_ans_hear_fallback": "ఏఐ లేకుండా మాట్లాడిన ప్రశ్న నాకు వినపడదు. దయచేసి రాసి అడగండి.",
    "seller_kw_best": "ధర ఆఫర్ కొనుగోలుదారు ఉత్తమ ఎక్కువ",
    "seller_kw_status": "స్థితి ఎక్కడ ఏమైంది దశ",
    "seller_kw_price": "రేటు మార్కెట్ మండి ఈరోజు",
    "seller_kw_forecast": "ముందు తర్వాత ఆగాలా దాచాలా వారాలు",
    "seller_kw_dues": "బాకీ అప్పు వడ్డీ",
    "seller_kw_paid": "డబ్బు చెల్లింపు ఖాతా",
    "seller_kw_demand": "ఎవరికి కావాలి డిమాండ్",
    # a no at the read-back: nothing is shared; the form opens with the lot to put right
    "seller_draft_no": "ఏ కొనుగోలుదారుకూ ఏమీ వెళ్ళలేదు. కింద తప్పుగా ఉన్నదాన్ని సరిచేయండి, నేను మళ్ళీ చదివి చెబుతాను.",
}

HI = {
    "seller_outreach_msg": ("बेले, {area} के पास एक किसान के लिए: {crop}, {qty} क्विंटल बिक्री के लिए है। बंद बोली "
                            "{closes} पर खत्म होगी। प्रति क्विंटल अपना भाव बेले पर भेजें, या इस संदेश का जवाब दें।"),
    "seller_bargain_msg": ("बेले, {area} के पास {qty} क्विंटल {crop} के बारे में: आपकी बोली किसान के भाव से कम है। "
                           "क्या आप {ask} प्रति क्विंटल तक आ सकते हैं? हाँ लिखें, या अपना सबसे अच्छा भाव भेजें। यह एक ही बार पूछा जा रहा है।"),
    "seller_bargain_told": "कोई बोली आपके भाव तक नहीं पहुँची, इसलिए मैंने सबसे अच्छे {n} खरीदारों से एक बार भाव बढ़ाने को कहा। {raised} ने भाव बढ़ाया।",
    "seller_standby": ("अगले हैं {buyer}: {price} प्रति क्विंटल, {until} तक खुला है। उन्हें बेचने के लिए हाँ कहें, "
                       "या कोई और बोली चुनें।"),
    "seller_why_best": "ट्रक, पैसे के इंतज़ार और शुल्क के बाद {buyer} से आपके हाथ में सबसे ज़्यादा आता है: {in_hand}।",
    "seller_why_match": "{buyer} आपके अपने व्यापारी हैं। उन्होंने सबसे अच्छी खुली बोली से ज़्यादा दिया, इसलिए आपको कम से कम उतना ही मिलता है: {in_hand}।",
    "seller_why_none": "आपने अभी कोई खरीदार नहीं चुना है। बोलियाँ आपके हाथ में आने वाले पैसे के हिसाब से क्रम में हैं।",
    "seller_truck_over_sale": "{qty} क्विंटल ले जाने के ट्रक भाड़े से हर बोली कम है, आपके हाथ में कुछ नहीं आएगा। मैंने नहीं बेचा है; फ़सल आपके पास ही है।",
    "seller_step_listed": "आपकी फसल दर्ज हुई: {crop}, {qty} क्विंटल।",
    "seller_step_yes": "आपने हाँ कहा।",
    "seller_step_yes_checked": "आपकी हाँ को इस फसल और इस रकम से मिलाकर जाँचा गया।",
    "seller_step_dues": "आपका बकाया दर्ज हुआ।",
    "seller_step_lender": "आपके साहूकार से पूछा गया।",
    "seller_step_lender_answer": "आपके साहूकार ने जवाब दिया।",
    "seller_step_demand": "बेले ने गिना कि इस हफ्ते आपके पास यह फसल किसे चाहिए।",
    "seller_step_invited": "बेले ने आपके पास के {n} खरीदारों को बंद बोली के दौर में बुलाया।",
    "seller_step_outreach": "बेले ने {messages} खरीदारों को संदेश भेजा और जवाब न देने वाले {calls} को फोन किया।",
    "seller_step_bid": "एक खरीदार ने बंद बोली भेजी।",
    "seller_step_bid_gone": "एक खरीदार ने अपनी बोली वापस ली।",
    "seller_step_ranked": "बोलियों को आपके हाथ में आने वाले पैसे के हिसाब से क्रम में रखा गया।",
    "seller_step_quote": "आपके व्यापारी का बताया भाव सबसे अच्छी बोली के साथ रखा गया।",
    "seller_step_bargain": "बेले ने सबसे अच्छे खरीदारों से एक बार आपके भाव तक आने को कहा।",
    "seller_step_bargain_reply": "एक खरीदार ने उस माँग का जवाब दिया।",
    "seller_step_options": "बोलियाँ और आगे के भाव का दायरा आपको पढ़कर सुनाया गया।",
    "seller_step_choice": "आपने चुना।",
    "seller_step_money": "खरीदार से पैसा जमा करने को कहा गया।",
    "seller_step_money_in": "खरीदार का पैसा पहुँच गया।",
    "seller_step_refund": "खरीदार का पैसा उसे लौटा दिया गया।",
    "seller_step_truck": "ट्रक का इंतज़ाम हुआ।",
    "seller_step_truck_gone": "ट्रक रद्द हुआ।",
    "seller_step_weighed": "आपके खेत के गेट पर फसल तौली और जाँची गई।",
    "seller_step_slip": "आपकी हिसाब पर्ची बनी।",
    "seller_step_paid": "पैसे का भुगतान हुआ।",
    "seller_step_sms": "लिखित प्रति आपके फोन पर भेजी गई।",
    "seller_step_store": "गोदाम और कर्ज़ का एक कदम।",
    "seller_step_problem": "कुछ गड़बड़ हुई, और बेले ने उसे संभाला।",
    "seller_step_back": "फैसला फिर आपके हाथ में आया।",
    "seller_step_standby": "अगली सबसे अच्छी बोली आपके सामने रखी गई।",
    "seller_step_stopped": "बेले रुका और फसल आपको और कैफ़े को सौंप दी।",
    "seller_step_other": "बेले ने एक कदम दर्ज किया।",
    "seller_ans_unknown": ("मैं वह सवाल नहीं समझा। आप अपनी बोलियों, अपनी फसल, मंडी भाव, आगे के भाव, अपने बकाये, अपने "
                           "पैसे, या आपकी फसल किसे चाहिए, इसके बारे में पूछ सकते हैं।"),
    "seller_ans_no_lot": "आपकी कोई फसल अभी बेले पर नहीं है।",
    "seller_faq_modal": ("मंडी भाव वह भाव है जिस पर उस दिन उस मंडी में ज़्यादातर लॉट बिके। यह आपको मिली बोली नहीं है। "
                         "ट्रक का खर्च काटकर आपके हाथ में कितना आएगा, यह हर बोली के साथ दिखता है।"),
    "seller_faq_how_sale": ("पहले अपनी फसल का ब्योरा बोलकर बताइए। हम उसे दोबारा पढ़कर सुनाते हैं; आपके हाँ कहने तक कुछ "
                            "नहीं होता। फिर खरीदार बंद दौर में बोली लगाते हैं; कौन सी बोली माननी है, यह आपकी मर्ज़ी है।"),
    "seller_faq_deposit": ("ट्रक आने से पहले खरीदार जमा राशि देता है। आपकी फसल तुलने और आपके मानने के बाद ही वह छोड़ी "
                           "जाती है। इस नमूने में कोई असली बैंक नहीं है।"),
    "seller_faq_in_hand": ("हम हर बोली को सिर्फ़ प्रति क्विंटल भाव नहीं, ट्रक का खर्च काटकर आपके हाथ में आने वाले पैसे के "
                           "रूप में दिखाते हैं। इससे बोलियों की सही तुलना होती है।"),
    "seller_faq_sealed": ("बंद दौर में हर खरीदार दूसरों की बोली देखे बिना एक बोली लगाता है। दौर खत्म होने तक किसी को "
                          "बोलियाँ नहीं दिखतीं, इसलिए खरीदार आपस में मिलकर भाव नहीं गिरा सकते।"),
    "seller_faq_cafe": ("जनएआई कैफ़े के सहायक आपकी सीधे मदद करते हैं: बोली पढ़कर सुनाना, फ़ॉर्म भरना। पर सिर्फ़ आपकी "
                        "अपनी हाँ ही मानी जाती है।"),
    "seller_faq_outside": "इस सवाल का जवाब यहाँ नहीं है; यहाँ हम आपकी फसल बेचने में मदद करते हैं। इसके लिए जनएआई कैफ़े में पूछिए।",
    "seller_faq_store": ("अगर रुकना फ़ायदेमंद लगे, तो बेले आपकी फसल सरकारी पंजीकृत गोदाम में रखवाकर उस पर बैंक कर्ज़ "
                         "दिलाता है। इससे व्यापारी का पैसा चुकता होता है और आपको मजबूरी में बेचना नहीं पड़ता। यह विकल्प "
                         "आपके ऑफ़र के साथ तभी आता है जब सारे खर्च के बाद भी कम से कम अनुमानित भाव आज से ज़्यादा हो। "
                         "इस डेमो में गोदाम और बैंक असली नहीं हैं।"),
    "seller_ans_price_day": "{mandi} मंडी में {crop} का भाव: {price} प्रति क्विंटल, {day} की रिपोर्ट।",
    "seller_ans_price_est": ("{mandi} मंडी में {crop} का भाव: {day} को लगभग {price} प्रति क्विंटल। उस दिन इस मंडी की रिपोर्ट "
                             "नहीं आई, पास की मंडियों से अनुमान लगाया है।"),
    "seller_ans_status": "आपकी फसल: {last}",
    "seller_ans_best": "सबसे अच्छी बोली: {buyer}, {price} प्रति क्विंटल। आपके हाथ में {in_hand} आता है।",
    "seller_ans_sealed": "दौर {closes} पर खत्म होने तक बोलियाँ बंद हैं।",
    "seller_ans_no_offer": "आपकी फसल पर अभी कोई बोली नहीं आई है।",
    "seller_ans_price": "{mandi} मंडी में {crop} का भाव: {price} प्रति क्विंटल, {week} का हफ्ता। यह तारीख वाली पुरानी प्रति है, आज का भाव नहीं।",
    "seller_ans_no_price": "इस फसल का बेले में कोई मंडी भाव नहीं है।",
    "seller_ans_forecast": ("{weeks} हफ्तों में भाव {low} से {high} प्रति क्विंटल के बीच हो सकता है। पहले ऐसे दायरे 100 में "
                            "{held} बार सही निकले।"),
    "seller_ans_no_forecast": "आपकी फसल के लिए अभी आगे के भाव का दायरा नहीं है।",
    "seller_ans_dues": "{lender} को आपका बकाया: आज {total}, जैसा आपने बताया।",
    "seller_ans_no_dues": "आपने बेले को कोई बकाया नहीं बताया।",
    "seller_ans_paid": "भुगतान हुआ: {amount} आपके खाते में पहुँचा।",
    "seller_ans_not_paid": "अभी भुगतान नहीं हुआ।",
    "seller_ans_demand": "इस हफ्ते आपके पास के {n} खरीदारों को {crop} चाहिए।",
    "seller_ans_hear_fallback": "एआई के बिना मैं बोला गया सवाल नहीं सुन सकता। कृपया लिखकर पूछें।",
    "seller_kw_best": "बोली ऑफर खरीदार सबसे ज़्यादा",
    "seller_kw_status": "स्थिति कहाँ क्या हुआ चरण",
    "seller_kw_price": "भाव रेट मंडी आज दाम",
    "seller_kw_forecast": "आगे बाद रुकूँ रखूँ हफ्ते",
    "seller_kw_dues": "बकाया कर्ज़ उधार ब्याज साहूकार",
    "seller_kw_paid": "पैसा भुगतान खाता",
    "seller_kw_demand": "किसे चाहिए माँग",
    # a no at the read-back: nothing is shared; the form opens with the lot to put right
    "seller_draft_no": "किसी भी खरीदार को कुछ नहीं गया है। नीचे जो गलत है उसे ठीक कीजिए, मैं फिर से पढ़कर सुनाऊंगा।",
}
