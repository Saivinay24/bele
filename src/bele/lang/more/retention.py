"""Sentences of the retention level (L5): the agenda's alerts and the crop advisor's labels.

MACHINE DRAFTED in all three farmer languages (Kannada, Telugu, Hindi), not checked by a native speaker. Every string
is listed in docs/LANG_REVIEW.md (scripts/lang_review.py) for that check. EN is the operator and jury mirror.
Figures are placeholders filled by code (levels/retention/agenda.py, advisor.py); no sentence carries a figure of its
own except the 60 km invite radius, the 80% range and the helpline hours, which are the product's fixed rules.
"""

from __future__ import annotations

EN = {
    "ret_growing": "{crop}: {days} days to harvest, on {date}. Daily price alerts start on {start}.",
    "ret_preharvest": "{crop}: {days} days to harvest, on {date}.",
    "ret_harvest_due": "{crop}: the harvest day has come. To sell, list your lot; nothing is listed without your yes.",
    "ret_price": " Price at {mandi}: Rs {price} a quintal ({src}).",
    "ret_src_illustrative": "illustrative price, not market data",
    # the seven cluster mandis, as the farmer screens write them (web/src/i18n/places.ts, placesTeHi.ts)
    "ret_mandi_davangere": "Davangere",
    "ret_mandi_harihara": "Harihara",
    "ret_mandi_honnali": "Honnali",
    "ret_mandi_shimoga": "Shimoga",
    "ret_mandi_shikaripura": "Shikaripura",
    "ret_mandi_hb_halli": "H.B. Halli",
    "ret_mandi_harappana_halli": "Harappana Halli",
    "ret_range": " Forecast for harvest week: Rs {low} to Rs {high} a quintal; 8 times in 10 the price stays inside such a range.",
    "ret_demand": " {n} buyers within 60 km need {crop} this week.",
    "ret_stored_sell": "Stored {crop}: by Bele's rule, selling now is better than waiting. To sell, ask Bele to call buyers.",
    "ret_stored_wait": "Stored {crop}: by Bele's rule, keep waiting. Even the low end of the forecast beats today's price by Rs {gain} a quintal after costs.",
    "ret_stored_noforecast": "Stored {crop}: there is no forecast today, so Bele gives no advice, only the price.",
    "ret_tells_only": " This is a message only. Bele does nothing without your yes.",
    "ret_adv_escalate": "The official guides Bele holds do not answer this clearly. Please call the Kisan Call Centre on {number}, free, 6 am to 10 pm.",
    "ret_adv_escalate_nonumber": "The official guides Bele holds do not answer this clearly. Please ask at your Krishi Vigyan Kendra or at the JanAI Cafe.",
    "ret_adv_conf_high": "These lines from official guides match your question well. This is not a diagnosis of your crop.",
    "ret_adv_conf_medium": "These lines from official guides match your question only in part. This is not a diagnosis of your crop.",
    "ret_adv_blocked": "The answer named {chem}, which is banned in India, so it was not given.",
    "ret_adv_photo_nokey": "Bele cannot read photos right now.",
}

