"""Sentences of the deal lock (levels/deal): what the farmer hears when a buyer asks to visit his field and when a buyer's
deposit comes to him, and the lines of the sale's ledger as he reads them. Keys start with "buyer_deal_" so the review
sheet files them under the buyer's money (scripts/lang_review.py, stage 6).

MACHINE DRAFTED on 16 Dec 2026 in Kannada, Telugu and Hindi; no native speaker has checked any of them yet. They are
listed in docs/LANG_REVIEW.md for the native reader (scripts/lang_review.py).
"""

KN = {
    "buyer_deal_visit_asked": ("{b} ಅವರು ಬೆಲೆ ಹೇಳುವ ಮೊದಲು ನಿಮ್ಮ ಹೊಲಕ್ಕೆ ಬಂದು ಬೆಳೆ ನೋಡಲು ಕೇಳುತ್ತಿದ್ದಾರೆ. "
                               "ನೀವು ಒಪ್ಪಬಹುದು ಅಥವಾ ಬೇಡ ಎನ್ನಬಹುದು."),
    "buyer_deal_forfeit": "{b} ಅವರು ಮಾರಾಟ ಪೂರ್ಣಗೊಳಿಸಲಿಲ್ಲ. ಅವರ {amount} ರೂಪಾಯಿ ಠೇವಣಿ ನಿಮಗೆ ಸಿಗುತ್ತದೆ.",
    "buyer_deal_led_deposit_in": "{b} ಅವರು ಮಾರಾಟದ ಖಾತೆಗೆ {amount} ರೂಪಾಯಿ ಠೇವಣಿ ಕಟ್ಟಿದರು.",
    "buyer_deal_led_deposit_back": "{b} ಅವರ ಠೇವಣಿಯ {amount} ರೂಪಾಯಿ ಅವರಿಗೆ ವಾಪಸ್ ಹೋಯಿತು.",
    "buyer_deal_led_forfeit": "{b} ಅವರ {amount} ರೂಪಾಯಿ ಠೇವಣಿ ನಿಮಗೆ ಬಂತು.",
    "buyer_deal_led_paid_in": "{b} ಅವರು ಮಾರಾಟದ ಖಾತೆಗೆ {amount} ರೂಪಾಯಿ ಪೂರ್ತಿ ಕಟ್ಟಿದರು.",
    "buyer_deal_led_refund": "ಮಾರಾಟದ ಖಾತೆಯಿಂದ {amount} ರೂಪಾಯಿ {b} ಅವರಿಗೆ ವಾಪಸ್ ಹೋಯಿತು.",
    "buyer_deal_led_payout": "ಮಾರಾಟದ ಖಾತೆಯಿಂದ {amount} ರೂಪಾಯಿ ಚೀಟಿಯಂತೆ ಪಾವತಿಯಾಯಿತು.",
    "buyer_deal_load_done": "ಲೋಡ್ {n}/{of} {b} ಅವರಿಗೆ ತಲುಪಿತು. ಮುಂದಿನ ಲೋಡ್ {q} ಕ್ವಿಂಟಾಲ್, ಅದರ ಹಣ {at} ಒಳಗೆ ಅವರಿಂದ ಬರಬೇಕು.",
    "buyer_deal_part_settled": "{b} ಅವರು ನಿಲ್ಲಿಸುವ ಮೊದಲು {q} ಕ್ವಿಂಟಾಲ್ ತೆಗೆದುಕೊಂಡರು. ಆ ಭಾಗದ ಲೆಕ್ಕ ಮುಗಿದಿದೆ: ನಿಮಗೆ {amount} ರೂಪಾಯಿ. ಪಾವತಿಗೆ ಹೌದು ಎನ್ನಿ.",
}

