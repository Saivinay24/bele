"""Hindi: machine drafted on 16 Dec 2026 in plain spoken Hindi, every safety meaning kept from the Kannada
original. NOT native checked yet: the review sheet is docs/LANG_REVIEW.md. A line ending in `# check:` is a word
the drafter was least sure of; the review script lists those first."""

from __future__ import annotations

import unicodedata

from bele.lang import Language

# 1 to 99 in Hindi are each their own word (no rule builds them), so all 99 are written out
ONE_TO_99 = [
    "एक", "दो", "तीन", "चार", "पाँच", "छह", "सात", "आठ", "नौ", "दस",
    "ग्यारह", "बारह", "तेरह", "चौदह", "पंद्रह", "सोलह", "सत्रह", "अठारह", "उन्नीस", "बीस",
    "इक्कीस", "बाईस", "तेईस", "चौबीस", "पच्चीस", "छब्बीस", "सत्ताईस", "अट्ठाईस", "उनतीस", "तीस",
    "इकतीस", "बत्तीस", "तैंतीस", "चौंतीस", "पैंतीस", "छत्तीस", "सैंतीस", "अड़तीस", "उनतालीस", "चालीस",
    "इकतालीस", "बयालीस", "तैंतालीस", "चवालीस", "पैंतालीस", "छियालीस", "सैंतालीस", "अड़तालीस", "उनचास", "पचास",
    "इक्यावन", "बावन", "तिरपन", "चौवन", "पचपन", "छप्पन", "सत्तावन", "अट्ठावन", "उनसठ", "साठ",
    "इकसठ", "बासठ", "तिरसठ", "चौंसठ", "पैंसठ", "छियासठ", "सड़सठ", "अड़सठ", "उनहत्तर", "सत्तर",
    "इकहत्तर", "बहत्तर", "तिहत्तर", "चौहत्तर", "पचहत्तर", "छिहत्तर", "सतहत्तर", "अठहत्तर", "उन्यासी", "अस्सी",
    "इक्यासी", "बयासी", "तिरासी", "चौरासी", "पचासी", "छियासी", "सत्तासी", "अट्ठासी", "नवासी", "नब्बे",
    "इक्यानवे", "बानवे", "तिरानवे", "चौरानवे", "पंचानवे", "छियानवे", "सत्तानवे", "अट्ठानवे", "निन्यानवे",
]
# other spellings of the same numbers that turn up in speech-to-text and SMS
VARIANTS = {"पांच": 5, "छः": 6, "छे": 6, "पन्द्रह": 15, "चौसठ": 64, "उनासी": 79, "अठ्ठाईस": 28,  # check: spellings
            "अट्ठारह": 18, "उन्नचास": 49}


def _number_words() -> dict[str, float]:
    """Every number from 1 to 99 in Hindi, the hundred, thousand and lakh, and the fractions farmers use:
    डेढ़ 1.5, ढाई 2.5, आधा 0.5, पाव 0.25. "साढ़े तीन" (3.5), "सवा दो" (2.25) and "पौने दो" (1.75) are read with
    the modifiers table: the word adds to the number after it."""
    w: dict[str, float] = {word: i for i, word in enumerate(ONE_TO_99, 1)}
    w.update(VARIANTS)
    w.update({"सौ": 100, "हज़ार": 1000, "हजार": 1000, "लाख": 100000, "डेढ़": 1.5, "ढाई": 2.5, "आधा": 0.5,
              "आधे": 0.5, "पाव": 0.25})  # check: पाव (quarter) also means a loaf; only matched inside a span
    return {unicodedata.normalize("NFC", k): v for k, v in w.items()}


MULTIPLIERS = {"सौ": 100, "हज़ार": 1000, "हजार": 1000, "लाख": 100000}
DIGIT_MULTIPLIERS = {"हज़ार": 1000, "हजार": 1000, "लाख": 100000}
MODIFIERS = {"साढ़े": 0.5, "सवा": 0.25, "पौने": -0.25}
DEBT_WORDS = ("उधार", "कर्ज़", "कर्ज", "क़र्ज़", "बकाया", "देना है", "owe", "loan", "udhar", "udhaar")

