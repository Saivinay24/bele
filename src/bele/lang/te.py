"""Telugu: machine drafted on 16 Dec 2026 in spoken farmer register (the way a helper in a village in Andhra or
Telangana would say it), every safety meaning kept from the Kannada original. NOT native checked yet: the review
sheet is docs/LANG_REVIEW.md. A line ending in `# check:` is a word the drafter was least sure of; the review
script lists those first."""

from __future__ import annotations

import unicodedata

from bele.lang import Language

UNITS = {"ఒకటి": 1, "రెండు": 2, "మూడు": 3, "నాలుగు": 4, "ఐదు": 5, "ఆరు": 6, "ఏడు": 7, "ఎనిమిది": 8, "తొమ్మిది": 9}
TEENS = {"పది": 10, "పదకొండు": 11, "పన్నెండు": 12, "పదమూడు": 13, "పద్నాలుగు": 14, "పదిహేను": 15, "పదహారు": 16,
         "పదిహేడు": 17, "పద్దెనిమిది": 18, "పందొమ్మిది": 19}
TENS = {"ఇరవై": 20, "ముప్పై": 30, "నలభై": 40, "యాభై": 50, "అరవై": 60, "డెబ్బై": 70, "ఎనభై": 80, "తొంభై": 90}
# spellings heard and written for the same number
VARIANTS = {"ఒక": 1, "అయిదు": 5, "పదిహెను": 15, "పంతొమ్మిది": 19, "ముప్ఫై": 30, "నలబై": 40, "యాబై": 50,  # check: spelling variants
            "డెబ్భై": 70, "తొంబై": 90}
# the vowel sign a vowel-initial unit takes when it joins a tens word as one word: ఇరవై + ఐదు -> ఇరవయ్యైదు
JOIN_SIGN = {"ఒ": "ొ", "ఐ": "ై", "ఆ": "ా", "ఏ": "ే", "ఎ": "ె"}


def _number_words() -> dict[str, float]:
    """Every number from 1 to 99 in Telugu, the hundreds, thousands and lakhs, and the halves and quarters.

    21 to 99 are usually said as two words (ఇరవై ఐదు); `numbers_in` adds them up. They are also heard as one word,
    either run together (ఇరవైఐదు) or with the spoken join, where the tens word ends in -య్య and a vowel-initial unit
    takes its vowel sign (ఇరవయ్యైదు 25, ముప్పయ్యొకటి 31, నలభయ్యారు 46). Both one-word forms are in the table."""
    w: dict[str, float] = {**UNITS, **TEENS, **TENS, **VARIANTS}
    tens_all = {**TENS, **{k: v for k, v in VARIANTS.items() if v % 10 == 0 and v >= 30}}
    for tw, tens in tens_all.items():
        for uw, u in UNITS.items():
            w[tw + uw] = tens + u  # run together: ఇరవైరెండు
            if uw[0] in JOIN_SIGN:  # spoken join: ఇరవయ్యైదు
                w[tw[:-1] + "య్య" + JOIN_SIGN[uw[0]] + uw[1:]] = tens + u
        w[tw[:-1] + "య్యి"] = tens  # ఇరవయ్యి, said before a pause
    w.update({"వంద": 100, "వందలు": 100, "వందల": 100, "నూరు": 100, "నూట": 100, "వెయ్యి": 1000, "వేయి": 1000,
              "వేలు": 1000, "వేల": 1000, "లక్ష": 100000, "లక్షలు": 100000, "లక్షల": 100000,
              "అర": 0.5, "పావు": 0.25, "ముప్పావు": 0.75})  # check: అర is also an everyday word (half)
    for word, n in list(UNITS.items()) + [("పది", 10)]:
        w[word + "న్నర"] = n + 0.5  # and a half: ఒకటిన్నర 1.5, రెండున్నర 2.5
    return {unicodedata.normalize("NFC", k): v for k, v in w.items()}


MULTIPLIERS = {"వంద": 100, "వందలు": 100, "వందల": 100, "నూరు": 100, "నూట": 100, "వెయ్యి": 1000, "వేయి": 1000,
               "వేలు": 1000, "వేల": 1000, "లక్ష": 100000, "లక్షలు": 100000, "లక్షల": 100000}