KN = {
    "ret_growing": "{crop}: ಕೊಯ್ಲಿಗೆ ಇನ್ನೂ {days} ದಿನ, {date} ರಂದು. ಪ್ರತಿದಿನದ ಬೆಲೆ ಸೂಚನೆ {start} ರಿಂದ ಶುರು.",
    "ret_preharvest": "{crop}: ಕೊಯ್ಲಿಗೆ ಇನ್ನೂ {days} ದಿನ, {date} ರಂದು.",
    "ret_harvest_due": "{crop}: ಕೊಯ್ಲಿನ ದಿನ ಬಂದಿದೆ. ಮಾರಲು ನಿಮ್ಮ ಬೆಳೆಯನ್ನು ಮಾರಾಟಕ್ಕೆ ಇಡಿ; ನಿಮ್ಮ ಒಪ್ಪಿಗೆ ಇಲ್ಲದೆ ಏನೂ ಇಡುವುದಿಲ್ಲ.",
    "ret_price": " {mandi} ಯಲ್ಲಿ ಬೆಲೆ: ಕ್ವಿಂಟಾಲಿಗೆ {price} ರೂಪಾಯಿ ({src}).",
    "ret_src_illustrative": "ಮಾದರಿ ಬೆಲೆ, ಮಾರುಕಟ್ಟೆಯ ದಾಖಲೆ ಅಲ್ಲ",
    # the seven cluster mandis, as the farmer screens write them (web/src/i18n/places.ts, placesTeHi.ts)
    "ret_mandi_davangere": "ದಾವಣಗೆರೆ",
    "ret_mandi_harihara": "ಹರಿಹರ",
    "ret_mandi_honnali": "ಹೊನ್ನಾಳಿ",
    "ret_mandi_shimoga": "ಶಿವಮೊಗ್ಗ",
    "ret_mandi_shikaripura": "ಶಿಕಾರಿಪುರ",
    "ret_mandi_hb_halli": "ಹಗರಿಬೊಮ್ಮನಹಳ್ಳಿ",
    "ret_mandi_harappana_halli": "ಹರಪನಹಳ್ಳಿ",
    "ret_range": " ಕೊಯ್ಲಿನ ವಾರದ ಅಂದಾಜು: ಕ್ವಿಂಟಾಲಿಗೆ {low} ರಿಂದ {high} ರೂಪಾಯಿ; ಹತ್ತರಲ್ಲಿ ಎಂಟು ಸಲ ಬೆಲೆ ಇಂಥ ಅಂತರದಲ್ಲೇ ಇರುತ್ತದೆ.",
    "ret_demand": " 60 ಕಿಲೋಮೀಟರ್ ಒಳಗೆ {n} ಖರೀದಿದಾರರಿಗೆ ಈ ವಾರ {crop} ಬೇಕು.",
    "ret_stored_sell": "ಗೋದಾಮಿನಲ್ಲಿರುವ {crop}: ಬೆಲೆಯ ನಿಯಮದ ಪ್ರಕಾರ ಕಾಯುವುದಕ್ಕಿಂತ ಈಗ ಮಾರುವುದು ಒಳ್ಳೆಯದು. ಮಾರಲು, ಖರೀದಿದಾರರನ್ನು ಕರೆಯಲು ಬೆಲೆಗೆ ಹೇಳಿ.",
    "ret_stored_wait": "ಗೋದಾಮಿನಲ್ಲಿರುವ {crop}: ಬೆಲೆಯ ನಿಯಮದ ಪ್ರಕಾರ ಇನ್ನೂ ಕಾಯಿರಿ. ಖರ್ಚು ಕಳೆದ ಮೇಲೂ ಅಂದಾಜಿನ ಕಡಿಮೆ ಮಟ್ಟವೇ ಇಂದಿನ ಬೆಲೆಗಿಂತ ಕ್ವಿಂಟಾಲಿಗೆ {gain} ರೂಪಾಯಿ ಹೆಚ್ಚು.",
    "ret_stored_noforecast": "ಗೋದಾಮಿನಲ್ಲಿರುವ {crop}: ಇಂದು ಅಂದಾಜು ಇಲ್ಲ, ಹಾಗಾಗಿ ಬೆಲೆ ಸಲಹೆ ಕೊಡುವುದಿಲ್ಲ, ಬೆಲೆ ಮಾತ್ರ ಹೇಳುತ್ತದೆ.",
    "ret_tells_only": " ಇದು ಸೂಚನೆ ಮಾತ್ರ. ನಿಮ್ಮ ಒಪ್ಪಿಗೆ ಇಲ್ಲದೆ ಬೆಲೆ ಏನೂ ಮಾಡುವುದಿಲ್ಲ.",
    "ret_adv_escalate": "ಬೆಲೆಯ ಬಳಿ ಇರುವ ಅಧಿಕೃತ ಮಾರ್ಗದರ್ಶಿಗಳಲ್ಲಿ ಇದಕ್ಕೆ ಸ್ಪಷ್ಟ ಉತ್ತರ ಇಲ್ಲ. ದಯವಿಟ್ಟು ಕಿಸಾನ್ ಕಾಲ್ ಸೆಂಟರ್‌ಗೆ {number} ಗೆ ಕರೆ ಮಾಡಿ, ಉಚಿತ, ಬೆಳಿಗ್ಗೆ 6 ರಿಂದ ರಾತ್ರಿ 10 ರವರೆಗೆ.",
    "ret_adv_escalate_nonumber": "ಬೆಲೆಯ ಬಳಿ ಇರುವ ಅಧಿಕೃತ ಮಾರ್ಗದರ್ಶಿಗಳಲ್ಲಿ ಇದಕ್ಕೆ ಸ್ಪಷ್ಟ ಉತ್ತರ ಇಲ್ಲ. ದಯವಿಟ್ಟು ನಿಮ್ಮ ಕೃಷಿ ವಿಜ್ಞಾನ ಕೇಂದ್ರದಲ್ಲಿ ಅಥವಾ ಜನ್‌ಎಐ ಕೆಫೆಯಲ್ಲಿ ಕೇಳಿ.",
    "ret_adv_conf_high": "ಅಧಿಕೃತ ಮಾರ್ಗದರ್ಶಿಗಳ ಈ ಸಾಲುಗಳು ನಿಮ್ಮ ಪ್ರಶ್ನೆಗೆ ಚೆನ್ನಾಗಿ ಹೊಂದುತ್ತವೆ. ಇದು ನಿಮ್ಮ ಬೆಳೆಯ ರೋಗನಿರ್ಣಯ ಅಲ್ಲ.",
    "ret_adv_conf_medium": "ಅಧಿಕೃತ ಮಾರ್ಗದರ್ಶಿಗಳ ಈ ಸಾಲುಗಳು ನಿಮ್ಮ ಪ್ರಶ್ನೆಗೆ ಸ್ವಲ್ಪ ಮಾತ್ರ ಹೊಂದುತ್ತವೆ. ಇದು ನಿಮ್ಮ ಬೆಳೆಯ ರೋಗನಿರ್ಣಯ ಅಲ್ಲ.",
    "ret_adv_blocked": "ಉತ್ತರದಲ್ಲಿ {chem} ಹೆಸರು ಇತ್ತು, ಅದು ಭಾರತದಲ್ಲಿ ನಿಷೇಧಿತ, ಹಾಗಾಗಿ ಆ ಉತ್ತರ ಕೊಡಲಿಲ್ಲ.",
    "ret_adv_photo_nokey": "ಈಗ ಬೆಲೆಗೆ ಫೋಟೋ ಓದಲು ಆಗುವುದಿಲ್ಲ.",
}

