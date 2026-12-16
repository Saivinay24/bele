"""Sentences of the buyer level (L4): what a buyer or transporter is told on his own screen, in his language.

MACHINE DRAFTED, NATIVE CHECK PENDING (16 Dec 2026), Kannada included. These are said to buyers and transporters,
never to a farmer. The three `buyers_word_*` entries are not said to anyone: they are the words the typed fallback
looks for when no AI key is set (a stem for quintal, and this week / next week), listed here so a native reader can
correct them too.
"""

EN = {
    "buyers_kyc_note": "No KYC provider is connected: only the format of your numbers was checked.",
    "buyers_pending": ("Your account is waiting for the JanAI Cafe to approve it. Until then you cannot bid or post a "
                       "need."),
    "buyers_active": "Your account is active.",
    "buyers_need_readback": "{crop}, {qty} quintal, in the week of {week}. Shall I post this need? Say yes or no.",
    "buyers_need_missing": ("I did not catch the crop, the quantity or the week. Please say it again, for example: "
                            "50 quintal maize next week."),
    "buyers_need_posted": ("Posted. Farmers near you hear only that a buyer needs this crop; they never hear your "
                           "name."),
    "buyers_no_price": "A need carries no price. Your price goes only in a sealed bid.",
    "buyers_proposal": ("Lot {lot}: bid ₹{price} a quintal with your own vehicle. With the truck to your mandi "
                        "(₹{freight} a quintal) it lands at ₹{landed}, within your limit. Tap to place it; Bele does "
                        "not bid by itself."),
    "buyers_word_quintal": "quintal",
    "buyers_word_this_week": "this week",
    "buyers_word_next_week": "next week",
}

KN = {
    "buyers_kyc_note": "ಯಾವುದೇ KYC ಸೇವೆ ಜೋಡಿಸಿಲ್ಲ: ನಿಮ್ಮ ಸಂಖ್ಯೆಗಳ ರೂಪವನ್ನು ಮಾತ್ರ ಪರಿಶೀಲಿಸಲಾಗಿದೆ.",
    "buyers_pending": ("ನಿಮ್ಮ ಖಾತೆ ಜನ್‌ಎಐ ಕೆಫೆಯ ಒಪ್ಪಿಗೆಗೆ ಕಾಯುತ್ತಿದೆ. ಅಲ್ಲಿಯವರೆಗೆ ನೀವು ಬಿಡ್ ಮಾಡಲು ಅಥವಾ ಬೇಡಿಕೆ "
                       "ಹಾಕಲು ಆಗುವುದಿಲ್ಲ."),
    "buyers_active": "ನಿಮ್ಮ ಖಾತೆ ಸಕ್ರಿಯವಾಗಿದೆ.",
    "buyers_need_readback": "{crop}, {qty} ಕ್ವಿಂಟಾಲ್, {week} ವಾರದಲ್ಲಿ. ಈ ಬೇಡಿಕೆಯನ್ನು ಹಾಕಲೇ? ಹೌದು ಅಥವಾ ಇಲ್ಲ ಎಂದು ಹೇಳಿ.",
    "buyers_need_missing": ("ಬೆಳೆ, ಪ್ರಮಾಣ ಅಥವಾ ವಾರ ಸರಿಯಾಗಿ ಕೇಳಿಸಲಿಲ್ಲ. ದಯವಿಟ್ಟು ಮತ್ತೆ ಹೇಳಿ, ಉದಾಹರಣೆಗೆ: ಮುಂದಿನ ವಾರ 50 "
                            "ಕ್ವಿಂಟಾಲ್ ಮೆಕ್ಕೆಜೋಳ."),
    "buyers_need_posted": ("ಬೇಡಿಕೆ ಹಾಕಲಾಗಿದೆ. ಹತ್ತಿರದ ರೈತರಿಗೆ ಒಬ್ಬ ಖರೀದಿದಾರರಿಗೆ ಈ ಬೆಳೆ ಬೇಕು ಎಂದು ಮಾತ್ರ ತಿಳಿಯುತ್ತದೆ; "
                           "ನಿಮ್ಮ ಹೆಸರು ಎಂದಿಗೂ ತಿಳಿಯುವುದಿಲ್ಲ."),
    "buyers_no_price": "ಬೇಡಿಕೆಯಲ್ಲಿ ಬೆಲೆ ಇರುವುದಿಲ್ಲ. ನಿಮ್ಮ ಬೆಲೆ ಮುಚ್ಚಿದ ಬಿಡ್‌ನಲ್ಲಿ ಮಾತ್ರ ಹೋಗುತ್ತದೆ.",
    "buyers_proposal": ("ಲಾಟ್ {lot}: ನಿಮ್ಮ ಸ್ವಂತ ವಾಹನದೊಂದಿಗೆ ಕ್ವಿಂಟಾಲಿಗೆ ₹{price} ಬಿಡ್. ನಿಮ್ಮ ಮಂಡಿಗೆ ಲಾರಿ ವೆಚ್ಚ "
                        "(ಕ್ವಿಂಟಾಲಿಗೆ ₹{freight}) ಸೇರಿ ₹{landed} ಆಗುತ್ತದೆ, ನಿಮ್ಮ ಮಿತಿಯೊಳಗೆ. ಹಾಕಲು ಒತ್ತಿ; ಬೆಲೆ ಆ್ಯಪ್ "
                        "ತಾನಾಗಿ ಬಿಡ್ ಮಾಡುವುದಿಲ್ಲ."),
    "buyers_word_quintal": "ಕ್ವಿಂಟಾ",
    "buyers_word_this_week": "ಈ ವಾರ",
    "buyers_word_next_week": "ಮುಂದಿನ ವಾರ",
}