DIGIT_MULTIPLIERS = {"వెయ్యి": 1000, "వేయి": 1000, "వేలు": 1000, "వేల": 1000, "లక్ష": 100000}
DEBT_WORDS = ("బాకీ", "అప్పు", "ఇవ్వాలి", "ఇవ్వాల్సి", "కట్టాలి", "owe", "loan", "udhar", "udhaar")

CROPS = {
    "maize": "మొక్కజొన్న",
    "onion": "ఉల్లిపాయలు",  # check: Telangana says ఉల్లిగడ్డ
    "tomato": "టమాటా",
    "potato": "బంగాళదుంప",  # check: Telangana says ఆలుగడ్డ
    "ragi": "రాగులు",
    "tur": "కందులు",
}

NAMES = {
    "(raised his price)": "(ధర పెంచారు)",
    "KMF Cattle Feed Plant (Shikaripura)": "కేఎంఎఫ్ పశువుల దాణా ఫ్యాక్టరీ (శికారిపుర)",
    "Davangere Vegetable Commission Mandi": "దావణగెరె కూరగాయల కమీషన్ మండి",
    "Shivamogga Fresh Tomato Aggregators": "శివమొగ్గ టమాటా కొనుగోలుదారులు",  # check: "Aggregators" said as buyers
    "Harihara Onion and Potato Traders": "హరిహర ఉల్లి ఆలుగడ్డ వ్యాపారులు",
    "Harappanahalli Starch Works": "హరపనహళ్ళి స్టార్చ్ వర్క్స్",
    "Davangere Maize Merchants": "దావణగెరె మొక్కజొన్న వ్యాపారులు",
    "Shivamogga Poultry Feeds": "శివమొగ్గ పౌల్ట్రీ ఫీడ్స్",
    "Sri Basaveshwara Traders": "శ్రీ బసవేశ్వర ట్రేడర్స్",
    "Honnali Commission Mandi": "హొన్నాళి కమీషన్ మండి",
    "Tungabhadra Raitha FPO": "తుంగభద్ర రైతు ఎఫ్‌పీఓ",
    "Vijayanagara Grains": "విజయనగర గ్రెయిన్స్",
    "Harihara Feed Mills": "హరిహర ఫీడ్ మిల్స్",
    "Shiva Agro Traders": "శివ ఆగ్రో ట్రేడర్స్",
    "Malnad Agro Bulk": "మలెనాడు ఆగ్రో బల్క్",
    "Manjunath": "మంజునాథ్", "Basavaraj": "బసవరాజ్", "Shivappa": "శివప్ప", "Lakshmamma": "లక్ష్మమ్మ",
    "the bank": "బ్యాంకు",
}

TAP_WORDS = {"yes": "అవును", "no": "వద్దు", "store": "గోదాములో పెట్టండి", "payout": "అవును, పంపండి",
             "cancel": "రద్దు చేయండి", "confirm": "అవును, ఖాయం", "mine": "నేను చెప్పిన మొత్తం",
             "his": "ఆయన చెప్పిన మొత్తం"}

LISTEN = {"yes": "అవును, సరే, ఓకే, హా, ok, haan", "no": "వద్దు, లేదు, కాదు", "choose": "ఒకటి, మొదటిది, రెండు, రెండోది",
          "cancel": "రద్దు, క్యాన్సిల్, వద్దు అని చేయండి", "interest": "'వందకు రెండు రూపాయల వడ్డీ'", "half": "'రెండున్నర'",
          "bag": "బస్తా"}

