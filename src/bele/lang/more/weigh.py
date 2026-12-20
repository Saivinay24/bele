"""Sentences of weigh first (BELE_WEIGH_FIRST=1): harvest day, both people at the field, the weighbridge, the net weight
both type from the slip, and the lorry that leaves only after the money is in. Keys start with "weigh_" so the review
sheet files them under harvest day (scripts/lang_review.py).

MACHINE DRAFTED on 20 Dec 2026 in Kannada, Telugu and Hindi; no native speaker has checked any of them yet. They are
listed in docs/LANG_REVIEW.md for the native reader (scripts/lang_review.py).
"""

KN = {
    "call_weigh_app": " ಹೊಲದಲ್ಲಿ 'ನಾನು ಇಲ್ಲಿದ್ದೇನೆ' ಒತ್ತುವುದು ಮತ್ತು ಚೀಟಿಯ ತೂಕ ಟೈಪ್ ಮಾಡುವುದು ಬೆಲೆ ಆ್ಯಪ್‌ನಲ್ಲಿ ಅಥವಾ ಜನ್‌ಎಐ ಕೆಫೆಯಲ್ಲಿ. ನಮಸ್ಕಾರ.",
    "weigh_tap_here": "ನಾನು ಇಲ್ಲಿದ್ದೇನೆ",  # the button, and the words logged when he taps it
    "weigh_tap_weight": "ತೂಕ ಕಳಿಸಿ",
    "weigh_scheduled": ("{buyer} ಜೊತೆ ಕ್ವಿಂಟಾಲ್‌ಗೆ {rate}ಗೆ ಮಾರಾಟ ಒಪ್ಪಿಗೆಯಾಗಿದೆ. ಈಗಲೇ ಕಟಾವು ಮಾಡಬೇಡಿ. {buyer} ಅಥವಾ ಅವರ "
                        "ಕಡೆಯವರು {when} ನಿಮ್ಮ ಹೊಲಕ್ಕೆ ಬರಬೇಕು. ಅವರು ಬಂದಾಗ ಇಬ್ಬರೂ 'ನಾನು ಇಲ್ಲಿದ್ದೇನೆ' ಒತ್ತಿ, ನಂತರ ಕಟಾವು ಮಾಡಿ, ಲೋಡ್ "
                        "ಮಾಡಿ, ಒಟ್ಟಿಗೆ ವೇಬ್ರಿಡ್ಜ್‌ಗೆ ಹೋಗಿ. ಹಣ ವೇಬ್ರಿಡ್ಜ್ ತೂಕದ ಮೇಲೆ ನಿಗದಿಯಾಗುತ್ತದೆ: ನಿಮ್ಮ ಅಂದಾಜು ಸರಿ ಇದ್ದರೆ ಸುಮಾರು "
                        "{about}."),
    "weigh_when_h": "{n} ಗಂಟೆಗಳ ಒಳಗೆ",
    "weigh_when_m": "{n} ನಿಮಿಷಗಳ ಒಳಗೆ",
    "weigh_buyer_here": "{buyer} ನಿಮ್ಮ ಹೊಲಕ್ಕೆ ಬಂದಿದ್ದಾರೆ. ನೀವೂ 'ನಾನು ಇಲ್ಲಿದ್ದೇನೆ' ಒತ್ತಿದ ಮೇಲೆ ಕಟಾವು ಮಾಡಿ ಲೋಡ್ ಮಾಡಬಹುದು.",
    "weigh_no_show": ("{buyer} ಕಟಾವಿಗೆ ಬರಲಿಲ್ಲ. ನಿಮ್ಮ ಬೆಳೆ ಇನ್ನೂ ಹೊಲದಲ್ಲೇ ಇದೆ, ಏನೂ ನಷ್ಟವಾಗಿಲ್ಲ. ಉಳಿದ ಆಯ್ಕೆಗಳನ್ನು ಮತ್ತೆ "
                      "ಹೇಳುತ್ತೇನೆ, ನೀವೇ ಆರಿಸಿ."),
    "weigh_slip_ready": ("ಲಾರಿಯ ತೂಕ ಆಯಿತು. ವೇಬ್ರಿಡ್ಜ್ ಚೀಟಿಯಲ್ಲಿರುವ ನಿವ್ವಳ ತೂಕವನ್ನು ಟೈಪ್ ಮಾಡಿ; ಖರೀದಿದಾರರೂ ಅವರ ಫೋನಿನಲ್ಲಿ "
                         "ಟೈಪ್ ಮಾಡುತ್ತಾರೆ."),
    "weigh_mismatch": ("ಎರಡು ತೂಕಗಳು ಹೊಂದುತ್ತಿಲ್ಲ: ನೀವು {a} ಕ್ವಿಂಟಾಲ್, ಖರೀದಿದಾರರು {b} ಕ್ವಿಂಟಾಲ್ ಎಂದು ಟೈಪ್ ಮಾಡಿದ್ದೀರಿ. ಚೀಟಿಯನ್ನು "
                       "ಒಟ್ಟಿಗೆ ನೋಡಿ ಇಬ್ಬರೂ ಮತ್ತೆ ಟೈಪ್ ಮಾಡಿ."),
    "weigh_agreed": ("ಇಬ್ಬರೂ {q} ಕ್ವಿಂಟಾಲ್ ಎಂದು ಟೈಪ್ ಮಾಡಿದ್ದೀರಿ. ಮಾರಾಟದ ಒಟ್ಟು ಮೊತ್ತ {amount}. {buyer} ಈಗ ಅದನ್ನು "
                     "ಮಾರಾಟದ ಖಾತೆಗೆ ಕಟ್ಟುತ್ತಾರೆ; ಅದರ ನಂತರವೇ ಲಾರಿ ಹೊರಡುತ್ತದೆ."),
    "weigh_truck_leaves": "ಹಣ ಮಾರಾಟದ ಖಾತೆಗೆ ಬಂದಿದೆ. ಈಗ ಲಾರಿ ಹೊರಡಬಹುದು.",
}