TE = {
    "buyer_deal_visit_asked": ("{b} గారు ధర చెప్పే ముందు మీ పొలానికి వచ్చి పంట చూడాలని అడుగుతున్నారు. "
                               "మీరు ఒప్పుకోవచ్చు లేదా వద్దనవచ్చు."),
    "buyer_deal_forfeit": "{b} గారు అమ్మకం పూర్తి చేయలేదు. వారి {amount} రూపాయల డిపాజిట్ మీకు వస్తుంది.",
    "buyer_deal_led_deposit_in": "{b} గారు అమ్మకపు ఖాతాలో {amount} రూపాయల డిపాజిట్ కట్టారు.",
    "buyer_deal_led_deposit_back": "{b} గారి డిపాజిట్ నుంచి {amount} రూపాయలు వారికి తిరిగి వెళ్ళాయి.",
    "buyer_deal_led_forfeit": "{b} గారి {amount} రూపాయల డిపాజిట్ మీకు వచ్చింది.",
    "buyer_deal_led_paid_in": "{b} గారు అమ్మకపు ఖాతాలో {amount} రూపాయలు పూర్తిగా కట్టారు.",
    "buyer_deal_led_refund": "అమ్మకపు ఖాతా నుంచి {amount} రూపాయలు {b} గారికి తిరిగి వెళ్ళాయి.",
    "buyer_deal_led_payout": "అమ్మకపు ఖాతా నుంచి {amount} రూపాయలు చీటీ ప్రకారం చెల్లించారు.",
    "buyer_deal_load_done": "లోడ్ {n}/{of} {b} గారికి చేరింది. తర్వాతి లోడ్ {q} క్వింటాళ్ళు, దాని డబ్బు {at} లోపు వారి నుంచి రావాలి.",
    "buyer_deal_part_settled": "{b} గారు ఆపే ముందు {q} క్వింటాళ్ళు తీసుకున్నారు. ఆ భాగం లెక్క పూర్తయింది: మీకు {amount} రూపాయలు. చెల్లింపుకు అవును అనండి.",
}

HI = {
    "buyer_deal_visit_asked": ("{b} बोली लगाने से पहले आपके खेत आकर फसल देखना चाहते हैं. "
                               "आप हाँ कह सकते हैं या मना कर सकते हैं."),
    "buyer_deal_forfeit": "{b} ने बिक्री पूरी नहीं की. उनकी {amount} रुपये की जमा राशि आपको मिलेगी.",
    "buyer_deal_led_deposit_in": "{b} ने बिक्री खाते में {amount} रुपये की जमा राशि डाली.",
    "buyer_deal_led_deposit_back": "{b} की जमा राशि के {amount} रुपये उन्हें वापस गए.",
    "buyer_deal_led_forfeit": "{b} की {amount} रुपये की जमा राशि आपको मिली.",
    "buyer_deal_led_paid_in": "{b} ने बिक्री खाते में {amount} रुपये पूरे जमा किए.",
    "buyer_deal_led_refund": "बिक्री खाते से {amount} रुपये {b} को वापस गए.",
    "buyer_deal_led_payout": "बिक्री खाते से {amount} रुपये पर्ची के अनुसार दिए गए.",
    "buyer_deal_load_done": "लोड {n}/{of} {b} तक पहुँच गया. अगला लोड {q} क्विंटल है, उसका पैसा {at} तक उनसे आना है.",
    "buyer_deal_part_settled": "{b} ने रुकने से पहले {q} क्विंटल लिया. उस हिस्से का हिसाब हो गया: आपको {amount} रुपये. भुगतान के लिए हाँ कहें.",
}

EN = {
    "buyer_deal_visit_asked": ("{b} asks to come to your field and see the crop before bidding. "
                               "You can allow it or refuse."),
    "buyer_deal_forfeit": "{b} did not complete the sale. His deposit of {amount} rupees comes to you.",
    "buyer_deal_led_deposit_in": "{b} paid a deposit of {amount} rupees into the sale account.",
    "buyer_deal_led_deposit_back": "{amount} rupees of {b}'s deposit went back to him.",
    "buyer_deal_led_forfeit": "{b}'s deposit of {amount} rupees came to you.",
    "buyer_deal_led_paid_in": "{b} paid {amount} rupees in full into the sale account.",
    "buyer_deal_led_refund": "{amount} rupees went back to {b} from the sale account.",
    "buyer_deal_led_payout": "{amount} rupees paid out from the sale account, as the slip says.",
    "buyer_deal_load_done": "Load {n} of {of} has reached {b}. The next load, {q} quintal, is to be paid by him by {at}.",
    "buyer_deal_part_settled": "{b} took {q} quintal before stopping. That part is settled: {amount} rupees to you. Say yes to have it paid.",
}