CROPS = {"maize": "मक्का", "onion": "प्याज़", "tomato": "टमाटर", "potato": "आलू", "ragi": "रागी", "tur": "अरहर"}

NAMES = {
    "(raised his price)": "(भाव बढ़ाया है)",
    "KMF Cattle Feed Plant (Shikaripura)": "केएमएफ़ पशु आहार कारख़ाना (शिकारीपुरा)",
    "Davangere Vegetable Commission Mandi": "दावणगेरे सब्ज़ी कमीशन मंडी",
    "Shivamogga Fresh Tomato Aggregators": "शिवमोग्गा टमाटर ख़रीदार",
    "Harihara Onion and Potato Traders": "हरिहर प्याज़ आलू व्यापारी",
    "Harappanahalli Starch Works": "हरपनहल्ली स्टार्च वर्क्स",
    "Davangere Maize Merchants": "दावणगेरे मक्का व्यापारी",
    "Shivamogga Poultry Feeds": "शिवमोग्गा पोल्ट्री फ़ीड्स",
    "Sri Basaveshwara Traders": "श्री बसवेश्वर ट्रेडर्स",
    "Honnali Commission Mandi": "होन्नाली कमीशन मंडी",
    "Tungabhadra Raitha FPO": "तुंगभद्रा रैता एफ़पीओ",
    "Vijayanagara Grains": "विजयनगर ग्रेन्स",
    "Harihara Feed Mills": "हरिहर फ़ीड मिल्स",
    "Shiva Agro Traders": "शिव एग्रो ट्रेडर्स",
    "Malnad Agro Bulk": "मलनाड एग्रो बल्क",
    "Manjunath": "मंजुनाथ", "Basavaraj": "बसवराज", "Shivappa": "शिवप्पा", "Lakshmamma": "लक्ष्मम्मा",
    "the bank": "बैंक",
}

TAP_WORDS = {"yes": "हाँ", "no": "नहीं", "store": "गोदाम में रखो", "payout": "हाँ, भेज दो", "cancel": "रद्द करो",
             "confirm": "हाँ, पक्का", "mine": "मेरी बताई रकम", "his": "उनकी बताई रकम"}

LISTEN = {"yes": "हाँ, हां, ठीक है, सही है, ok, haan", "no": "नहीं, मत करो, नहीं चाहिए", "choose": "एक, पहला, दो, दूसरा",
          "cancel": "रद्द करो, कैंसल करो, मना कर दो", "interest": "'दो रुपये सैकड़ा'", "half": "'ढाई'", "bag": "बोरी"}

