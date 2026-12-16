"""Sentences of L3, the AI quality inspection (bele/levels/quality). MACHINE DRAFTED in Kannada, Telugu and Hindi on
16 Dec 2026; no native reader has checked them yet (docs/LANG_REVIEW.md lists them for review). EN is the operator
and jury mirror. Same keys and same placeholders in all four.

{bags} the bag numbers the server picked, {grade} the Range by the e-NAM table (for example Range-2), {moisture} a
moisture percentage, {sample} the sample number on the seal.
"""

KN = {
    "quality_bags_picked": ("ಬೆಳೆ ಯಾದೃಚ್ಛಿಕವಾಗಿ ಈ ಚೀಲಗಳನ್ನು ಆರಿಸಿದೆ: {bags}. ಪ್ರತಿ ಚೀಲದ ಕಾಳಿನ ಫೋಟೋ ತೆಗೆಯಿರಿ, ನಂತರ ತೇವಾಂಶ "
                            "ಮೀಟರ್‌ನ ಫೋಟೋ, ನಂತರ ಸೀಲ್ ಮಾಡಿದ ಮಾದರಿ ಚೀಲದ ಫೋಟೋ."),
    "quality_grade_suggested": ("ಕೃತಕ ಬುದ್ಧಿಮತ್ತೆಯ ಸಲಹೆ, ಇನ್ನೂ ಪರಿಶೀಲಿಸಿಲ್ಲ: ಸರ್ಕಾರದ ಮೆಕ್ಕೆಜೋಳ ಪಟ್ಟಿಯ ಪ್ರಕಾರ {grade}, "
                                "ತೇವಾಂಶ {moisture}%. ಇದರಿಂದ ನಿಮ್ಮ ಬೆಲೆ ಬದಲಾಗುವುದಿಲ್ಲ."),
    "quality_no_grade": "ತೇವಾಂಶ {moisture}% ಎಂದು ದಾಖಲಾಗಿದೆ. ಈ ಬಾರಿ ದರ್ಜೆಯ ಸಲಹೆ ಇಲ್ಲ. ನಿಮ್ಮ ಬೆಲೆ ಬದಲಾಗುವುದಿಲ್ಲ.",
    "quality_review_opened": ("ಫೋಟೋದಿಂದ ಓದಿದ ಅಂಕೆ ಮತ್ತು ನೀವು ಬರೆದ ಅಂಕೆ ಒಂದು ಅಂಶಕ್ಕಿಂತ ಹೆಚ್ಚು ಬೇರೆ ಇದೆ. ಮಾದರಿ ಸೀಲ್ "
                              "ಮಾಡುವ ಮೊದಲು ಜನ್‌ಎಐ ಕೆಫೆಯ ಒಬ್ಬರು ನೋಡುತ್ತಾರೆ."),
    "quality_sealed": "ಮಾದರಿ ಸೀಲ್ ಆಗಿದೆ. ಮಾದರಿ ಸಂಖ್ಯೆ {sample}. ಲಾರಿ ಬಂದಾಗ ಇದನ್ನು ಸ್ಕ್ಯಾನ್ ಮಾಡುತ್ತಾರೆ.",
    "quality_rescan_match": "ಲಾರಿ ತುಂಬುವಾಗ ಓದಿದ ತೇವಾಂಶ ಸೀಲ್ ಮಾಡಿದ ಮಾದರಿಗೆ ಸರಿಯಾಗಿ ಹೊಂದುತ್ತದೆ.",
    "quality_rescan_within_band": "ಲಾರಿ ತುಂಬುವಾಗ ಓದಿದ ತೇವಾಂಶ ಒಪ್ಪಿದ ಮಿತಿಯೊಳಗೆ ಇದೆ. ಸೀಲ್ ಮಾಡಿದ ಅಂಕೆಯೇ ಉಳಿಯುತ್ತದೆ.",
    "quality_rescan_dispute": ("ಲಾರಿ ತುಂಬುವಾಗ ಓದಿದ ತೇವಾಂಶ ಮಿತಿಗಿಂತ ಹೆಚ್ಚು ಬೇರೆ ಇದೆ. ಸೀಲ್ ಮಾಡಿದ ಮಾದರಿ ಜನ್‌ಎಐ ಕೆಫೆಯ "
                               "ಮೂಲಕ ಮಾರುಕಟ್ಟೆಯ ಪ್ರಯೋಗಾಲಯಕ್ಕೆ ಹೋಗುತ್ತದೆ. ನಿಮ್ಮ ಚೀಟಿ ಹೊಲದ ಬಳಿಯ ಅಂಕೆಯಂತೆಯೇ ಪಾವತಿಸುತ್ತದೆ."),
    "quality_rescan_human_review": "ಈ ವಿಷಯವನ್ನು ಜನ್‌ಎಐ ಕೆಫೆಯ ಒಬ್ಬರು ನೋಡುತ್ತಾರೆ.",
}