TE = {
    "ret_growing": "{crop}: కోతకు ఇంకా {days} రోజులు, {date} న. రోజువారీ ధర సూచనలు {start} నుండి మొదలు.",
    "ret_preharvest": "{crop}: కోతకు ఇంకా {days} రోజులు, {date} న.",
    "ret_harvest_due": "{crop}: కోత రోజు వచ్చింది. అమ్మడానికి మీ పంటను అమ్మకానికి పెట్టండి; మీ అంగీకారం లేకుండా ఏదీ పెట్టము.",
    "ret_price": " {mandi} లో ధర: క్వింటాలుకు {price} రూపాయలు ({src}).",
    "ret_src_illustrative": "నమూనా ధర, మార్కెట్ లెక్క కాదు",
    # the seven cluster mandis, as the farmer screens write them (web/src/i18n/places.ts, placesTeHi.ts)
    "ret_mandi_davangere": "దావణగెరె",
    "ret_mandi_harihara": "హరిహర",
    "ret_mandi_honnali": "హొన్నాళి",
    "ret_mandi_shimoga": "శివమొగ్గ",
    "ret_mandi_shikaripura": "శికారిపుర",
    "ret_mandi_hb_halli": "హగరిబొమ్మనహళ్లి",
    "ret_mandi_harappana_halli": "హరపనహళ్లి",
    "ret_range": " కోత వారం అంచనా: క్వింటాలుకు {low} నుండి {high} రూపాయలు; పదిలో ఎనిమిది సార్లు ధర ఇలాంటి పరిధిలోనే ఉంటుంది.",
    "ret_demand": " 60 కిలోమీటర్ల లోపు {n} మంది కొనుగోలుదారులకు ఈ వారం {crop} కావాలి.",
    "ret_stored_sell": "గోదాములో ఉన్న {crop}: బెలె నియమం ప్రకారం ఆగడం కంటే ఇప్పుడు అమ్మడం మంచిది. అమ్మడానికి, కొనుగోలుదారులను పిలవమని బెలెకు చెప్పండి.",
    "ret_stored_wait": "గోదాములో ఉన్న {crop}: బెలె నియమం ప్రకారం ఇంకా ఆగండి. ఖర్చులు పోయాక కూడా అంచనాలోని తక్కువ స్థాయే నేటి ధర కంటే క్వింటాలుకు {gain} రూపాయలు ఎక్కువ.",
    "ret_stored_noforecast": "గోదాములో ఉన్న {crop}: ఈ రోజు అంచనా లేదు, కాబట్టి బెలె సలహా ఇవ్వదు, ధర మాత్రమే చెబుతుంది.",
    "ret_tells_only": " ఇది సూచన మాత్రమే. మీ అంగీకారం లేకుండా బెలె ఏమీ చేయదు.",
    "ret_adv_escalate": "బెలె దగ్గర ఉన్న అధికారిక మార్గదర్శకాలలో దీనికి స్పష్టమైన జవాబు లేదు. దయచేసి కిసాన్ కాల్ సెంటర్‌కు {number} కి కాల్ చేయండి, ఉచితం, ఉదయం 6 నుండి రాత్రి 10 వరకు.",
    "ret_adv_escalate_nonumber": "బెలె దగ్గర ఉన్న అధికారిక మార్గదర్శకాలలో దీనికి స్పష్టమైన జవాబు లేదు. దయచేసి మీ కృషి విజ్ఞాన కేంద్రంలో లేదా జన్‌ఎఐ కేఫ్‌లో అడగండి.",
    "ret_adv_conf_high": "అధికారిక మార్గదర్శకాలలోని ఈ వాక్యాలు మీ ప్రశ్నకు బాగా సరిపోతాయి. ఇది మీ పంటకు రోగనిర్ధారణ కాదు.",
    "ret_adv_conf_medium": "అధికారిక మార్గదర్శకాలలోని ఈ వాక్యాలు మీ ప్రశ్నకు కొంత మాత్రమే సరిపోతాయి. ఇది మీ పంటకు రోగనిర్ధారణ కాదు.",
    "ret_adv_blocked": "జవాబులో {chem} పేరు ఉంది, అది భారతదేశంలో నిషేధించబడింది, కాబట్టి ఆ జవాబు ఇవ్వలేదు.",
    "ret_adv_photo_nokey": "ఇప్పుడు బెలె ఫోటోలు చదవలేదు.",
}