MESSAGES = {
    # ---- the read-back before anything is shared
    "consent_heard": "मैंने सुना: {qty} क्विंटल {crop}।",
    "consent_moisture": " नमी {pct}%।",
    "consent_quote": " आपके व्यापारी ने क्विंटल का {quote} भाव बताया है।",
    "consent_claim": " {t} जी ने जनएआई कैफ़े को बताया है कि आपका बकाया {total} है।",
    "consent_agreed": " {t} जी का आपका कुल बकाया {total} है।",
    "consent_dues": (" {t} जी का आपका बकाया {principal} है, सैकड़ा पर महीने का {rate} रुपये ब्याज, {months} महीने से। "
                     "ब्याज मिलाकर आज तक {total}।"),
    "consent_rate_assumed": (" आपने ब्याज नहीं बताया, इसलिए मैंने सैकड़ा पर महीने का {rate} रुपये मानकर हिसाब लगाया है। "
                             "अलग हो तो बताइए।"),
    "consent_book": " {t} जी की बही में कुछ अलग लिखा हो तो अभी बताइए।",
    "consent_no_dues": " मैंने लिख लिया है कि आपका किसी व्यापारी का कोई बकाया नहीं है।",
    "consent_ask": (" अगर यह सही है, तो पास के ख़रीदारों से भाव पूछूँ? आपका नाम, गाँव, फ़ोन नंबर और बकाया उन्हें पता "
                    "नहीं चलेगा।"),
    # ---- the lender: his own question, his own yes
    "ask_tell_trader": ("एक और सवाल। आपका बकाया कितना है, यह {t} जी से ही पूछकर पक्का कर लूँ? ऐसा करने पर, बाकी लोगों के "
                        "भाव आने के बाद {t} जी को भी उनसे ज़्यादा देने का एक मौका मिलेगा; वे ज़्यादा दें तो आप उन्हीं को बेच "
                        "सकते हैं। इसके लिए उन्हें पता चलेगा कि आप दूसरों से भाव ले रहे हैं। मना करेंगे तो मैं उन्हें अभी कुछ "
                        "नहीं बताऊँगा; बिक्री के पैसे से उनका बकाया चुकने पर ही उन्हें पता चलेगा।"),
    "last_look_skipped": "ठीक है। {t} जी को अभी कुछ नहीं बताऊँगा। ख़रीदारों से पूछ रहा हूँ।",
    "trader_agreed": "{t} जी ने बकाया {total} मान लिया है।",
    "dues_dispute": ("{t} जी की बही में {his} लिखा है। आपने {mine} बताया। बिक्री से कौन सी रकम दी जाए? एक: आपकी बताई "
                     "{mine}। दो: उनकी बताई {his}। एक कहेंगे तो बाकी का फ़र्क पर्ची पर लिख दूँगा; वह मैं नहीं दूँगा।"),
    "dues_dispute_his": "ठीक है। बिक्री से {t} जी को उनकी बताई {paying} दूँगा।",
    "dues_dispute_mine": ("ठीक है। बिक्री से {t} जी को {paying} दूँगा। वे जो {disputed} और माँगते हैं, वह आप दोनों के बीच "
                          "की बात है; पर्ची पर लिखा रहेगा।"),
    # ---- the bid round
    "bids_open": "{n} ख़रीदारों से पूछा है। वे भाव लगा दें तो बताऊँगा। एक का भाव दूसरे को पता नहीं चलता।",
    "widened": "कम ख़रीदारों ने ही भाव दिया है। थोड़ा और दूर के ख़रीदारों से पूछ रहा हूँ।",
    # ---- the offers
    "days_same": "उसी दिन",
    "days_in_1": "{n} दिन में",
    "days_in_n": "{n} दिन में",
    "first_bank": " पहले बैंक के कर्ज़ में {amount}।",
    "first_trader": " पहले {t} जी को {amount}।",
    "first_truck": " ट्रक {amount}।",
    "options_none": "अभी कोई भाव नहीं है।",
    "below_min": " (आपके बताए कम से कम भाव से नीचे)",
    "options_best": "सबसे अच्छा भाव: {buyer}, क्विंटल का {price}।{first} आपके हाथ में {in_hand}, {when}{low}।",
    "options_dues_left": " {t} जी का {left} फिर भी बकाया रहेगा।",
    "options_others": " दूसरे भाव: ",
    "options_other": "{i}. {buyer}, आपके हाथ में {in_hand}, {when}{low}।",
    "options_reserve": (" कोई भी भाव आपके बताए कम से कम {reserve} तक नहीं पहुँचा। चाहें तो फिर भी चुन सकते हैं, या 'नहीं' "
                        "कहिए।"),
    "options_matched": " दूसरों के भाव देखकर {t} जी ने सबसे ज़्यादा भाव दिया है।",
    "options_store": (" गोदाम में रखें तो {days} दिन में क्विंटल का कम से कम {low} मिलने की उम्मीद है (पिछले सालों में दस "
                      "में से आठ बार इतना तो मिला है)। गोदाम पर कर्ज़ मिल जाता है।"),
    "options_wait_risky": " रुकने से ज़्यादा मिल सकता है, पर भाव गिरने का ख़तरा भी है। अभी बेचना सुरक्षित है।",
    "options_sell_now": " रुकने में फ़ायदा नहीं दिखता, अभी बेचना अच्छा है।",
    "options_say_one": " यह चाहिए तो 'एक' कहिए।",
    "options_say_two": " कौन सा चाहिए? एक या दो कहिए।",
    "options_say_three": " कौन सा चाहिए? एक, दो या तीन कहिए।",
    "village_load_1": ("आपके गाँव का {n} और किसान यही फ़सल बेच रहा है। सबकी फ़सल {buyer} को एक ही ट्रक में जाए तो आपका "
                       "ट्रक का ख़र्च {gain} कम होगा; उतना पैसा आपके हाथ में ज़्यादा आएगा।"),
    "village_load_n": ("आपके गाँव के {n} और किसान यही फ़सल बेच रहे हैं। सबकी फ़सल {buyer} को एक ही ट्रक में जाए तो आपका "
                       "ट्रक का ख़र्च {gain} कम होगा; उतना पैसा आपके हाथ में ज़्यादा आएगा।"),
    "quote_is_better": ("ध्यान दीजिए: आपके व्यापारी का बताया क्विंटल का {quote} इन सब भावों से ज़्यादा हाथ में देता है। इनमें "
                        "से कोई भी लेना ज़रूरी नहीं है।"),
    "dues_not_covered": "ध्यान दीजिए: {t} जी का बकाया {dues} है। इस बिक्री से पूरा नहीं चुकेगा, लगभग {carried} बचेगा।",
    # ---- his choice, read back for the second yes
    "confirm_sale": ("आपने चुना {buyer}। {qty} क्विंटल, क्विंटल का {price}: कुल {gross}।{first} आपके हाथ में {in_hand}, "
                     "{when}। ख़रीदार का पैसा आने के बाद ही ट्रक आएगा। लादने से पहले आपके खेत पर ही तौल और नमी देखेंगे; "
                     "आपके बताए से अलग निकला तो पैसा भेजने से पहले नया हिसाब पढ़कर सुनाऊँगा। यह बिक्री पक्की कर दूँ?"),
    "confirm_store_loan_1": ("आपने गोदाम चुना है। फ़सल गोदाम में जाएगी; उस पर {loan} का कर्ज़, सैकड़ा पर महीने का लगभग {m} "
                             "रुपया ब्याज।"),
    "confirm_store_loan_n": ("आपने गोदाम चुना है। फ़सल गोदाम में जाएगी; उस पर {loan} का कर्ज़, सैकड़ा पर महीने का लगभग {m} "
                             "रुपये ब्याज।"),
    "confirm_store_trader": " उसमें से पहले {t} जी को {amount}।",
    "confirm_store_end": (" अभी आपके हाथ में {to_farmer}। कर्ज़ और ब्याज बाद में फ़सल बिकने पर कटेगा। जनएआई कैफ़े के सहायक "
                          "सिर्फ़ इस बात के गवाह हैं कि यह आपको पढ़कर सुनाया गया; कर्ज़ के लिए वे ज़मानत नहीं देते। पक्का कर "
                          "दूँ?"),
    # ---- the sale, the money, the truck
    "sale_agreed": ("{buyer} के साथ बिक्री तय हो गई है। उन्हें {by} पैसा जमा करना है। पैसा आने तक ट्रक नहीं आएगा। ट्रक "
                    "लदने तक आप रद्द कर सकते हैं।"),
    "by_today": "आज ही",
    "by_within_1": "{n} दिन के अंदर",
    "by_within_n": "{n} दिन के अंदर",
    "funds_in": "{buyer} का पैसा जमा हो गया है। अब ट्रक बुक कर रहा हूँ।",
    "payment_chased": ("ख़रीदार का पैसा अभी नहीं आया, इसलिए ट्रक नहीं भेजा। आपकी फ़सल आपके पास ही है। याद दिलाया है "
                       "({n})।"),
    "buyer_did_not_pay": "{buyer} ने पैसा जमा नहीं किया, इसलिए उनका भाव हटा दिया है। आपकी फ़सल आपके पास ही है।",
    "buyer_backed_out": "{buyer} पीछे हट गए। बाकी भाव फिर से बताता हूँ, आप ही चुनिए।",
    "sale_cancelled": "{buyer} के साथ बिक्री रद्द हो गई है। आपकी फ़सल आपके पास ही है।",
    "offers_expired": "ये भाव दो दिन से पुराने हैं। ख़रीदारों से फिर से पूछ रहा हूँ।",
    "clock_morning": "सुबह",
    "clock_afternoon": "दोपहर",
    "clock_evening": "शाम",
    "clock_night": "रात",
    "clock_time": "{part} {h}:{mm}",
    "truck_booked": "ट्रक बुक हो गया है।{when}{extra}",
    "truck_when": " {clock} बजे आएगा।",
    "truck_shared_1": " आपके गाँव के {n} और आदमी के साथ बाँटा है, ख़र्च कम।",
    "truck_shared_n": " आपके गाँव के {n} और लोगों के साथ बाँटा है, ख़र्च कम।",
    "truck_rebooked": "ट्रक रद्द हो गया। दूसरा ट्रक बुक कर दिया है, आपको कुछ नहीं करना है।",
    # ---- the slip and the payout
    "slip_weighed": "तौल {weighed} क्विंटल आया है (आपने {declared} बताया था)। ",
    "slip_moisture": "नमी {pct}% आई है; ख़रीदारों को पहले से दिखाई गई तालिका के हिसाब से भाव में {cut} प्रतिशत कटौती। ",
    "slip_claim": "ख़रीदार ने अपने गेट पर ज़्यादा कटौती माँगी है; वह नहीं लगाई, कैफ़े को बता दिया है। ",
    "slip_total": "कुल बिक्री {gross}।",
    "slip_loan": " गोदाम का कर्ज़ ब्याज समेत {amount} पहले बैंक को चुकाया जाएगा।",
    "slip_trader_part": (" {t} जी का बकाया ब्याज समेत {dues}। इस बिक्री से {amount} उन्हें दिया जाएगा; {owed} फिर भी "
                         "बकाया रहेगा।"),
    "slip_trader_full": " {t} जी का बकाया ब्याज समेत {amount} पहले पूरा चुकाया जाएगा।",
    "slip_after_loan_paid": " कर्ज़ के बाद बचा {t} जी का बकाया {amount} भी चुकाया जाएगा।",
    "slip_after_loan_owed": " {t} जी का {amount} फिर भी बकाया रहेगा।",
    "slip_disputed": " {t} जी जो {amount} और माँगते हैं, उसका फ़ैसला अभी नहीं हुआ; वह नहीं दिया गया।",
    "slip_truck": " ट्रक {amount}।",
    "slip_to_you": " आपके खाते में {amount}।",
    "slip_to_you_payee": " आपके खाते में {amount} ({payee} के नाम वाला खाता)।",
    "slip_told": " (चुनते समय मैंने {amount} बताया था।)",
    "slip_ask": " पैसा भेज दूँ?",
    "payout_held": ("ठीक है, पैसा किसी को नहीं भेजा। वह सुरक्षित है। जनएआई कैफ़े के सहायक आपको फ़ोन करेंगे। जब आप राज़ी हों "
                    "तो 'हाँ' कहिए।"),
    "paid_credited": "{amount} आपके खाते में जमा हो गया है।",
    "paid_receipt_full": " {t} जी को {amount} मिल गया है; उन्होंने रसीद दी है कि आपका हिसाब पूरा चुक गया।",
    "paid_receipt_part": " {t} जी को {amount} मिल गया है; उन्होंने इसकी रसीद कुछ हिस्से की अदायगी के तौर पर दी है।",
    "paid_no_receipt": (" {t} जी को {amount} भेज दिया है। उन्होंने अभी रसीद नहीं दी; बैंक का रेफ़रेंस नंबर {utr} आपका "
                        "सबूत है। कैफ़े वाले उनसे पूछेंगे।"),
    "paid_thanks": " धन्यवाद।",
    # ---- storage
    "loan_slip_receipt": "गोदाम की रसीद आ गई है; उसका नंबर SMS में है। {loan} का कर्ज़ मंज़ूर हो गया है।",
    "loan_slip_trader_part": (" पहले {t} जी को {amount}। {owed} फिर भी बकाया रहेगा; फ़सल बिकने पर बैंक के बाद वह चुकाया "
                              "जाएगा।"),
    "loan_slip_trader_full": " पहले {t} जी का बकाया {amount} पूरा चुकाया जाएगा।",
    "loan_slip_ask": " आपको {amount}। पैसा भेज दूँ?",
    "stored_owed": ("फ़सल गोदाम में सुरक्षित है। व्यापारी का {owed} अभी बकाया है, बिक्री से चुकाएँगे। भाव बढ़ने पर मैं ख़ुद "
                    "बताऊँगा।"),
    "stored_clear": "फ़सल गोदाम में सुरक्षित है। व्यापारी का बकाया चुक गया है। भाव बढ़ने पर मैं ख़ुद बताऊँगा।",
    "loan_rejected": "गोदाम का कर्ज़ नहीं मिला। अब बेचने के भाव बताता हूँ।",
    # ---- stops
    "stopped": "मैं यहीं रुक रहा हूँ। जनएआई कैफ़े के सहायक आपको फ़ोन करेंगे।",
    "need_approval": "इसके लिए आपकी हाँ चाहिए। 'हाँ' कहिए।",
}

