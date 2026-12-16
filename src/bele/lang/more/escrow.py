"""Sentences of the held-payments level (levels/escrow): what the farmer hears when a registered truck does not come,
when a transporter cancels at the last moment, or when the buyer backs out after paying in, and the read-back a
transporter hears when he lists a vehicle by voice.

MACHINE DRAFTED on 16 Dec 2026 in Kannada, Telugu and Hindi; no native speaker has checked any of them yet. They are
listed in docs/LANG_REVIEW.md for the native reader (scripts/lang_review.py).
"""

KN = {
    "truck_escrow_no_show": ("ಬುಕ್ ಮಾಡಿದ್ದ ಲಾರಿ ಸಮಯಕ್ಕೆ ಬರಲಿಲ್ಲ. ಇನ್ನೊಂದು ಲಾರಿ ಬುಕ್ ಮಾಡಿದ್ದೇನೆ, ನೀವು ಏನೂ ಮಾಡಬೇಕಿಲ್ಲ. "
                             "ಕಾದಿದ್ದಕ್ಕೆ ಸಾಗಣೆದಾರನ ಠೇವಣಿಯಿಂದ ನಿಮಗೆ {amount} ರೂಪಾಯಿ ಸಿಗುತ್ತದೆ."),
    "truck_escrow_late_cancel": ("ಸಾಗಣೆದಾರ ಕೊನೆಯ ಗಳಿಗೆಯಲ್ಲಿ ಲಾರಿ ರದ್ದು ಮಾಡಿದರು. ಇನ್ನೊಂದು ಲಾರಿ ಬುಕ್ ಮಾಡಿದ್ದೇನೆ. "
                                 "ಅವರ ಠೇವಣಿಯಿಂದ ನಿಮಗೆ {amount} ರೂಪಾಯಿ ಸಿಗುತ್ತದೆ."),
    "truck_escrow_buyer_cancelled": ("{b} ಹಣ ಕಟ್ಟಿದ ಮೇಲೆ ಖರೀದಿ ರದ್ದು ಮಾಡಿದರು. ನಿಮ್ಮ ಬೆಳೆ ನಿಮ್ಮ ಹತ್ತಿರವೇ ಇದೆ, "
                                     "ಅವರ ಹಣ ಅವರಿಗೆ ವಾಪಸ್ ಹೋಗುತ್ತದೆ."),
    "truck_escrow_vehicle_readback": ("{kind}, {cap} ಕ್ವಿಂಟಾಲ್, {mandi} ಹತ್ತಿರ, ಕಿಲೋಮೀಟರಿಗೆ {rate} ರೂಪಾಯಿ, ಕನಿಷ್ಠ {fare} "
                                      "ರೂಪಾಯಿ, {start} ರಿಂದ {end} ರವರೆಗೆ ಖಾಲಿ. ಇದು ಸರಿಯೇ?"),
    "truck_escrow_vehicle_missing": "ಎಲ್ಲವೂ ಕೇಳಿಸಲಿಲ್ಲ. ಬಿಟ್ಟುಹೋದದ್ದನ್ನು ತುಂಬಿ, ಅಥವಾ ಇನ್ನೊಮ್ಮೆ ಹೇಳಿ.",
    "truck_escrow_vehicle_saved": "ಉಳಿಸಿದ್ದೇನೆ. ಈ ವಾಹನಕ್ಕೆ ಹೊಂದುವ ಕೆಲಸಗಳು ನಿಮಗೆ ಕಾಣುತ್ತವೆ.",
}

TE = {
    "truck_escrow_no_show": ("బుక్ చేసిన లారీ సమయానికి రాలేదు. ఇంకో లారీ బుక్ చేశాను, మీరు ఏమీ చేయనక్కర్లేదు. "
                             "ఎదురుచూసినందుకు రవాణాదారుడి డిపాజిట్ నుంచి మీకు {amount} రూపాయలు వస్తాయి."),
    "truck_escrow_late_cancel": ("రవాణాదారుడు చివరి నిమిషంలో లారీ రద్దు చేశారు. ఇంకో లారీ బుక్ చేశాను. "
                                 "వారి డిపాజిట్ నుంచి మీకు {amount} రూపాయలు వస్తాయి."),
    "truck_escrow_buyer_cancelled": ("{b} డబ్బు కట్టిన తర్వాత కొనుగోలు రద్దు చేశారు. మీ పంట మీ దగ్గరే ఉంది, "
                                     "వారి డబ్బు వారికి తిరిగి వెళ్తుంది."),
    "truck_escrow_vehicle_readback": ("{kind}, {cap} క్వింటాళ్లు, {mandi} దగ్గర, కిలోమీటరుకు {rate} రూపాయలు, కనీసం {fare} "
                                      "రూపాయలు, {start} నుంచి {end} వరకు ఖాళీ. ఇది సరైనదేనా?"),
    "truck_escrow_vehicle_missing": "అన్నీ వినిపించలేదు. మిగిలినవి నింపండి, లేదా మళ్ళీ చెప్పండి.",
    "truck_escrow_vehicle_saved": "సేవ్ చేశాను. ఈ వాహనానికి సరిపడే పనులు మీకు కనిపిస్తాయి.",
}

HI = {
    "truck_escrow_no_show": ("बुक किया गया ट्रक समय पर नहीं आया. मैंने दूसरा ट्रक बुक कर दिया है, आपको कुछ नहीं करना है. "
                             "इंतज़ार के लिए ट्रांसपोर्टर की जमा राशि से आपको {amount} रुपये मिलेंगे."),
    "truck_escrow_late_cancel": ("ट्रांसपोर्टर ने आखिरी समय पर ट्रक रद्द कर दिया. मैंने दूसरा ट्रक बुक कर दिया है. "
                                 "उनकी जमा राशि से आपको {amount} रुपये मिलेंगे."),
    "truck_escrow_buyer_cancelled": ("{b} ने पैसे जमा करने के बाद खरीद रद्द कर दी. आपकी फसल आपके पास ही है, "
                                     "उनका पैसा उन्हें वापस जाएगा."),
    "truck_escrow_vehicle_readback": ("{kind}, {cap} क्विंटल, {mandi} के पास, {rate} रुपये प्रति किलोमीटर, कम से कम {fare} "
                                      "रुपये, {start} से {end} तक खाली. क्या यह सही है?"),
    "truck_escrow_vehicle_missing": "सब कुछ सुनाई नहीं दिया. जो छूट गया है वह भर दीजिए, या फिर से बोलिए.",
    "truck_escrow_vehicle_saved": "सहेज लिया. इस गाड़ी के लायक काम आपको दिखेंगे.",
}

EN = {
    "truck_escrow_no_show": ("The booked truck did not come on time. I booked another truck; nothing for you to do. "
                             "For the wait, the transporter's deposit pays you {amount} rupees."),
    "truck_escrow_late_cancel": ("The transporter cancelled at the last moment. I booked another truck. "
                                 "His deposit pays you {amount} rupees."),
    "truck_escrow_buyer_cancelled": ("{b} cancelled after paying in. Your crop stays with you, and his money goes "
                                     "back to him."),
    "truck_escrow_vehicle_readback": ("{kind}, {cap} quintal, near {mandi}, {rate} rupees a km, minimum {fare} rupees, "
                                      "free from {start} to {end}. Is this right?"),
    "truck_escrow_vehicle_missing": "I did not catch everything. Fill in what is missing, or say it again.",
    "truck_escrow_vehicle_saved": "Saved. You will see the jobs that fit this vehicle.",
}