TE = {
    "quality_bags_picked": ("బెలె యాదృచ్ఛికంగా ఈ బస్తాలను ఎంచుకుంది: {bags}. ప్రతి బస్తా గింజల ఫోటో తీయండి, తర్వాత తేమ "
                            "మీటర్ ఫోటో, తర్వాత సీలు చేసిన నమూనా సంచి ఫోటో."),
    "quality_grade_suggested": ("కృత్రిమ మేధ సూచన, ఇంకా ధృవీకరించలేదు: ప్రభుత్వ మొక్కజొన్న పట్టిక ప్రకారం {grade}, "
                                "తేమ {moisture}%. దీని వల్ల మీ ధర మారదు."),
    "quality_no_grade": "తేమ {moisture}% అని నమోదైంది. ఈసారి గ్రేడ్ సూచన లేదు. మీ ధర మారదు.",
    "quality_review_opened": ("ఫోటో నుండి చదివిన అంకె, మీరు రాసిన అంకె ఒక పాయింట్ కంటే ఎక్కువ తేడాగా ఉన్నాయి. నమూనా "
                              "సీలు చేసే ముందు జన్‌ఏఐ కేఫ్ లో ఒకరు చూస్తారు."),
    "quality_sealed": "నమూనా సీలు అయింది. నమూనా సంఖ్య {sample}. లారీ వచ్చినప్పుడు దీన్ని స్కాన్ చేస్తారు.",
    "quality_rescan_match": "లారీ ఎక్కించేటప్పుడు చదివిన తేమ సీలు చేసిన నమూనాతో సరిపోయింది.",
    "quality_rescan_within_band": "లారీ ఎక్కించేటప్పుడు చదివిన తేమ ఒప్పుకున్న పరిమితిలో ఉంది. సీలు చేసిన అంకెయే నిలుస్తుంది.",
    "quality_rescan_dispute": ("లారీ ఎక్కించేటప్పుడు చదివిన తేమ పరిమితి కంటే ఎక్కువ తేడాగా ఉంది. సీలు చేసిన నమూనా జన్‌ఏఐ "
                               "కేఫ్ ద్వారా మార్కెట్ ప్రయోగశాలకు వెళ్తుంది. మీ చీటీ పొలం దగ్గరి అంకె ప్రకారమే చెల్లిస్తుంది."),
    "quality_rescan_human_review": "ఈ విషయాన్ని జన్‌ఏఐ కేఫ్ లో ఒకరు చూస్తారు.",
}

HI = {
    "quality_bags_picked": ("बेले ने बिना क्रम के ये बोरियाँ चुनी हैं: {bags}. हर बोरी के दानों की फ़ोटो लीजिए, फिर नमी मीटर "
                            "की फ़ोटो, फिर सील किए गए नमूने की थैली की फ़ोटो."),
    "quality_grade_suggested": ("एआई का सुझाव, अभी जाँचा नहीं गया: सरकारी मक्का तालिका के अनुसार {grade}, नमी {moisture}%. "
                                "इससे आपका भाव नहीं बदलता."),
    "quality_no_grade": "नमी {moisture}% दर्ज हुई. इस बार ग्रेड का सुझाव नहीं है. आपका भाव नहीं बदलता.",
    "quality_review_opened": ("फ़ोटो से पढ़ा अंक और आपका लिखा अंक एक अंक से ज़्यादा अलग हैं. नमूना सील करने से पहले जनएआई "
                              "कैफ़े का एक व्यक्ति देखेगा."),
    "quality_sealed": "नमूना सील हो गया. नमूना संख्या {sample}. ट्रक आने पर इसे स्कैन किया जाएगा.",
    "quality_rescan_match": "ट्रक में लादते समय पढ़ी गई नमी सील किए गए नमूने से मेल खाती है.",
    "quality_rescan_within_band": "ट्रक में लादते समय पढ़ी गई नमी तय सीमा के अंदर है. सील किया गया अंक ही मान्य है.",
    "quality_rescan_dispute": ("ट्रक में लादते समय पढ़ी गई नमी सीमा से ज़्यादा अलग है. सील किया गया नमूना जनएआई कैफ़े के "
                               "ज़रिए मंडी की प्रयोगशाला में जाएगा. आपकी पर्ची खेत पर पढ़े गए अंक से ही भुगतान करेगी."),
    "quality_rescan_human_review": "इस मामले को जनएआई कैफ़े का एक व्यक्ति देखेगा.",
}

EN = {
    "quality_bags_picked": ("Bele picked these bags at random: {bags}. Photograph the grain of each one, then the "
                            "moisture meter, then the sealed sample bag."),
    "quality_grade_suggested": ("AI suggested, not yet validated: {grade} by the government's maize table, moisture "
                                "{moisture}%. Your price does not change because of this."),
    "quality_no_grade": "Moisture {moisture}% is recorded. No grade is suggested this time. Your price does not change.",
    "quality_review_opened": ("The reading from the photo and the reading you typed differ by more than one point. A "
                              "person at the JanAI Cafe will look before the sample is sealed."),
    "quality_sealed": "The sample is sealed. Sample number {sample}. It is scanned when the truck comes.",
    "quality_rescan_match": "The moisture read at loading matches the sealed sample.",
    "quality_rescan_within_band": "The moisture read at loading is inside the published tolerance. The sealed reading stands.",
    "quality_rescan_dispute": ("The moisture read at loading differs beyond the tolerance. The sealed sample goes to the "
                               "yard laboratory through the JanAI Cafe. Your slip still pays on the farm-gate reading."),
    "quality_rescan_human_review": "A person at the JanAI Cafe looks at this.",
}