MESSAGES = {
    # ---- the read-back before anything is shared
    "consent_heard": "నేను విన్నది: {qty} క్వింటాళ్ళ {crop}.",
    "consent_moisture": " తేమ {pct}%.",
    "consent_quote": " మీ వ్యాపారి చెప్పిన ధర క్వింటాలుకు {quote}.",
    "consent_claim": " {t} గారు జన్‌ఏఐ కేఫ్‌కి మీ బాకీ {total} అని చెప్పారు.",
    "consent_agreed": " {t} గారికి మీ బాకీ మొత్తం {total}.",
    "consent_dues": (" {t} గారికి మీ బాకీ {principal}, వందకు నెలకు {rate} రూపాయల వడ్డీ, {months} నెలల నుంచి. "
                     "వడ్డీతో కలిపి ఈరోజుకి {total}."),
    "consent_rate_assumed": " మీరు వడ్డీ చెప్పలేదు, అందుకే వందకు నెలకు {rate} రూపాయలు అని లెక్క వేశాను. వేరే అయితే చెప్పండి.",
    "consent_book": " {t} గారి పుస్తకంలో వేరేగా ఉంటే ఇప్పుడే చెప్పండి.",
    "consent_no_dues": " మీకు ఏ వ్యాపారికీ బాకీ లేదని రాసుకున్నాను.",
    "consent_ask": (" ఇది సరైతే, దగ్గర్లో ఉన్న కొనేవాళ్ళని ధర అడగనా? మీ పేరు, ఊరు, ఫోన్ నంబర్, బాకీ వాళ్ళకి "
                    "తెలియదు."),
    # ---- the lender: his own question, his own yes
    "ask_tell_trader": ("ఇంకో ప్రశ్న. మీ బాకీ ఎంతో {t} గారినే అడిగి ఖాయం చేయనా? అలా చేస్తే, వేరేవాళ్ళ ధరలు వచ్చాక "
                        "వాటికంటే ఎక్కువ ఇవ్వడానికి {t} గారికి కూడా ఒక అవకాశం వస్తుంది; ఆయన ఇస్తే మీరు ఆయనకే అమ్మొచ్చు. "
                        "దీనికోసం, మీరు వేరే ధరలు అడుగుతున్నారని ఆయనకి తెలుస్తుంది. వద్దు అంటే, ఆయనకి ఇప్పుడు ఏమీ "
                        "చెప్పను; అమ్మకం డబ్బుల్లోంచి ఆయన బాకీ తీరినప్పుడే ఆయనకి తెలుస్తుంది."),
    "last_look_skipped": "సరే. {t} గారికి ఇప్పుడు ఏమీ చెప్పను. కొనేవాళ్ళని అడుగుతున్నాను.",
    "trader_agreed": "{t} గారు బాకీ {total} అని ఒప్పుకున్నారు.",
    "dues_dispute": ("{t} గారి పుస్తకంలో {his} ఉంది. మీరు చెప్పింది {mine}. అమ్మకంలోంచి ఏ మొత్తం ఇవ్వాలి? ఒకటి: "
                     "మీరు చెప్పిన {mine}. రెండు: ఆయన చెప్పిన {his}. ఒకటి అంటే, మిగిలిన తేడాని చీటీలో రాస్తాను; "
                     "అది నేను ఇవ్వను."),
    "dues_dispute_his": "సరే. అమ్మకంలోంచి {t} గారికి ఆయన చెప్పిన {paying} ఇస్తాను.",
    "dues_dispute_mine": ("సరే. అమ్మకంలోంచి {t} గారికి {paying} ఇస్తాను. ఆయన అడిగే ఇంకా {disputed} మీ ఇద్దరి మధ్య "
                          "విషయం; చీటీలో రాసి ఉంచుతాను."),
    # ---- the bid round
    "bids_open": "{n} మంది కొనేవాళ్ళని అడిగాను. వాళ్ళు ధర వేశాక చెప్తాను. ఒకరి ధర ఇంకొకరికి తెలియదు.",
    "widened": "కొద్దిమంది మాత్రమే ధర వేశారు. ఇంకొంచెం దూరంలో ఉన్న కొనేవాళ్ళని అడుగుతున్నాను.",
    # ---- the offers
    "days_same": "అదే రోజు",
    "days_in_1": "{n} రోజులో",
    "days_in_n": "{n} రోజుల్లో",
    "first_bank": " ముందు బ్యాంకు అప్పుకి {amount}.",
    "first_trader": " ముందు {t} గారికి {amount}.",
    "first_truck": " లారీ {amount}.",
    "options_none": "ఇప్పుడు ఏ ధరా లేదు.",
    "below_min": " (మీరు చెప్పిన కనీస ధర కంటే తక్కువ)",
    "options_best": "మంచి ధర: {buyer}, క్వింటాలుకు {price}.{first} మీ చేతికి {in_hand}, {when}{low}.",
    "options_dues_left": " {t} గారికి ఇంకా {left} బాకీ మిగులుతుంది.",
    "options_others": " వేరే దారులు: ",  # check: "options" as దారులు; ఎంపికలు is more bookish
    "options_other": "{i}. {buyer}, మీ చేతికి {in_hand}, {when}{low}.",
    "options_reserve": (" మీరు చెప్పిన కనీస ధర {reserve} కి ఏ ధరా చేరలేదు. కావాలంటే ఎంచుకోవచ్చు, లేదా 'వద్దు' అని "
                        "చెప్పండి."),
    "options_matched": " వేరేవాళ్ళ ధరలు చూసి, {t} గారు అందరికంటే ఎక్కువ ధర ఇచ్చారు.",
    "options_store": (" నిల్వ చేస్తే {days} రోజుల్లో క్వింటాలుకు కనీసం {low} వచ్చే అవకాశం ఉంది (వెనకటి ఏళ్ళలో "
                      "పదిసార్లలో ఎనిమిదిసార్లు కనీసం ఇంత వచ్చింది). గోదాము మీద అప్పు దొరుకుతుంది."),
    "options_wait_risky": " ఆగితే ఎక్కువ రావచ్చు, కానీ ధర పడిపోయే ప్రమాదం కూడా ఉంది. ఇప్పుడు అమ్మడమే సురక్షితం.",
    "options_sell_now": " ఆగితే లాభం కనిపించడం లేదు, ఇప్పుడు అమ్మడమే మంచిది.",
    "options_say_one": " ఇది కావాలంటే 'ఒకటి' అని చెప్పండి.",
    "options_say_two": " ఏది కావాలి? ఒకటి లేదా రెండు అని చెప్పండి.",
    "options_say_three": " ఏది కావాలి? ఒకటి, రెండు లేదా మూడు అని చెప్పండి.",
    "village_load_1": ("మీ ఊరిలో ఇంకో {n} రైతు కూడా ఇదే పంట అమ్ముతున్నారు. అందరి పంట {buyer} వాళ్ళకి ఒకే లారీలో "
                       "వెళ్తే, మీకు లారీ ఖర్చు {gain} తగ్గుతుంది; అంత డబ్బు మీ చేతికి ఎక్కువ వస్తుంది."),
    "village_load_n": ("మీ ఊరిలో ఇంకా {n} మంది రైతులు ఇదే పంట అమ్ముతున్నారు. అందరి పంట {buyer} వాళ్ళకి ఒకే లారీలో "
                       "వెళ్తే, మీకు లారీ ఖర్చు {gain} తగ్గుతుంది; అంత డబ్బు మీ చేతికి ఎక్కువ వస్తుంది."),
    "quote_is_better": ("గమనించండి: మీ వ్యాపారి చెప్పిన క్వింటాలుకు {quote} ధర ఈ ధరలన్నిటికంటే మీ చేతికి ఎక్కువ "
                        "ఇస్తుంది. వీటిలో ఏదీ తీసుకోవాల్సిన అవసరం లేదు."),
    "dues_not_covered": ("గమనించండి: {t} గారికి బాకీ {dues}. ఈ అమ్మకంతో పూర్తిగా తీరదు, సుమారు {carried} "
                         "మిగులుతుంది."),
    # ---- his choice, read back for the second yes
    "confirm_sale": ("మీరు ఎంచుకున్నది {buyer}. {qty} క్వింటాళ్ళు, క్వింటాలుకు {price}: మొత్తం {gross}.{first} "
                     "మీ చేతికి {in_hand}, {when}. కొనేవాళ్ళ డబ్బు వచ్చాకే లారీ వస్తుంది. లోడ్ చేసే ముందు మీ "
                     "పొలంలోనే తూకం, తేమ చూస్తాం; మీరు చెప్పినదానికంటే వేరేగా వస్తే, డబ్బు పంపే ముందు కొత్త లెక్క "
                     "చదివి చెప్తాను. ఈ అమ్మకం ఖాయం చేయనా?"),
    "confirm_store_loan_1": ("మీరు గోదాము ఎంచుకున్నారు. పంట గోదాముకి వెళ్తుంది; దాని మీద {loan} అప్పు, వందకు "
                             "నెలకు సుమారు {m} రూపాయి వడ్డీ."),
    "confirm_store_loan_n": ("మీరు గోదాము ఎంచుకున్నారు. పంట గోదాముకి వెళ్తుంది; దాని మీద {loan} అప్పు, వందకు "
                             "నెలకు సుమారు {m} రూపాయల వడ్డీ."),
    "confirm_store_trader": " అందులోంచి ముందు {t} గారికి {amount}.",
    "confirm_store_end": (" ఇప్పుడు మీ చేతికి {to_farmer}. అప్పు, వడ్డీ తర్వాత పంట అమ్మినప్పుడు అందులోంచి పోతాయి. "
                          "జన్‌ఏఐ కేఫ్ సహాయకులు ఇది మీకు చదివి చెప్పారని సాక్షి మాత్రమే; అప్పుకి వాళ్ళు "
                          "జామీను కాదు. ఖాయం చేయనా?"),  # check: జామీను (guarantor), plain enough?
    # ---- the sale, the money, the truck
    "sale_agreed": ("{buyer} వాళ్ళతో అమ్మకం కుదిరింది. వాళ్ళు {by} డబ్బు జమ చేయాలి. డబ్బు వచ్చేవరకు లారీ రాదు. "
                    "లారీ లోడ్ అయ్యేవరకు మీరు రద్దు చేయొచ్చు."),
    "by_today": "ఈరోజే",
    "by_within_1": "{n} రోజులోపు",
    "by_within_n": "{n} రోజుల్లోపు",
    "funds_in": "{buyer} వాళ్ళ డబ్బు జమ అయ్యింది. ఇప్పుడు లారీ బుక్ చేస్తున్నాను.",
    "payment_chased": ("కొనేవాళ్ళ డబ్బు ఇంకా రాలేదు, అందుకే లారీ పంపలేదు. మీ పంట మీ దగ్గరే ఉంది. గుర్తు చేశాను "
                       "({n})."),
    "buyer_did_not_pay": "{buyer} వాళ్ళు డబ్బు జమ చేయలేదు, అందుకే వాళ్ళ ధరని తీసేశాను. మీ పంట మీ దగ్గరే ఉంది.",
    "buyer_backed_out": "{buyer} వాళ్ళు వెనక్కి తగ్గారు. మిగిలిన దారులు మళ్ళీ చెప్తాను, మీరే ఎంచుకోండి.",
    "sale_cancelled": "{buyer} వాళ్ళతో అమ్మకం రద్దు అయ్యింది. మీ పంట మీ దగ్గరే ఉంది.",
    "offers_expired": "ఈ ధరలు రెండు రోజుల కంటే పాతవి. కొనేవాళ్ళని మళ్ళీ అడుగుతున్నాను.",
    "clock_morning": "ఉదయం",
    "clock_afternoon": "మధ్యాహ్నం",
    "clock_evening": "సాయంత్రం",
    "clock_night": "రాత్రి",
    "clock_time": "{part} {h}:{mm}",
    "truck_booked": "లారీ బుక్ అయ్యింది.{when}{extra}",
    "truck_when": " {clock} కి వస్తుంది.",
    "truck_shared_1": " మీ ఊరిలో ఇంకో {n} మనిషితో కలిసి పంచుకుంటున్నారు, ఖర్చు తక్కువ.",  # check: మనిషితో for one person
    "truck_shared_n": " మీ ఊరిలో ఇంకా {n} మందితో కలిసి పంచుకుంటున్నారు, ఖర్చు తక్కువ.",
    "truck_rebooked": "లారీ రద్దు అయ్యింది. వేరే లారీ బుక్ చేశాను, మీరు ఏమీ చేయక్కర్లేదు.",
    # ---- the slip and the payout
    "slip_weighed": "తూకం {weighed} క్వింటాళ్ళు వచ్చింది (మీరు చెప్పింది {declared}). ",
    "slip_moisture": ("తేమ {pct}% వచ్చింది; కొనేవాళ్ళకి ముందే చూపించిన పట్టీ ప్రకారం ధరలో {cut} శాతం "
                      "కోత. "),
    "slip_claim": "కొనేవాళ్ళు వాళ్ళ గేటు దగ్గర ఎక్కువ కోత అడిగారు; అది వేయలేదు, కేఫ్‌కి చెప్పాను. ",
    "slip_total": "మొత్తం అమ్మకం {gross}.",
    "slip_loan": " గోదాము అప్పు వడ్డీతో కలిపి {amount} ముందు బ్యాంకుకి కడతాం.",
    "slip_trader_part": (" {t} గారి బాకీ వడ్డీతో కలిపి {dues}. ఈ అమ్మకంలోంచి {amount} ఆయనకి ఇస్తాం; ఇంకా "
                         "{owed} బాకీ మిగులుతుంది."),
    "slip_trader_full": " {t} గారి బాకీ వడ్డీతో కలిపి {amount} ముందు పూర్తిగా తీరుస్తాం.",
    "slip_after_loan_paid": " అప్పు తర్వాత మిగిలిన {t} గారి బాకీ {amount} కూడా తీరుస్తాం.",
    "slip_after_loan_owed": " {t} గారికి ఇంకా {amount} బాకీ మిగులుతుంది.",
    "slip_disputed": " {t} గారు అడిగే ఇంకా {amount} ఇంకా తేలలేదు; అది ఇవ్వలేదు.",
    "slip_truck": " లారీ {amount}.",
    "slip_to_you": " మీ ఖాతాకి {amount}.",
    "slip_to_you_payee": " మీ ఖాతాకి {amount} ({payee} గారి పేరు మీద ఉన్న ఖాతా).",
    "slip_told": " (మీరు ఎంచుకున్నప్పుడు నేను చెప్పింది {amount}.)",
    "slip_ask": " డబ్బు పంపనా?",
    "payout_held": ("సరే, డబ్బు ఎవరికీ పంపలేదు. అది భద్రంగా ఉంది. జన్‌ఏఐ కేఫ్ సహాయకులు మీకు ఫోన్ చేస్తారు. "
                    "మీకు ఒప్పు అయినప్పుడు 'అవును' అని చెప్పండి."),
    "paid_credited": "{amount} మీ ఖాతాలో జమ అయ్యింది.",
    "paid_receipt_full": " {t} గారికి {amount} అందింది; మీ లెక్క పూర్తిగా తీరిందని ఆయన రసీదు ఇచ్చారు.",
    "paid_receipt_part": " {t} గారికి {amount} అందింది; ఇది కొంత మాత్రమే కట్టినట్టు ఆయన రసీదు ఇచ్చారు.",
    "paid_no_receipt": (" {t} గారికి {amount} పంపాను. ఆయన ఇంకా రసీదు ఇవ్వలేదు; బ్యాంకు రెఫరెన్స్ నంబర్ {utr} "
                        "మీకు రుజువు. కేఫ్ వాళ్ళు ఆయన్ని అడుగుతారు."),
    "paid_thanks": " ధన్యవాదాలు.",
    # ---- storage
    "loan_slip_receipt": "గోదాము రసీదు వచ్చింది; దాని నంబర్ SMS లో ఉంది. {loan} అప్పు మంజూరు అయ్యింది.",
    "loan_slip_trader_part": (" ముందు {t} గారికి {amount}. ఇంకా {owed} బాకీ మిగులుతుంది; పంట అమ్మినప్పుడు "
                              "బ్యాంకు తర్వాత అది తీరుస్తాం."),
    "loan_slip_trader_full": " ముందు {t} గారి బాకీ {amount} పూర్తిగా తీరుస్తాం.",
    "loan_slip_ask": " మీకు {amount}. డబ్బు పంపనా?",
    "stored_owed": ("పంట గోదాములో భద్రంగా ఉంది. వ్యాపారికి ఇంకా {owed} బాకీ ఉంది, అమ్మకంలోంచి తీరుస్తాం. ధర "
                    "పెరిగినప్పుడు నేనే చెప్తాను."),
    "stored_clear": "పంట గోదాములో భద్రంగా ఉంది. వ్యాపారి బాకీ తీరింది. ధర పెరిగినప్పుడు నేనే చెప్తాను.",
    "loan_rejected": "గోదాము అప్పు దొరకలేదు. ఇప్పుడు అమ్మే దారులు చెప్తాను.",
    # ---- stops
    "stopped": "నేను ఇక్కడ ఆపుతున్నాను. జన్‌ఏఐ కేఫ్ సహాయకులు మీకు ఫోన్ చేస్తారు.",
    "need_approval": "దీనికి మీ ఒప్పుకోలు కావాలి. 'అవును' అని చెప్పండి.",
}