HI = {
    "ret_growing": "{crop}: कटाई में अभी {days} दिन, {date} को. रोज़ के भाव की सूचना {start} से शुरू.",
    "ret_preharvest": "{crop}: कटाई में अभी {days} दिन, {date} को.",
    "ret_harvest_due": "{crop}: कटाई का दिन आ गया है. बेचने के लिए अपनी फ़सल बिक्री पर लगाइए; आपकी हाँ के बिना कुछ नहीं लगाया जाता.",
    "ret_price": " {mandi} में भाव: {price} रुपये प्रति क्विंटल ({src}).",
    "ret_src_illustrative": "नमूना भाव, बाज़ार का आँकड़ा नहीं",
    # the seven cluster mandis, as the farmer screens write them (web/src/i18n/places.ts, placesTeHi.ts)
    "ret_mandi_davangere": "दावणगेरे",
    "ret_mandi_harihara": "हरिहर",
    "ret_mandi_honnali": "होन्नाली",
    "ret_mandi_shimoga": "शिवमोग्गा",
    "ret_mandi_shikaripura": "शिकारीपुर",
    "ret_mandi_hb_halli": "हगरीबोम्मनहल्ली",
    "ret_mandi_harappana_halli": "हरपनहल्ली",
    "ret_range": " कटाई वाले हफ़्ते का अनुमान: {low} से {high} रुपये प्रति क्विंटल; दस में आठ बार भाव ऐसी सीमा के अंदर रहता है.",
    "ret_demand": " 60 किलोमीटर के अंदर {n} खरीदारों को इस हफ़्ते {crop} चाहिए.",
    "ret_stored_sell": "गोदाम में रखी {crop}: बेले के नियम से रुकने से अच्छा अभी बेचना है. बेचने के लिए बेले से खरीदारों को बुलाने को कहिए.",
    "ret_stored_wait": "गोदाम में रखी {crop}: बेले के नियम से अभी रुकिए. खर्च घटाने के बाद भी अनुमान का निचला स्तर आज के भाव से {gain} रुपये प्रति क्विंटल ज़्यादा है.",
    "ret_stored_noforecast": "गोदाम में रखी {crop}: आज कोई अनुमान नहीं है, इसलिए बेले कोई सलाह नहीं देता, सिर्फ़ भाव बताता है.",
    "ret_tells_only": " यह सिर्फ़ सूचना है. आपकी हाँ के बिना बेले कुछ नहीं करता.",
    "ret_adv_escalate": "बेले के पास जो सरकारी मार्गदर्शिकाएँ हैं उनमें इसका साफ़ जवाब नहीं है. कृपया किसान कॉल सेंटर को {number} पर फ़ोन कीजिए, मुफ़्त, सुबह 6 से रात 10 बजे तक.",
    "ret_adv_escalate_nonumber": "बेले के पास जो सरकारी मार्गदर्शिकाएँ हैं उनमें इसका साफ़ जवाब नहीं है. कृपया अपने कृषि विज्ञान केंद्र या जनएआई कैफ़े में पूछिए.",
    "ret_adv_conf_high": "सरकारी मार्गदर्शिकाओं की ये पंक्तियाँ आपके सवाल से अच्छी तरह मेल खाती हैं. यह आपकी फ़सल की जाँच का नतीजा नहीं है.",
    "ret_adv_conf_medium": "सरकारी मार्गदर्शिकाओं की ये पंक्तियाँ आपके सवाल से थोड़ा ही मेल खाती हैं. यह आपकी फ़सल की जाँच का नतीजा नहीं है.",
    "ret_adv_blocked": "जवाब में {chem} का नाम था, जो भारत में प्रतिबंधित है, इसलिए वह जवाब नहीं दिया गया.",
    "ret_adv_photo_nokey": "अभी बेले फ़ोटो नहीं पढ़ सकता.",
}