TE = {
    "call_weigh_app": " పొలంలో 'నేను ఇక్కడ ఉన్నాను' నొక్కడం, చీటీ బరువు టైప్ చేయడం బెలె యాప్‌లో లేదా జన్‌ఏఐ కెఫేలో. నమస్కారం.",
    "weigh_tap_here": "నేను ఇక్కడ ఉన్నాను",  # the button, and the words logged when he taps it
    "weigh_tap_weight": "బరువు పంపండి",
    "weigh_scheduled": ("{buyer} వాళ్ళతో క్వింటాల్‌కు {rate}కు అమ్మకం కుదిరింది. ఇప్పుడే కోయకండి. {buyer} గారు లేదా "
                        "వారి మనిషి {when} మీ పొలానికి రావాలి. వారు వచ్చాక ఇద్దరూ 'నేను ఇక్కడ ఉన్నాను' నొక్కండి, తర్వాత కోసి, "
                        "లోడ్ చేసి, కలిసి వేబ్రిడ్జికి వెళ్ళండి. డబ్బు వేబ్రిడ్జి తూకం మీదే నిర్ణయం అవుతుంది: మీ అంచనా సరైతే "
                        "సుమారు {about}."),
    "weigh_when_h": "{n} గంటల లోపు",
    "weigh_when_m": "{n} నిమిషాల లోపు",
    "weigh_buyer_here": "{buyer} గారు మీ పొలానికి వచ్చారు. మీరు కూడా 'నేను ఇక్కడ ఉన్నాను' నొక్కాక కోసి లోడ్ చేయవచ్చు.",
    "weigh_no_show": ("{buyer} గారు కోతకు రాలేదు. మీ పంట ఇంకా పొలంలోనే ఉంది, ఏమీ నష్టం లేదు. మిగిలిన దారులు మళ్ళీ "
                      "చెప్తాను, మీరే ఎంచుకోండి."),
    "weigh_slip_ready": ("లారీ తూకం అయ్యింది. వేబ్రిడ్జి చీటీ మీద ఉన్న నికర బరువు టైప్ చేయండి; కొనేవారు కూడా తమ ఫోన్‌లో "
                         "టైప్ చేస్తారు."),
    "weigh_mismatch": ("రెండు బరువులు కలవలేదు: మీరు {a} క్వింటాల్, కొనేవారు {b} క్వింటాల్ అని టైప్ చేశారు. చీటీని కలిసి "
                       "చూసి ఇద్దరూ మళ్ళీ టైప్ చేయండి."),
    "weigh_agreed": ("ఇద్దరూ {q} క్వింటాల్ అని టైప్ చేశారు. అమ్మకం మొత్తం {amount}. {buyer} గారు ఇప్పుడు దాన్ని "
                     "అమ్మకపు ఖాతాలో కడతారు; ఆ తర్వాతే లారీ బయలుదేరుతుంది."),
    "weigh_truck_leaves": "డబ్బు అమ్మకపు ఖాతాలో పడింది. ఇప్పుడు లారీ బయలుదేరవచ్చు.",
}