LANG = Language(
    code="hi", name="हिंदी", name_en="Hindi", script="Devanagari", script_range=("ऀ", "ॿ"),
    digits="०१२३४५६७८९", region="India", mix="English",
    number_words=_number_words(), multipliers=MULTIPLIERS, digit_multipliers=DIGIT_MULTIPLIERS, debt_words=DEBT_WORDS,
    listen=LISTEN, crops=CROPS, names=NAMES, tap_words=TAP_WORDS,
    speech_locale="hi-IN", voice="hi-IN-MadhurNeural", alt_voice="hi-IN-SwaraNeural", voice_env="AZURE_SPEECH_VOICE_HI",
    messages=MESSAGES, modifiers=MODIFIERS, nfc=True,
)


# --- demand view ---
# who needs his crop this week, said once before the consent question. A count by kind; never a name, never a price
DEMAND_MESSAGES = {
    "demand_line_1": ("इस हफ़्ते {km} किलोमीटर के अंदर {n} ख़रीदार को {crop} चाहिए: {kinds}। भाव सिर्फ़ बंद बोली में "
                      "आएगा।"),
    "demand_line_n": ("इस हफ़्ते {km} किलोमीटर के अंदर {n} ख़रीदारों को {crop} चाहिए: {kinds}। भाव सिर्फ़ बंद बोली "
                      "में आएगा।"),
    "demand_none": ("इस हफ़्ते {km} किलोमीटर के अंदर किसी ख़रीदार ने {crop} की ज़रूरत नहीं बताई है। फिर भी मैं पास के "
                    "सभी ख़रीदारों से पूछूँगा।"),
    "demand_trader_1": "{n} मंडी व्यापारी",
    "demand_trader_n": "{n} मंडी व्यापारी",
    "demand_processor_1": "{n} मिल",
    "demand_processor_n": "{n} मिलें",
    "demand_fpo_1": "{n} किसान कंपनी",
    "demand_fpo_n": "{n} किसान कंपनियाँ",
    "demand_bulk_1": "{n} थोक ख़रीदार",
    "demand_bulk_n": "{n} थोक ख़रीदार",
    "demand_retailer_1": "{n} दुकान",
    "demand_retailer_n": "{n} दुकानें",
}
MESSAGES.update(DEMAND_MESSAGES)
# the two stores added with the demand view, as they are read out
STORE_NAMES = {
    "Hasiru Mart (Davangere store)": "हसिरु मार्ट (दावणगेरे दुकान)",
    "Tunga Fresh Store (Shivamogga)": "तुंगा फ्रेश स्टोर (शिवमोग्गा)",
}