TE = {
    "buyers_kyc_note": "ఏ KYC సేవ కూడా అనుసంధానం కాలేదు: మీ నంబర్ల రూపం మాత్రమే తనిఖీ చేశాం.",
    "buyers_pending": ("మీ ఖాతా జన్‌ఏఐ కేఫే ఆమోదం కోసం ఎదురుచూస్తోంది. అప్పటివరకు మీరు బిడ్ వేయలేరు, అవసరం కూడా "
                       "పెట్టలేరు."),
    "buyers_active": "మీ ఖాతా సక్రియంగా ఉంది.",
    "buyers_need_readback": ("{crop}, {qty} క్వింటాళ్లు, {week} వారంలో. ఈ అవసరాన్ని పెట్టమంటారా? అవును లేదా కాదు అని "
                             "చెప్పండి."),
    "buyers_need_missing": ("పంట, పరిమాణం లేదా వారం సరిగ్గా వినబడలేదు. దయచేసి మళ్ళీ చెప్పండి, ఉదాహరణకు: వచ్చే వారం 50 "
                            "క్వింటాళ్ల మొక్కజొన్న."),
    "buyers_need_posted": ("అవసరం పెట్టాం. దగ్గరి రైతులకు ఒక కొనుగోలుదారుకు ఈ పంట కావాలని మాత్రమే తెలుస్తుంది; మీ పేరు "
                           "ఎప్పుడూ తెలియదు."),
    "buyers_no_price": "అవసరంలో ధర ఉండదు. మీ ధర సీల్ చేసిన బిడ్‌లో మాత్రమే వెళ్తుంది.",
    "buyers_proposal": ("లాట్ {lot}: మీ సొంత వాహనంతో క్వింటాలుకు ₹{price} బిడ్. మీ మండీకి లారీ ఖర్చు (క్వింటాలుకు "
                        "₹{freight}) కలిపి ₹{landed} అవుతుంది, మీ పరిమితిలోపే. వేయడానికి నొక్కండి; బెలె తనంతట తానుగా "
                        "బిడ్ వేయదు."),
    "buyers_word_quintal": "క్వింటా",
    "buyers_word_this_week": "ఈ వారం",
    "buyers_word_next_week": "వచ్చే వారం",
}

HI = {
    "buyers_kyc_note": "कोई KYC सेवा जुड़ी नहीं है: आपके नंबरों का केवल रूप जाँचा गया है।",
    "buyers_pending": ("आपका खाता जनएआई कैफ़े की मंज़ूरी का इंतज़ार कर रहा है। तब तक आप बोली नहीं लगा सकते और ज़रूरत "
                       "भी नहीं डाल सकते।"),
    "buyers_active": "आपका खाता चालू है।",
    "buyers_need_readback": "{crop}, {qty} क्विंटल, {week} वाले हफ्ते में। क्या यह ज़रूरत डाल दूँ? हाँ या नहीं कहिए।",
    "buyers_need_missing": ("फ़सल, मात्रा या हफ्ता ठीक से सुनाई नहीं दिया। कृपया फिर से कहिए, जैसे: अगले हफ्ते 50 "
                            "क्विंटल मक्का।"),
    "buyers_need_posted": ("ज़रूरत डाल दी गई। पास के किसानों को बस इतना पता चलेगा कि एक खरीदार को यह फ़सल चाहिए; आपका "
                           "नाम कभी नहीं।"),
    "buyers_no_price": "ज़रूरत में कोई दाम नहीं होता। आपका दाम केवल सीलबंद बोली में जाता है।",
    "buyers_proposal": ("लॉट {lot}: अपनी गाड़ी से ₹{price} प्रति क्विंटल की बोली। आपकी मंडी तक ट्रक का खर्च (₹{freight} "
                        "प्रति क्विंटल) जोड़कर ₹{landed} पड़ता है, आपकी सीमा के अंदर। लगाने के लिए दबाइए; बेले अपने आप "
                        "बोली नहीं लगाता।"),
    "buyers_word_quintal": "क्विंटल",
    "buyers_word_this_week": "इस हफ्ते",
    "buyers_word_next_week": "अगले हफ्ते",
}