LANG = Language(
    code="te", name="తెలుగు", name_en="Telugu", script="Telugu", script_range=("ఀ", "౿"),
    digits="౦౧౨౩౪౫౬౭౮౯", region="Andhra Pradesh, Telangana or Karnataka", mix="English, Kannada or Hindi",
    number_words=_number_words(), multipliers=MULTIPLIERS, digit_multipliers=DIGIT_MULTIPLIERS, debt_words=DEBT_WORDS,
    listen=LISTEN, crops=CROPS, names=NAMES, tap_words=TAP_WORDS,
    speech_locale="te-IN", voice="te-IN-MohanNeural", alt_voice="te-IN-ShrutiNeural", voice_env="AZURE_SPEECH_VOICE_TE",
    messages=MESSAGES, nfc=True,
)


# --- demand view ---
# who needs his crop this week, said once before the consent question. A count by kind; never a name, never a price
DEMAND_MESSAGES = {
    "demand_line_1": ("ఈ వారం {km} కిలోమీటర్ల లోపల {n} కొనేవాళ్ళకి {crop} కావాలి: {kinds}. ధర మాత్రం మూసిన ధరల్లోనే "
                      "వస్తుంది."),  # check: మూసిన ధర for a sealed bid
    "demand_line_n": ("ఈ వారం {km} కిలోమీటర్ల లోపల {n} మంది కొనేవాళ్ళకి {crop} కావాలి: {kinds}. ధర మాత్రం మూసిన "
                      "ధరల్లోనే వస్తుంది."),
    "demand_none": ("ఈ వారం {km} కిలోమీటర్ల లోపల ఏ కొనేవాళ్ళూ {crop} కావాలని చెప్పలేదు. అయినా దగ్గర్లో ఉన్న "
                    "కొనేవాళ్ళందరినీ అడుగుతాను."),
    "demand_trader_1": "{n} మండీ వ్యాపారి",
    "demand_trader_n": "{n} మండీ వ్యాపారులు",
    "demand_processor_1": "{n} మిల్లు",
    "demand_processor_n": "{n} మిల్లులు",
    "demand_fpo_1": "{n} రైతుల కంపెనీ",  # check: FPO said as రైతుల కంపెనీ
    "demand_fpo_n": "{n} రైతుల కంపెనీలు",
    "demand_bulk_1": "{n} పెద్ద కొనుగోలుదారు",
    "demand_bulk_n": "{n} పెద్ద కొనుగోలుదారులు",
    "demand_retailer_1": "{n} దుకాణం",
    "demand_retailer_n": "{n} దుకాణాలు",
}
MESSAGES.update(DEMAND_MESSAGES)
# the two stores added with the demand view, as they are read out
STORE_NAMES = {
    "Hasiru Mart (Davangere store)": "హసిరు మార్ట్ (దావణగెరె దుకాణం)",
    "Tunga Fresh Store (Shivamogga)": "తుంగా ఫ్రెష్ స్టోర్ (శివమొగ్గ)",
}