HI = {
    "call_weigh_app": " खेत पर 'मैं यहाँ हूँ' दबाना और पर्ची का वज़न टाइप करना बेले ऐप में या जनएआई कैफ़े पर होगा। नमस्ते।",
    "weigh_tap_here": "मैं यहाँ हूँ",  # the button, and the words logged when he taps it
    "weigh_tap_weight": "वज़न भेजें",
    "weigh_scheduled": ("{buyer} के साथ {rate} प्रति क्विंटल पर बिक्री तय हो गई है। अभी कटाई मत कीजिए। {buyer} या उनका "
                        "आदमी {when} आपके खेत पर आना चाहिए। उनके आने पर दोनों 'मैं यहाँ हूँ' दबाइए, फिर कटाई करके लोड कीजिए "
                        "और साथ में धर्मकांटे पर जाइए। पैसा धर्मकांटे के वज़न पर तय होगा: आपका अंदाज़ा सही हो तो लगभग "
                        "{about}।"),
    "weigh_when_h": "{n} घंटे के अंदर",
    "weigh_when_m": "{n} मिनट के अंदर",
    "weigh_buyer_here": "{buyer} आपके खेत पर आ गए हैं। आप भी 'मैं यहाँ हूँ' दबाएँ, फिर कटाई और लोडिंग कर सकते हैं।",
    "weigh_no_show": ("{buyer} कटाई पर नहीं आए। आपकी फसल अभी खेत में ही खड़ी है, कुछ नुकसान नहीं हुआ। बाकी भाव फिर से "
                      "बताता हूँ, आप ही चुनिए।"),
    "weigh_slip_ready": "लॉरी का वज़न हो गया। धर्मकांटे की पर्ची पर छपा शुद्ध वज़न टाइप कीजिए; खरीदार भी अपने फ़ोन पर टाइप करेंगे।",
    "weigh_mismatch": ("दोनों वज़न मेल नहीं खाते: आपने {a} क्विंटल, खरीदार ने {b} क्विंटल टाइप किया। पर्ची साथ में देखकर "
                       "दोनों फिर से टाइप कीजिए।"),
    "weigh_agreed": ("दोनों ने {q} क्विंटल टाइप किया। बिक्री की कुल रकम {amount} है। {buyer} अभी यह बिक्री खाते में "
                     "जमा करेंगे; उसके बाद ही लॉरी निकलेगी।"),
    "weigh_truck_leaves": "पैसा बिक्री खाते में आ गया है। अब लॉरी निकल सकती है।",
}

EN = {
    "call_weigh_app": " At the field, tapping I am here and typing the slip weight happen in the Bele app or at the JanAI Cafe. Goodbye.",
    "weigh_tap_here": "I am here",  # the button, and the words logged when he taps it
    "weigh_tap_weight": "Send the weight",
    "weigh_scheduled": ("Sale agreed with {buyer} at {rate} a quintal. Do not cut yet. {buyer} or his man has to "
                        "come to your field {when}. When he is there, both of you tap I am here, then cut, load and go "
                        "to the weighbridge together. The money is fixed on the weighbridge weight: about {about} if your estimate is right."),
    "weigh_when_h": "within {n} hours",
    "weigh_when_m": "within {n} minutes",
    "weigh_buyer_here": "{buyer} is at your field. Once you tap I am here too, you can cut and load.",
    "weigh_no_show": ("{buyer} did not come for the harvest. Your crop is still standing and nothing is lost. Here are "
                      "the other offers again; you choose."),
    "weigh_slip_ready": ("The lorry is weighed. Type the net weight printed on the weighbridge slip; the buyer types it "
                         "on his phone too."),
    "weigh_mismatch": ("The two weights do not match: you typed {a} quintal, the buyer typed {b}. Look at the slip "
                       "together and both type it again."),
    "weigh_agreed": ("Both of you typed {q} quintal. The sale total is {amount}. {buyer} pays it into the sale "
                     "account now; the lorry leaves only after that."),
    "weigh_truck_leaves": "The money is in the sale account. The lorry can leave now.",
}