# --- call channel ---
# Only on a phone call (P1-B; the telephone line is simulated). Machine drafted 16 Dec 2026 in plain spoken Hindi,
# native check pending.
MESSAGES.update({
    "call_hello": "नमस्ते, मैं बेले हूँ। आपकी फ़सल बेचने में मदद करता हूँ।",
    "call_pin": " अपना {n} अंकों का कॉल पिन कीपैड पर दबाइए।",
    "call_pin_wrong": "यह पिन सही नहीं है। फिर से दबाइए।",
    "call_pin_locked": ("{n} बार गलत पिन आया, इसलिए इस नंबर का कॉल पिन बंद कर दिया है। अपने फ़ोन पर आए कोड से "
                        "जनएआई कैफ़े में नया पिन बनवाइए, फिर दोबारा फ़ोन कीजिए। नमस्ते।"),
    "call_no_pin": ("इस नंबर का कॉल पिन नहीं बना है, इसलिए फ़ोन पर आपकी बिक्री नहीं खोल सकता। जनएआई कैफ़े में या "
                    "बेले ऐप में पिन बनाइए, फिर दोबारा फ़ोन कीजिए। नमस्ते।"),
    "call_not_registered": "यह नंबर बेले में दर्ज नहीं है। जनएआई कैफ़े आइए। नमस्ते।",
    "call_say_lot": ("बीप के बाद बताइए कि क्या बेचना है: कौन सी फ़सल, कितनी, कब तैयार होगी, और किसी व्यापारी का "
                     "बकाया हो तो कितना और कितने ब्याज पर।"),
    "call_say_again": "आपने जो कहा, वह सब मुझे पक्का समझ नहीं आया। बीप के बाद एक बार फिर बताइए।",
    "call_go_cafe": "अब भी पक्का समझ नहीं आया, इसलिए बिक्री में कुछ नहीं डाला। जनएआई कैफ़े जाइए, वहाँ मदद मिलेगी। नमस्ते।",
    "call_hold": "थोड़ा रुकिए, आपकी बात सुन रहा हूँ।",
    "call_keys_yes_no": " हाँ के लिए 1 दबाइए, ना के लिए 2 दबाइए। बोलकर भी बता सकते हैं।",
    "call_keys_choose_1": " यह लेना है तो 1 दबाइए। बोलकर भी बता सकते हैं।",
    "call_keys_choose_n": " जो चाहिए उसका नंबर दबाइए, 1 से {n} तक। बोलकर भी बता सकते हैं।",
    "call_repeat": "माफ़ कीजिए, समझ नहीं आया। ",
    "call_too_many": "मुझे समझ नहीं आया, इसलिए कुछ नहीं किया। दोबारा फ़ोन कीजिए, या जनएआई कैफ़े जाइए। नमस्ते।",
    "call_wait_bids": (" ख़रीदारों के भाव आने में कुछ घंटे लगेंगे। उसके बाद इसी नंबर पर फिर फ़ोन कीजिए, बात वहीं से "
                       "आगे बढ़ेगी। नमस्ते।"),
    "call_wait_money": " बाद में इसी नंबर पर फिर फ़ोन कीजिए, बात वहीं से आगे बढ़ेगी। नमस्ते।",
    "call_not_on_call": "उसके लिए बेले ऐप इस्तेमाल कीजिए, या जनएआई कैफ़े जाइए। नमस्ते।",
    "call_store_at_cafe": " फ़सल गोदाम में रखकर कर्ज़ लेने का रास्ता भी है, पर वह जनएआई कैफ़े में चुनना होगा, फ़ोन पर नहीं।",
    "call_dispute_cafe": "{t} जी के हिसाब और आपके बताए हिसाब में फ़र्क है। इसे जनएआई कैफ़े में सुलझाइए। नमस्ते।",
    "call_goodbye": " नमस्ते।",
})

# --- the levels of the final spec: their sentences live in lang/more/, one file per level ---
from bele.lang import more as _more  # noqa: E402

_more.add_to(MESSAGES, "hi")