# --- call channel ---
# Only on a phone call (P1-B; the telephone line is simulated). Machine drafted 16 Dec 2026 in spoken farmer register,
# native check pending.
MESSAGES.update({
    "call_hello": "నమస్కారం, నేను బెలె. మీ పంట అమ్మడానికి సాయం చేస్తాను.",
    "call_pin": " మీ {n} అంకెల కాల్ పిన్ నంబర్ కీప్యాడ్ మీద నొక్కండి.",  # check: కాల్ పిన్, borrowed as is
    "call_pin_wrong": "ఆ పిన్ సరిగ్గా లేదు. మళ్ళీ నొక్కండి.",
    "call_pin_locked": ("{n} సార్లు తప్పు పిన్ వచ్చింది, అందుకే ఈ నంబర్ కాల్ పిన్ ఆపేశాను. మీ ఫోన్‌కి వచ్చే కోడ్‌తో "
                        "జన్‌ఏఐ కేఫ్‌లో కొత్త పిన్ పెట్టుకుని మళ్ళీ ఫోన్ చేయండి. నమస్కారం."),  # check: ఆపేశాను for locked
    "call_no_pin": ("ఈ నంబర్‌కి కాల్ పిన్ పెట్టలేదు, అందుకే ఫోన్‌లో మీ అమ్మకం తెరవలేను. జన్‌ఏఐ కేఫ్‌లో గానీ బెలె "
                    "యాప్‌లో గానీ పిన్ పెట్టుకుని మళ్ళీ ఫోన్ చేయండి. నమస్కారం."),
    "call_not_registered": "ఈ నంబర్ బెలెలో నమోదు కాలేదు. జన్‌ఏఐ కేఫ్‌కి రండి. నమస్కారం.",
    "call_say_lot": ("బీప్ శబ్దం తర్వాత, మీరు ఏం అమ్మాలనుకుంటున్నారో చెప్పండి: ఏ పంట, ఎంత, ఎప్పటికి సిద్ధం, ఏ "
                     "వ్యాపారికైనా బాకీ ఉంటే ఎంత, ఎంత వడ్డీ."),  # check: బీప్ శబ్దం for the tone
    "call_say_again": "మీరు చెప్పింది అంతా నాకు సరిగ్గా అర్థం కాలేదు. బీప్ తర్వాత ఇంకోసారి చెప్పండి.",
    "call_go_cafe": ("ఇప్పుడు కూడా సరిగ్గా అర్థం కాలేదు, అందుకే అమ్మకానికి ఏదీ పెట్టలేదు. జన్‌ఏఐ కేఫ్‌కి వెళ్ళండి, "
                     "వాళ్ళు సాయం చేస్తారు. నమస్కారం."),
    "call_hold": "కొంచెం ఆగండి, మీరు చెప్పింది వింటున్నాను.",
    "call_keys_yes_no": " అవును అంటే 1 నొక్కండి, వద్దు అంటే 2 నొక్కండి. నోటితో చెప్పినా సరే.",
    "call_keys_choose_1": " ఇది కావాలంటే 1 నొక్కండి. నోటితో చెప్పినా సరే.",
    "call_keys_choose_n": " మీకు కావాల్సిన దాని నంబర్ నొక్కండి, 1 నుంచి {n} వరకు. నోటితో చెప్పినా సరే.",
    "call_repeat": "క్షమించండి, నాకు అర్థం కాలేదు. ",
    "call_too_many": "నాకు అర్థం కాలేదు, అందుకే ఏమీ చేయలేదు. మళ్ళీ ఫోన్ చేయండి, లేదా జన్‌ఏఐ కేఫ్‌కి వెళ్ళండి. నమస్కారం.",
    "call_wait_bids": (" కొనేవాళ్ళ ధరలు రావడానికి కొన్ని గంటలు పడుతుంది. ఆ తర్వాత ఇదే నంబర్‌కి మళ్ళీ ఫోన్ చేయండి, "
                       "ఆగిన దగ్గర నుంచే మొదలుపెడతాను. నమస్కారం."),  # check: ఆగిన దగ్గర నుంచే for resume
    "call_wait_money": " తర్వాత ఇదే నంబర్‌కి మళ్ళీ ఫోన్ చేయండి, ఆగిన దగ్గర నుంచే మొదలుపెడతాను. నమస్కారం.",
    "call_not_on_call": "దాని కోసం బెలె యాప్ వాడండి, లేదా జన్‌ఏఐ కేఫ్‌కి వెళ్ళండి. నమస్కారం.",
    "call_store_at_cafe": (" పంటను గోదాములో పెట్టి అప్పు తీసుకునే దారి కూడా ఉంది, కానీ అది జన్‌ఏఐ కేఫ్‌లో "
                           "ఎంచుకోవాలి, ఫోన్‌లో కాదు."),
    "call_dispute_cafe": "{t} గారి లెక్కకీ మీరు చెప్పిన లెక్కకీ తేడా ఉంది. దాన్ని జన్‌ఏఐ కేఫ్‌లో తేల్చుకోండి. నమస్కారం.",
    "call_goodbye": " నమస్కారం.",
})

# --- the levels of the final spec: their sentences live in lang/more/, one file per level ---
from bele.lang import more as _more  # noqa: E402

_more.add_to(MESSAGES, "te")
