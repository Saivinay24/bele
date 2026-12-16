"""Kannada: the language Bele first shipped in. Every string here reproduces, byte for byte, what Bele said before
the language layer (tests/golden/messages_kn.json). Not yet checked by a native reader as a whole table."""

from __future__ import annotations

from bele.lang import Language


def _number_words() -> dict[str, float]:
    """Kannada number words for grounding checks: every number from 1 to 99, the hundreds, the multipliers, and
    the halves and quarters farmers use for interest and bags ("ಎರಡೂವರೆ" = two and a half).

    11 to 99 are built from the tens stem plus the unit ending, with the common spoken contraction for 3 and 4
    (ಇಪ್ಪತ್ತಮೂರು / ಇಪ್ಪತ್ಮೂರು). Before the review of 9 Dec 2026 the table had only 25 hand-picked words, so
    "eighteen bags" said in words could never be grounded. A native reader should still check the list once."""
    units = {"ಒಂದು": 1, "ಎರಡು": 2, "ಮೂರು": 3, "ನಾಲ್ಕು": 4, "ಐದು": 5, "ಆರು": 6, "ಏಳು": 7, "ಎಂಟು": 8, "ಒಂಬತ್ತು": 9}
    w: dict[str, float] = dict(units)
    w.update({"ಹತ್ತು": 10, "ಹನ್ನೊಂದು": 11, "ಹನ್ನೆರಡು": 12, "ಹದಿಮೂರು": 13, "ಹದಿನಾಲ್ಕು": 14, "ಹದಿನೈದು": 15,
              "ಹದಿನಾರು": 16, "ಹದಿನೇಳು": 17, "ಹದಿನೆಂಟು": 18, "ಹತ್ತೊಂಬತ್ತು": 19})
    stems = {"ಇಪ್ಪತ್ತ": 20, "ಮೂವತ್ತ": 30, "ನಲವತ್ತ": 40, "ಐವತ್ತ": 50, "ಅರವತ್ತ": 60, "ಎಪ್ಪತ್ತ": 70, "ಎಂಬತ್ತ": 80,
             "ತೊಂಬತ್ತ": 90}
    endings = {1: ["ೊಂದು"], 2: ["ೆರಡು"], 3: ["ಮೂರು"], 4: ["ನಾಲ್ಕು"], 5: ["ೈದು"], 6: ["ಾರು"], 7: ["ೇಳು"], 8: ["ೆಂಟು"],
               9: ["ೊಂಬತ್ತು"]}
    for stem, tens in stems.items():
        w[stem + "ು"] = tens
        for u, ends in endings.items():
            for e in ends:
                w[stem + e] = tens + u
                if u in (3, 4):  # spoken contraction drops the stem's last vowel: ಇಪ್ಪತ್ + ಮೂರು
                    w[stem[:-1] + e] = tens + u
    w.update({"ನೂರು": 100, "ನೂರ": 100, "ಇನ್ನೂರು": 200, "ಮುನ್ನೂರು": 300, "ನಾನೂರು": 400, "ಐನೂರು": 500, "ಆರುನೂರು": 600,
              "ಏಳುನೂರು": 700, "ಎಂಟುನೂರು": 800, "ಒಂಬೈನೂರು": 900, "ಸಾವಿರ": 1000, "ಸಾವಿರದ": 1000, "ಲಕ್ಷ": 100000,
              "ಲಕ್ಷದ": 100000, "ಅರ್ಧ": 0.5, "ಕಾಲು": 0.25, "ಮುಕ್ಕಾಲು": 0.75})
    for word, n in list(units.items()) + [("ಹತ್ತು", 10)]:
        # "-ೂವರೆ" = and a half: ಒಂದೂವರೆ 1.5, ಎರಡೂವರೆ 2.5 ... (the final ು of the unit becomes ೂ)
        if word.endswith("ು"):
            w[word[:-1] + "ೂವರೆ"] = n + 0.5
    return w


CROPS = {"maize": "ಮೆಕ್ಕೆಜೋಳ", "onion": "ಈರುಳ್ಳಿ", "tomato": "ಟೊಮೆಟೊ", "potato": "ಆಲೂಗಡ್ಡೆ", "ragi": "ರಾಗಿ",
         "tur": "ತೊಗರಿ"}

NAMES = {
    # names he hears and reads are in Kannada script: a farmer who does not read English letters cannot read
    # "Davangere Maize Merchants", and a Kannada voice stumbles on it. Unknown names are left as they were given
    "(raised his price)": "(ದರ ಹೆಚ್ಚಿಸಿದ್ದಾರೆ)",
    "KMF Cattle Feed Plant (Shikaripura)": "ಕೆಎಂಎಫ್ ಪಶು ಆಹಾರ ಘಟಕ (ಶಿಕಾರಿಪುರ)",
    "Davangere Vegetable Commission Mandi": "ದಾವಣಗೆರೆ ತರಕಾರಿ ಕಮಿಷನ್ ಮಂಡಿ",
    "Shivamogga Fresh Tomato Aggregators": "ಶಿವಮೊಗ್ಗ ಟೊಮೆಟೊ ಸಂಗ್ರಾಹಕರು",
    "Harihara Onion and Potato Traders": "ಹರಿಹರ ಈರುಳ್ಳಿ ಆಲೂಗಡ್ಡೆ ವ್ಯಾಪಾರಸ್ಥರು",
    "Harappanahalli Starch Works": "ಹರಪನಹಳ್ಳಿ ಸ್ಟಾರ್ಚ್ ವರ್ಕ್ಸ್",
    "Davangere Maize Merchants": "ದಾವಣಗೆರೆ ಮೆಕ್ಕೆಜೋಳ ವ್ಯಾಪಾರಸ್ಥರು",
    "Shivamogga Poultry Feeds": "ಶಿವಮೊಗ್ಗ ಪೌಲ್ಟ್ರಿ ಫೀಡ್ಸ್",
    "Sri Basaveshwara Traders": "ಶ್ರೀ ಬಸವೇಶ್ವರ ಟ್ರೇಡರ್ಸ್",
    "Honnali Commission Mandi": "ಹೊನ್ನಾಳಿ ಕಮಿಷನ್ ಮಂಡಿ",
    "Tungabhadra Raitha FPO": "ತುಂಗಭದ್ರಾ ರೈತ ಎಫ್‌ಪಿಒ",
    "Vijayanagara Grains": "ವಿಜಯನಗರ ಗ್ರೇನ್ಸ್",
    "Harihara Feed Mills": "ಹರಿಹರ ಫೀಡ್ ಮಿಲ್ಸ್",
    "Shiva Agro Traders": "ಶಿವ ಆಗ್ರೋ ಟ್ರೇಡರ್ಸ್",
    "Malnad Agro Bulk": "ಮಲೆನಾಡು ಆಗ್ರೋ ಬಲ್ಕ್",
    "Manjunath": "ಮಂಜುನಾಥ", "Basavaraj": "ಬಸವರಾಜ", "Shivappa": "ಶಿವಪ್ಪ", "Lakshmamma": "ಲಕ್ಷ್ಮಮ್ಮ",
}

TAP_WORDS = {"yes": "ಹೌದು", "no": "ಬೇಡ", "store": "ಗೋದಾಮಿನಲ್ಲಿ ಇಡಿ", "payout": "ಹೌದು, ಕಳಿಸಿ", "cancel": "ರದ್ದು ಮಾಡಿ",
             "confirm": "ಹೌದು, ಖಚಿತ", "mine": "ನಾನು ಹೇಳಿದ ಮೊತ್ತ", "his": "ಅವರು ಹೇಳಿದ ಮೊತ್ತ"}

MULTIPLIERS = {"ನೂರು": 100, "ನೂರ": 100, "ಸಾವಿರ": 1000, "ಸಾವಿರದ": 1000, "ಲಕ್ಷ": 100000, "ಲಕ್ಷದ": 100000}
DIGIT_MULTIPLIERS = {"ಸಾವಿರ": 1000, "ಲಕ್ಷ": 100000}
DEBT_WORDS = ("ಬಾಕಿ", "ಸಾಲ", "ಕೊಡಬೇಕು", "ಕೊಡಬೇಕಿದೆ", "ಉದ್ರಿ", "owe", "loan", "udhar", "udhaar")

LISTEN = {"yes": "ಹೌದು, ಸರಿ, ಆಯ್ತು, ok, haan", "no": "ಬೇಡ, ಇಲ್ಲ", "choose": "ಒಂದು, ಒಂದನೇದು, ಎರಡು",
          "cancel": "ರದ್ದು, ಬೇಡ ಅಂತ ಮಾಡಿ", "interest": "'ಎರಡು ರೂಪಾಯಿ ಬಡ್ಡಿ'", "half": "'ಎರಡೂವರೆ'", "bag": "ಚೀಲ"}

MESSAGES = {
    # ---- the read-back before anything is shared
    "consent_heard": "ನಾನು ಕೇಳಿದ್ದು: {qty} ಕ್ವಿಂಟಾಲ್ {crop}.",
    "consent_moisture": " ತೇವ {pct}%.",
    "consent_quote": " ನಿಮ್ಮ ವ್ಯಾಪಾರಿ ಹೇಳಿದ ಬೆಲೆ ಕ್ವಿಂಟಾಲ್‌ಗೆ {quote}.",
    "consent_claim": " {t} ಅವರು ಜನ್‌ಎಐ ಕೆಫೆಗೆ ನಿಮ್ಮ ಬಾಕಿ {total} ಎಂದು ತಿಳಿಸಿದ್ದಾರೆ.",
    "consent_agreed": " {t} ಅವರಿಗೆ ನಿಮ್ಮ ಬಾಕಿ ಒಟ್ಟು {total}.",
    "consent_dues": (" {t} ಅವರಿಗೆ ನಿಮ್ಮ ಬಾಕಿ {principal}, ನೂರಕ್ಕೆ ತಿಂಗಳಿಗೆ {rate} ರೂಪಾಯಿ ಬಡ್ಡಿ, {months} ತಿಂಗಳಿಂದ. "
                     "ಬಡ್ಡಿ ಸೇರಿ ಇಂದಿಗೆ {total}."),
    "consent_rate_assumed": " ನೀವು ಬಡ್ಡಿ ಹೇಳಲಿಲ್ಲ, ಹಾಗಾಗಿ ನೂರಕ್ಕೆ ತಿಂಗಳಿಗೆ {rate} ರೂಪಾಯಿ ಎಂದು ಲೆಕ್ಕ ಹಾಕಿದ್ದೇನೆ. ಬೇರೆ ಇದ್ದರೆ ಹೇಳಿ.",
    "consent_book": " {t} ಅವರ ಪುಸ್ತಕದಲ್ಲಿ ಬೇರೆ ಇದ್ದರೆ ಈಗಲೇ ಹೇಳಿ.",
    "consent_no_dues": " ಯಾವ ವ್ಯಾಪಾರಿಗೂ ಬಾಕಿ ಇಲ್ಲ ಎಂದು ಬರೆದುಕೊಂಡಿದ್ದೇನೆ.",
    "consent_ask": " ಸರಿ ಇದ್ದರೆ, ಹತ್ತಿರದ ಖರೀದಿದಾರರಿಂದ ಬೆಲೆ ಕೇಳಲೇ? ನಿಮ್ಮ ಹೆಸರು, ಊರು, ಫೋನ್ ನಂಬರ್ ಮತ್ತು ಬಾಕಿ ಅವರಿಗೆ ತಿಳಿಯುವುದಿಲ್ಲ.",
    # ---- the lender: his own question, his own yes
    "ask_tell_trader": ("ಇನ್ನೊಂದು ಪ್ರಶ್ನೆ. ನಿಮ್ಮ ಬಾಕಿ ಎಷ್ಟು ಎಂದು {t} ಅವರನ್ನೇ ಕೇಳಿ ಪಕ್ಕಾ ಮಾಡಲೇ? ಹಾಗೆ ಮಾಡಿದರೆ, ಬೇರೆಯವರ ದರ ಬಂದ ಮೇಲೆ "
                        "ಅದಕ್ಕಿಂತ ಹೆಚ್ಚು ಕೊಡಲು {t} ಅವರಿಗೂ ಒಂದು ಅವಕಾಶ ಸಿಗುತ್ತದೆ; ಅವರು ಕೊಟ್ಟರೆ ನೀವು ಅವರಿಗೇ ಮಾರಬಹುದು. ಇದಕ್ಕಾಗಿ, ನೀವು ಬೇರೆ "
                        "ದರ ಕೇಳುತ್ತಿದ್ದೀರಿ ಎಂದು ಅವರಿಗೆ ತಿಳಿಯುತ್ತದೆ. ಬೇಡ ಎಂದರೆ, ಅವರಿಗೆ ಈಗ ಏನೂ ಹೇಳುವುದಿಲ್ಲ; ಮಾರಾಟದ ಹಣದಿಂದ ಅವರ ಬಾಕಿ "
                        "ತೀರಿದಾಗ ಮಾತ್ರ ಅವರಿಗೆ ಗೊತ್ತಾಗುತ್ತದೆ."),
    "last_look_skipped": "ಸರಿ. {t} ಅವರಿಗೆ ಈಗ ಏನೂ ತಿಳಿಸುವುದಿಲ್ಲ. ಖರೀದಿದಾರರನ್ನು ಕೇಳುತ್ತಿದ್ದೇನೆ.",
    "trader_agreed": "{t} ಅವರು ಬಾಕಿ {total} ಎಂದು ಒಪ್ಪಿದ್ದಾರೆ.",
    "dues_dispute": ("{t} ಅವರ ಪುಸ್ತಕದಲ್ಲಿ {his} ಇದೆ. ನೀವು ಹೇಳಿದ್ದು {mine}. ಮಾರಾಟದಿಂದ ಯಾವ ಮೊತ್ತ ಕೊಡಬೇಕು? ಒಂದು: ನೀವು ಹೇಳಿದ "
                     "{mine}. ಎರಡು: ಅವರು ಹೇಳಿದ {his}. ಒಂದು ಎಂದರೆ, ಉಳಿದ ವ್ಯತ್ಯಾಸವನ್ನು ಚೀಟಿಯಲ್ಲಿ ಬರೆಯುತ್ತೇನೆ; ಅದನ್ನು ನಾನು ಕೊಡುವುದಿಲ್ಲ."),
    "dues_dispute_his": "ಸರಿ. ಮಾರಾಟದಿಂದ {t} ಅವರಿಗೆ ಅವರು ಹೇಳಿದ {paying} ಕೊಡುತ್ತೇನೆ.",
    "dues_dispute_mine": ("ಸರಿ. ಮಾರಾಟದಿಂದ {t} ಅವರಿಗೆ {paying} ಕೊಡುತ್ತೇನೆ. ಅವರು ಹೇಳುವ ಇನ್ನೂ {disputed} ನಿಮ್ಮಿಬ್ಬರ ನಡುವಿನ ವಿಷಯ; "
                          "ಚೀಟಿಯಲ್ಲಿ ಬರೆದಿರುತ್ತೇನೆ."),
    # ---- the bid round
    "bids_open": "{n} ವ್ಯಾಪಾರಸ್ಥರನ್ನು ಕೇಳಿದ್ದೇನೆ. ಅವರು ದರ ಹಾಕಿದ ಮೇಲೆ ತಿಳಿಸುತ್ತೇನೆ. ಒಬ್ಬರ ದರ ಇನ್ನೊಬ್ಬರಿಗೆ ಗೊತ್ತಾಗುವುದಿಲ್ಲ.",
    "widened": "ಕಡಿಮೆ ಖರೀದಿದಾರರು ಮಾತ್ರ ಬೆಲೆ ಕೊಟ್ಟಿದ್ದಾರೆ. ಇನ್ನೂ ಸ್ವಲ್ಪ ದೂರದ ಖರೀದಿದಾರರನ್ನು ಕೇಳುತ್ತಿದ್ದೇನೆ.",
    # ---- the offers
    "days_same": "ಅದೇ ದಿನ",
    "days_in_1": "{n} ದಿನದಲ್ಲಿ",
    "days_in_n": "{n} ದಿನದಲ್ಲಿ",
    "first_bank": " ಮೊದಲು ಬ್ಯಾಂಕ್ ಸಾಲಕ್ಕೆ {amount}.",
    "first_trader": " ಮೊದಲು {t} ಅವರಿಗೆ {amount}.",
    "first_truck": " ಲಾರಿ {amount}.",
    "options_none": "ಈಗ ಯಾವ ಬೆಲೆಯೂ ಇಲ್ಲ.",
    "below_min": " (ನಿಮ್ಮ ಕನಿಷ್ಠ ಬೆಲೆಗಿಂತ ಕಡಿಮೆ)",
    "options_best": "ಉತ್ತಮ ಬೆಲೆ: {buyer}, ಕ್ವಿಂಟಾಲ್‌ಗೆ {price}.{first} ನಿಮ್ಮ ಕೈಗೆ {in_hand}, {when}{low}.",
    "options_dues_left": " {t} ಅವರಿಗೆ ಇನ್ನೂ {left} ಬಾಕಿ ಉಳಿಯುತ್ತದೆ.",
    "options_others": " ಬೇರೆ ಆಯ್ಕೆಗಳು: ",
    "options_other": "{i}. {buyer}, ನಿಮ್ಮ ಕೈಗೆ {in_hand}, {when}{low}.",
    "options_reserve": " ಯಾವ ಬೆಲೆಯೂ ನೀವು ಹೇಳಿದ ಕನಿಷ್ಠ {reserve} ತಲುಪಿಲ್ಲ. ಬೇಕಾದರೆ ಆರಿಸಬಹುದು, ಅಥವಾ 'ಬೇಡ' ಎಂದು ಹೇಳಿ.",
    "options_matched": " ಬೇರೆಯವರ ದರ ನೋಡಿ, {t} ಅವರು ಎಲ್ಲರಿಗಿಂತ ಹೆಚ್ಚು ದರ ಕೊಟ್ಟಿದ್ದಾರೆ.",
    "options_store": (" ಸಂಗ್ರಹಿಸಿದರೆ {days} ದಿನದಲ್ಲಿ ಕ್ವಿಂಟಾಲ್‌ಗೆ ಕನಿಷ್ಠ {low} ಸಿಗುವ ಸಾಧ್ಯತೆ ಇದೆ "
                      "(ಹಿಂದಿನ ವರ್ಷಗಳಲ್ಲಿ ಹತ್ತು ಸಲಕ್ಕೆ ಎಂಟು ಸಲ ಇಷ್ಟಾದರೂ ಸಿಕ್ಕಿದೆ). ಗೋದಾಮಿನ ಸಾಲ ಸಿಗುತ್ತದೆ."),
    "options_wait_risky": " ಕಾಯುವುದರಿಂದ ಹೆಚ್ಚು ಸಿಗಬಹುದು, ಆದರೆ ಬೆಲೆ ಇಳಿಯುವ ಅಪಾಯವೂ ಇದೆ. ಈಗ ಮಾರುವುದು ಸುರಕ್ಷಿತ.",
    "options_sell_now": " ಕಾಯುವುದರಿಂದ ಲಾಭ ಕಾಣುತ್ತಿಲ್ಲ, ಈಗ ಮಾರುವುದು ಒಳ್ಳೆಯದು.",
    "options_say_one": " ಇದು ಬೇಕಾದರೆ 'ಒಂದು' ಎಂದು ಹೇಳಿ.",
    "options_say_two": " ಯಾವುದು ಬೇಕು? ಒಂದು ಅಥವಾ ಎರಡು ಎಂದು ಹೇಳಿ.",
    "options_say_three": " ಯಾವುದು ಬೇಕು? ಒಂದು, ಎರಡು ಅಥವಾ ಮೂರು ಎಂದು ಹೇಳಿ.",
    "village_load_1": ("ನಿಮ್ಮ ಊರಿನ ಇನ್ನೂ {n} ರೈತರು ಇದೇ ಬೆಳೆ ಮಾರುತ್ತಿದ್ದಾರೆ. ಎಲ್ಲರ ಬೆಳೆ {buyer} ಅವರಿಗೆ ಒಂದೇ ಲಾರಿಯಲ್ಲಿ ಹೋದರೆ, "
                       "ನಿಮಗೆ ಲಾರಿ ಖರ್ಚು {gain} ಕಡಿಮೆ ಆಗುತ್ತದೆ; ಅಷ್ಟು ಹಣ ನಿಮ್ಮ ಕೈಗೆ ಹೆಚ್ಚು ಬರುತ್ತದೆ."),
    "village_load_n": ("ನಿಮ್ಮ ಊರಿನ ಇನ್ನೂ {n} ರೈತರು ಇದೇ ಬೆಳೆ ಮಾರುತ್ತಿದ್ದಾರೆ. ಎಲ್ಲರ ಬೆಳೆ {buyer} ಅವರಿಗೆ ಒಂದೇ ಲಾರಿಯಲ್ಲಿ ಹೋದರೆ, "
                       "ನಿಮಗೆ ಲಾರಿ ಖರ್ಚು {gain} ಕಡಿಮೆ ಆಗುತ್ತದೆ; ಅಷ್ಟು ಹಣ ನಿಮ್ಮ ಕೈಗೆ ಹೆಚ್ಚು ಬರುತ್ತದೆ."),
    "quote_is_better": ("ಗಮನಿಸಿ: ನಿಮ್ಮ ವ್ಯಾಪಾರಿ ಹೇಳಿದ ಕ್ವಿಂಟಾಲ್‌ಗೆ {quote} ಈ ಎಲ್ಲಾ ಬೆಲೆಗಳಿಗಿಂತ ಕೈಗೆ ಹೆಚ್ಚು ತರುತ್ತದೆ. ಇವುಗಳಲ್ಲಿ ಯಾವುದನ್ನೂ "
                        "ತೆಗೆದುಕೊಳ್ಳಬೇಕಾಗಿಲ್ಲ."),
    "dues_not_covered": "ಗಮನಿಸಿ: {t} ಅವರಿಗೆ ಬಾಕಿ {dues}. ಈ ಮಾರಾಟದಿಂದ ಪೂರ್ತಿ ತೀರುವುದಿಲ್ಲ, ಸುಮಾರು {carried} ಉಳಿಯುತ್ತದೆ.",
    # ---- his choice, read back for the second yes
    "confirm_sale": ("ನೀವು ಆರಿಸಿದ್ದು {buyer}. {qty} ಕ್ವಿಂಟಾಲ್, ಕ್ವಿಂಟಾಲ್‌ಗೆ {price}: ಒಟ್ಟು "
                     "{gross}.{first} ನಿಮ್ಮ ಕೈಗೆ {in_hand}, {when}. ಖರೀದಿದಾರರ ಹಣ ಬಂದ ಮೇಲೆ ಮಾತ್ರ "
                     "ಲಾರಿ ಬರುತ್ತದೆ. ಲೋಡ್ ಮಾಡುವ ಮೊದಲು ನಿಮ್ಮ ಹೊಲದಲ್ಲೇ ತೂಕ ಮತ್ತು ತೇವ ನೋಡುತ್ತೇವೆ; ನೀವು ಹೇಳಿದ್ದಕ್ಕಿಂತ ಬೇರೆ ಬಂದರೆ, ಹಣ "
                     "ಕಳಿಸುವ ಮೊದಲು ಹೊಸ ಲೆಕ್ಕ ಓದಿ ಹೇಳುತ್ತೇನೆ. ಈ ಮಾರಾಟ ಪಕ್ಕಾ ಮಾಡಲೇ?"),
    "confirm_store_loan_1": ("ನೀವು ಗೋದಾಮು ಆರಿಸಿದ್ದೀರಿ. ಬೆಳೆ ಗೋದಾಮಿಗೆ ಹೋಗುತ್ತದೆ; ಅದರ ಮೇಲೆ {loan} ಸಾಲ, ನೂರಕ್ಕೆ ತಿಂಗಳಿಗೆ ಸುಮಾರು {m} ರೂಪಾಯಿ "
                             "ಬಡ್ಡಿ."),
    "confirm_store_loan_n": ("ನೀವು ಗೋದಾಮು ಆರಿಸಿದ್ದೀರಿ. ಬೆಳೆ ಗೋದಾಮಿಗೆ ಹೋಗುತ್ತದೆ; ಅದರ ಮೇಲೆ {loan} ಸಾಲ, ನೂರಕ್ಕೆ ತಿಂಗಳಿಗೆ ಸುಮಾರು {m} ರೂಪಾಯಿ "
                             "ಬಡ್ಡಿ."),
    "confirm_store_trader": " ಅದರಲ್ಲಿ ಮೊದಲು {t} ಅವರಿಗೆ {amount}.",
    "confirm_store_end": (" ಈಗ ನಿಮ್ಮ ಕೈಗೆ {to_farmer}. ಸಾಲ ಮತ್ತು ಬಡ್ಡಿ ಮುಂದೆ ಬೆಳೆ ಮಾರಿದಾಗ ಕಳೆಯುತ್ತದೆ. ಜನ್‌ಎಐ ಕೆಫೆ ಸಹಾಯಕರು ಇದನ್ನು ನಿಮಗೆ "
                          "ಓದಿ ಹೇಳಿದ್ದಕ್ಕೆ ಸಾಕ್ಷಿ ಮಾತ್ರ; ಸಾಲಕ್ಕೆ ಅವರು ಜಾಮೀನು ಅಲ್ಲ. ಪಕ್ಕಾ ಮಾಡಲೇ?"),
    # ---- the sale, the money, the truck
    "sale_agreed": ("{buyer} ಜೊತೆ ಮಾರಾಟ ಒಪ್ಪಿಗೆಯಾಗಿದೆ. ಅವರು {by} ಹಣ ಜಮೆ ಮಾಡಬೇಕು. ಹಣ ಬರುವವರೆಗೆ ಲಾರಿ ಬರುವುದಿಲ್ಲ. ಲಾರಿ ಲೋಡ್ "
                    "ಆಗುವವರೆಗೆ ನೀವು ರದ್ದು ಮಾಡಬಹುದು."),
    "by_today": "ಇಂದೇ",
    "by_within_1": "{n} ದಿನದೊಳಗೆ",
    "by_within_n": "{n} ದಿನದೊಳಗೆ",
    "funds_in": "{buyer} ಅವರ ಹಣ ಜಮೆಯಾಗಿದೆ. ಈಗ ಲಾರಿ ಬುಕ್ ಮಾಡುತ್ತಿದ್ದೇನೆ.",
    "payment_chased": "ಖರೀದಿದಾರರ ಹಣ ಇನ್ನೂ ಬಂದಿಲ್ಲ, ಹಾಗಾಗಿ ಲಾರಿ ಕಳಿಸಿಲ್ಲ. ನಿಮ್ಮ ಬೆಳೆ ನಿಮ್ಮ ಬಳಿಯೇ ಇದೆ. ನೆನಪಿಸಿದ್ದೇನೆ ({n}).",
    "buyer_did_not_pay": "{buyer} ಹಣ ಜಮೆ ಮಾಡಲಿಲ್ಲ, ಹಾಗಾಗಿ ಅವರ ಬೆಲೆಯನ್ನು ತೆಗೆದುಹಾಕಿದ್ದೇನೆ. ನಿಮ್ಮ ಬೆಳೆ ನಿಮ್ಮ ಬಳಿಯೇ ಇದೆ.",
    "buyer_backed_out": "{buyer} ಹಿಂದೆ ಸರಿದರು. ಉಳಿದ ಆಯ್ಕೆಗಳನ್ನು ಮತ್ತೆ ಹೇಳುತ್ತೇನೆ, ನೀವೇ ಆರಿಸಿ.",
    "sale_cancelled": "{buyer} ಜೊತೆಗಿನ ಮಾರಾಟ ರದ್ದಾಗಿದೆ. ನಿಮ್ಮ ಬೆಳೆ ನಿಮ್ಮ ಬಳಿಯೇ ಇದೆ.",
    "offers_expired": "ಈ ಬೆಲೆಗಳು ಎರಡು ದಿನಕ್ಕಿಂತ ಹಳೆಯವು. ಖರೀದಿದಾರರನ್ನು ಮತ್ತೆ ಕೇಳುತ್ತಿದ್ದೇನೆ.",
    "clock_morning": "ಬೆಳಿಗ್ಗೆ",
    "clock_afternoon": "ಮಧ್ಯಾಹ್ನ",
    "clock_evening": "ಸಂಜೆ",
    "clock_night": "ರಾತ್ರಿ",
    "clock_time": "{part} {h}:{mm}",
    "truck_booked": "ಲಾರಿ ಬುಕ್ ಆಗಿದೆ.{when}{extra}",
    "truck_when": " {clock} ಕ್ಕೆ ಬರುತ್ತದೆ.",
    "truck_shared_1": " ನಿಮ್ಮ ಊರಿನ ಇನ್ನೂ {n} ಜನರ ಜೊತೆ ಹಂಚಿಕೊಂಡು ಖರ್ಚು ಕಡಿಮೆ.",
    "truck_shared_n": " ನಿಮ್ಮ ಊರಿನ ಇನ್ನೂ {n} ಜನರ ಜೊತೆ ಹಂಚಿಕೊಂಡು ಖರ್ಚು ಕಡಿಮೆ.",
    "truck_rebooked": "ಲಾರಿ ರದ್ದಾಯಿತು. ಬೇರೆ ಲಾರಿ ಬುಕ್ ಮಾಡಿದ್ದೇನೆ, ನೀವು ಏನೂ ಮಾಡಬೇಕಿಲ್ಲ.",
    # ---- the slip and the payout
    "slip_weighed": "ತೂಕ {weighed} ಕ್ವಿಂಟಾಲ್ ಬಂದಿದೆ (ನೀವು ಹೇಳಿದ್ದು {declared}). ",
    "slip_moisture": ("ತೇವ {pct}% ಬಂದಿದೆ; ಖರೀದಿದಾರರಿಗೆ ಮೊದಲೇ ತೋರಿಸಿದ ಪಟ್ಟಿಯಂತೆ ಬೆಲೆಯಲ್ಲಿ ಶೇಕಡ "
                      "{cut} ಕಡಿತ. "),
    "slip_claim": "ಖರೀದಿದಾರರು ತಮ್ಮ ಗೇಟಿನಲ್ಲಿ ಹೆಚ್ಚು ಕಡಿತ ಕೇಳಿದ್ದಾರೆ; ಅದನ್ನು ಹಾಕಿಲ್ಲ, ಕೆಫೆಗೆ ತಿಳಿಸಿದ್ದೇನೆ. ",
    "slip_total": "ಒಟ್ಟು ಮಾರಾಟ {gross}.",
    "slip_loan": " ಗೋದಾಮಿನ ಸಾಲ ಬಡ್ಡಿ ಸೇರಿ {amount} ಬ್ಯಾಂಕಿಗೆ ಮೊದಲು ತೀರಿಸಲಾಗುವುದು.",
    "slip_trader_part": (" {t} ಅವರ ಬಾಕಿ ಬಡ್ಡಿ ಸೇರಿ {dues}. ಈ ಮಾರಾಟದಿಂದ {amount} ಅವರಿಗೆ ಕೊಡಲಾಗುವುದು; "
                         "ಇನ್ನೂ {owed} ಬಾಕಿ ಉಳಿಯುತ್ತದೆ."),
    "slip_trader_full": " {t} ಅವರ ಬಾಕಿ ಬಡ್ಡಿ ಸೇರಿ {amount} ಮೊದಲು ಪೂರ್ತಿ ತೀರಿಸಲಾಗುವುದು.",
    "slip_after_loan_paid": " ಸಾಲದ ನಂತರ ಉಳಿದ {t} ಅವರ ಬಾಕಿ {amount} ಕೂಡ ತೀರಿಸಲಾಗುವುದು.",
    "slip_after_loan_owed": " {t} ಅವರಿಗೆ ಇನ್ನೂ {amount} ಬಾಕಿ ಉಳಿಯುತ್ತದೆ.",
    "slip_disputed": " {t} ಅವರು ಹೇಳುವ ಇನ್ನೂ {amount} ಇನ್ನೂ ಇತ್ಯರ್ಥ ಆಗಿಲ್ಲ; ಅದನ್ನು ಕೊಟ್ಟಿಲ್ಲ.",
    "slip_truck": " ಲಾರಿ {amount}.",
    "slip_to_you": " ನಿಮ್ಮ ಖಾತೆಗೆ {amount}.",
    "slip_to_you_payee": " ನಿಮ್ಮ ಖಾತೆಗೆ {amount} ({payee} ಅವರ ಹೆಸರಿನ ಖಾತೆ).",
    "slip_told": " (ನೀವು ಆರಿಸಿದಾಗ ಹೇಳಿದ್ದು {amount}.)",
    "slip_ask": " ಹಣ ಕಳಿಸಲೇ?",
    "payout_held": ("ಸರಿ, ಹಣ ಯಾರಿಗೂ ಕಳಿಸಿಲ್ಲ. ಅದು ಸುರಕ್ಷಿತವಾಗಿ ಇದೆ. ಜನ್‌ಎಐ ಕೆಫೆ ಸಹಾಯಕರು ನಿಮಗೆ ಕರೆ ಮಾಡುತ್ತಾರೆ. ಒಪ್ಪಿಗೆ ಇದ್ದಾಗ "
                    "'ಹೌದು' ಎಂದು ಹೇಳಿ."),
    "paid_credited": "{amount} ನಿಮ್ಮ ಖಾತೆಗೆ ಜಮೆಯಾಗಿದೆ.",
    "paid_receipt_full": " {t} ಅವರಿಗೆ {amount} ತಲುಪಿದೆ; ನಿಮ್ಮ ಲೆಕ್ಕ ಪೂರ್ತಿ ತೀರಿದೆ ಎಂದು ಅವರು ರಸೀದಿ ಕೊಟ್ಟಿದ್ದಾರೆ.",
    "paid_receipt_part": " {t} ಅವರಿಗೆ {amount} ತಲುಪಿದೆ; ಇದು ಭಾಗಶಃ ಪಾವತಿ ಎಂದು ಅವರು ರಸೀದಿ ಕೊಟ್ಟಿದ್ದಾರೆ.",
    "paid_no_receipt": (" {t} ಅವರಿಗೆ {amount} ಕಳಿಸಿದ್ದೇನೆ. ಅವರು ಇನ್ನೂ ರಸೀದಿ ಕೊಟ್ಟಿಲ್ಲ; ಬ್ಯಾಂಕ್ ಉಲ್ಲೇಖ ಸಂಖ್ಯೆ "
                        "{utr} ನಿಮ್ಮ ಪುರಾವೆ. ಕೆಫೆಯವರು ಅವರನ್ನು ಕೇಳುತ್ತಾರೆ."),
    "paid_thanks": " ಧನ್ಯವಾದಗಳು.",
    # ---- storage
    "loan_slip_receipt": "ಗೋದಾಮಿನ ರಸೀದಿ ಬಂದಿದೆ; ಅದರ ನಂಬರ್ SMS ನಲ್ಲಿ ಇದೆ. ಸಾಲ {loan} ಮಂಜೂರಾಗಿದೆ.",
    "loan_slip_trader_part": (" ಮೊದಲು {t} ಅವರಿಗೆ {amount}. ಇನ್ನೂ {owed} ಬಾಕಿ ಉಳಿಯುತ್ತದೆ; "
                              "ಬೆಳೆ ಮಾರಿದಾಗ ಬ್ಯಾಂಕಿನ ನಂತರ ಅದನ್ನು ತೀರಿಸಲಾಗುವುದು."),
    "loan_slip_trader_full": " ಮೊದಲು {t} ಅವರ ಬಾಕಿ {amount} ಪೂರ್ತಿ ತೀರಿಸಲಾಗುವುದು.",
    "loan_slip_ask": " ನಿಮಗೆ {amount}. ಹಣ ಕಳಿಸಲೇ?",
    "stored_owed": ("ಬೆಳೆ ಗೋದಾಮಿನಲ್ಲಿ ಸುರಕ್ಷಿತ. ವ್ಯಾಪಾರಿಗೆ ಇನ್ನೂ {owed} ಬಾಕಿ ಇದೆ, ಮಾರಾಟದಿಂದ ತೀರಿಸುತ್ತೇವೆ. "
                    "ಬೆಲೆ ಏರಿದಾಗ ನಾನೇ ತಿಳಿಸುತ್ತೇನೆ."),
    "stored_clear": "ಬೆಳೆ ಗೋದಾಮಿನಲ್ಲಿ ಸುರಕ್ಷಿತ. ವ್ಯಾಪಾರಿಯ ಬಾಕಿ ತೀರಿದೆ. ಬೆಲೆ ಏರಿದಾಗ ನಾನೇ ತಿಳಿಸುತ್ತೇನೆ.",
    "loan_rejected": "ಗೋದಾಮಿನ ಸಾಲ ಸಿಗಲಿಲ್ಲ. ಈಗ ಮಾರುವ ಆಯ್ಕೆಗಳನ್ನು ಹೇಳುತ್ತೇನೆ.",
    # ---- stops
    "stopped": "ನಾನು ಇಲ್ಲಿ ನಿಲ್ಲಿಸುತ್ತಿದ್ದೇನೆ. ಜನ್‌ಎಐ ಕೆಫೆ ಸಹಾಯಕರು ನಿಮಗೆ ಕರೆ ಮಾಡುತ್ತಾರೆ.",
    "need_approval": "ಇದಕ್ಕೆ ನಿಮ್ಮ ಒಪ್ಪಿಗೆ ಬೇಕು. 'ಹೌದು' ಎಂದು ಹೇಳಿ.",
}

LANG = Language(
    code="kn", name="ಕನ್ನಡ", name_en="Kannada", script="Kannada", script_range=("ಀ", "೿"),
    digits="೦೧೨೩೪೫೬೭೮೯", region="Karnataka", mix="English or Hindi",
    number_words=_number_words(), multipliers=MULTIPLIERS, digit_multipliers=DIGIT_MULTIPLIERS, debt_words=DEBT_WORDS,
    listen=LISTEN, crops=CROPS, names=NAMES, tap_words=TAP_WORDS,
    speech_locale="kn-IN", voice="kn-IN-GaganNeural", alt_voice="kn-IN-SapnaNeural", voice_env="AZURE_SPEECH_VOICE",
    messages=MESSAGES,
)


# --- demand view ---
# who needs his crop this week, said once before the consent question. A count by kind; never a name, never a price.
# Kept apart from MESSAGES and NAMES above, which reproduce the Kannada snapshot byte for byte
DEMAND_MESSAGES = {
    "demand_line_1": ("ಈ ವಾರ {km} ಕಿಲೋಮೀಟರ್ ಒಳಗಿನ {n} ಖರೀದಿದಾರರಿಗೆ {crop} ಬೇಕಾಗಿದೆ: {kinds}. ಬೆಲೆ ಮುಚ್ಚಿದ ದರದಲ್ಲಿ "
                      "ಮಾತ್ರ ಬರುತ್ತದೆ."),
    "demand_line_n": ("ಈ ವಾರ {km} ಕಿಲೋಮೀಟರ್ ಒಳಗಿನ {n} ಖರೀದಿದಾರರಿಗೆ {crop} ಬೇಕಾಗಿದೆ: {kinds}. ಬೆಲೆ ಮುಚ್ಚಿದ ದರದಲ್ಲಿ "
                      "ಮಾತ್ರ ಬರುತ್ತದೆ."),
    "demand_none": ("ಈ ವಾರ {km} ಕಿಲೋಮೀಟರ್ ಒಳಗೆ ಯಾವ ಖರೀದಿದಾರರೂ {crop} ಬೇಕು ಎಂದು ಹೇಳಿಲ್ಲ. ಆದರೂ ಹತ್ತಿರದ ಎಲ್ಲ "
                    "ಖರೀದಿದಾರರನ್ನು ಕೇಳುತ್ತೇನೆ."),
    "demand_trader_1": "{n} ಮಂಡಿ ವ್ಯಾಪಾರಿ",
    "demand_trader_n": "{n} ಮಂಡಿ ವ್ಯಾಪಾರಿಗಳು",
    "demand_processor_1": "{n} ಮಿಲ್",
    "demand_processor_n": "{n} ಮಿಲ್‌ಗಳು",
    "demand_fpo_1": "{n} ರೈತರ ಕಂಪನಿ",
    "demand_fpo_n": "{n} ರೈತರ ಕಂಪನಿಗಳು",
    "demand_bulk_1": "{n} ದೊಡ್ಡ ಖರೀದಿದಾರ",
    "demand_bulk_n": "{n} ದೊಡ್ಡ ಖರೀದಿದಾರರು",
    "demand_retailer_1": "{n} ಅಂಗಡಿ",
    "demand_retailer_n": "{n} ಅಂಗಡಿಗಳು",
}
MESSAGES.update(DEMAND_MESSAGES)
# the two stores added with the demand view, as they are read out
STORE_NAMES = {
    "Hasiru Mart (Davangere store)": "ಹಸಿರು ಮಾರ್ಟ್ (ದಾವಣಗೆರೆ ಅಂಗಡಿ)",
    "Tunga Fresh Store (Shivamogga)": "ತುಂಗಾ ಫ್ರೆಶ್ ಸ್ಟೋರ್ (ಶಿವಮೊಗ್ಗ)",
}

# --- call channel ---
# Only on a phone call (P1-B; the telephone line is simulated). Machine drafted 16 Dec 2026, native check pending.
MESSAGES.update({
    "call_hello": "ನಮಸ್ಕಾರ, ನಾನು ಬೆಲೆ. ನಿಮ್ಮ ಬೆಳೆ ಮಾರಲು ಸಹಾಯ ಮಾಡುತ್ತೇನೆ.",
    "call_pin": " ನಿಮ್ಮ {n} ಅಂಕಿಯ ಕರೆ ಪಿನ್ ಸಂಖ್ಯೆಯನ್ನು ಕೀಪ್ಯಾಡ್‌ನಲ್ಲಿ ಒತ್ತಿ.",
    "call_pin_wrong": "ಆ ಪಿನ್ ಸರಿಯಿಲ್ಲ. ಮತ್ತೆ ಒತ್ತಿ.",
    "call_pin_locked": ("{n} ಸಲ ತಪ್ಪು ಪಿನ್ ಬಂದಿದೆ, ಹಾಗಾಗಿ ಈ ನಂಬರಿನ ಕರೆ ಪಿನ್ ನಿಲ್ಲಿಸಿದ್ದೇನೆ. ನಿಮ್ಮ ಫೋನಿಗೆ ಬರುವ ಕೋಡ್ "
                        "ಜೊತೆ ಜನ್‌ಎಐ ಕೆಫೆಯಲ್ಲಿ ಹೊಸ ಪಿನ್ ಇಟ್ಟುಕೊಂಡು ಮತ್ತೆ ಕರೆ ಮಾಡಿ. ನಮಸ್ಕಾರ."),
    "call_no_pin": ("ಈ ನಂಬರಿಗೆ ಕರೆ ಪಿನ್ ಇಟ್ಟಿಲ್ಲ, ಹಾಗಾಗಿ ಫೋನಿನಲ್ಲಿ ನಿಮ್ಮ ಮಾರಾಟ ತೆರೆಯಲು ಆಗುವುದಿಲ್ಲ. ಜನ್‌ಎಐ ಕೆಫೆಯಲ್ಲಿ "
                    "ಅಥವಾ ಬೆಲೆ ಆ್ಯಪ್‌ನಲ್ಲಿ ಪಿನ್ ಇಟ್ಟುಕೊಂಡು ಮತ್ತೆ ಕರೆ ಮಾಡಿ. ನಮಸ್ಕಾರ."),
    "call_not_registered": "ಈ ನಂಬರ್ ಬೆಲೆಯಲ್ಲಿ ನೋಂದಣಿ ಆಗಿಲ್ಲ. ದಯವಿಟ್ಟು ಜನ್‌ಎಐ ಕೆಫೆಗೆ ಬನ್ನಿ. ನಮಸ್ಕಾರ.",
    "call_say_lot": ("ಬೀಪ್ ಶಬ್ದದ ನಂತರ, ಏನು ಮಾರಬೇಕು ಎಂದು ಹೇಳಿ: ಯಾವ ಬೆಳೆ, ಎಷ್ಟು, ಯಾವಾಗ ಸಿದ್ಧ, ಯಾವುದಾದರೂ ವ್ಯಾಪಾರಿಗೆ "
                     "ಬಾಕಿ ಇದ್ದರೆ ಎಷ್ಟು, ಎಷ್ಟು ಬಡ್ಡಿ."),
    "call_say_again": "ನೀವು ಹೇಳಿದ್ದೆಲ್ಲಾ ನನಗೆ ಖಚಿತವಾಗಿ ಅರ್ಥವಾಗಲಿಲ್ಲ. ಬೀಪ್ ನಂತರ ಇನ್ನೊಮ್ಮೆ ಹೇಳಿ.",
    "call_go_cafe": ("ಈಗಲೂ ಖಚಿತವಾಗಲಿಲ್ಲ, ಹಾಗಾಗಿ ಏನನ್ನೂ ಮಾರಾಟಕ್ಕೆ ಇಟ್ಟಿಲ್ಲ. ಜನ್‌ಎಐ ಕೆಫೆಗೆ ಹೋಗಿ, ಅವರು ಸಹಾಯ "
                     "ಮಾಡುತ್ತಾರೆ. ನಮಸ್ಕಾರ."),
    "call_hold": "ಸ್ವಲ್ಪ ಇರಿ, ನೀವು ಹೇಳಿದ್ದನ್ನು ಕೇಳುತ್ತಿದ್ದೇನೆ.",
    "call_keys_yes_no": " ಹೌದು ಎಂದರೆ 1 ಒತ್ತಿ, ಬೇಡ ಎಂದರೆ 2 ಒತ್ತಿ. ಬಾಯಲ್ಲಿ ಹೇಳಿದರೂ ಸರಿ.",
    "call_keys_choose_1": " ಇದು ಬೇಕಾದರೆ 1 ಒತ್ತಿ. ಬಾಯಲ್ಲಿ ಹೇಳಿದರೂ ಸರಿ.",
    "call_keys_choose_n": " ನಿಮಗೆ ಬೇಕಾದ ಆಯ್ಕೆಯ ಸಂಖ್ಯೆ ಒತ್ತಿ, 1 ರಿಂದ {n} ರವರೆಗೆ. ಬಾಯಲ್ಲಿ ಹೇಳಿದರೂ ಸರಿ.",
    "call_repeat": "ಕ್ಷಮಿಸಿ, ನನಗೆ ಅರ್ಥವಾಗಲಿಲ್ಲ. ",
    "call_too_many": "ನನಗೆ ಅರ್ಥವಾಗಲಿಲ್ಲ, ಹಾಗಾಗಿ ಏನನ್ನೂ ಮಾಡಿಲ್ಲ. ಮತ್ತೆ ಕರೆ ಮಾಡಿ, ಅಥವಾ ಜನ್‌ಎಐ ಕೆಫೆಗೆ ಹೋಗಿ. ನಮಸ್ಕಾರ.",
    "call_wait_bids": (" ವ್ಯಾಪಾರಸ್ಥರ ದರ ಬರಲು ಕೆಲವು ಗಂಟೆ ಬೇಕು. ಆಮೇಲೆ ಇದೇ ನಂಬರಿಗೆ ಮತ್ತೆ ಕರೆ ಮಾಡಿ, ನಿಲ್ಲಿಸಿದ "
                       "ಕಡೆಯಿಂದಲೇ ಮುಂದುವರಿಸುತ್ತೇನೆ. ನಮಸ್ಕಾರ."),
    "call_wait_money": " ಆಮೇಲೆ ಇದೇ ನಂಬರಿಗೆ ಮತ್ತೆ ಕರೆ ಮಾಡಿ, ನಿಲ್ಲಿಸಿದ ಕಡೆಯಿಂದಲೇ ಮುಂದುವರಿಸುತ್ತೇನೆ. ನಮಸ್ಕಾರ.",
    "call_not_on_call": "ಅದಕ್ಕೆ ಬೆಲೆ ಆ್ಯಪ್ ಬಳಸಿ, ಅಥವಾ ಜನ್‌ಎಐ ಕೆಫೆಗೆ ಹೋಗಿ. ನಮಸ್ಕಾರ.",
    "call_store_at_cafe": (" ಬೆಳೆಯನ್ನು ಗೋದಾಮಿನಲ್ಲಿ ಇಟ್ಟು ಸಾಲ ತೆಗೆದುಕೊಳ್ಳುವ ದಾರಿಯೂ ಇದೆ, ಆದರೆ ಅದನ್ನು ಜನ್‌ಎಐ ಕೆಫೆಯಲ್ಲಿ "
                           "ಆರಿಸಬೇಕು, ಫೋನಿನಲ್ಲಿ ಅಲ್ಲ."),
    "call_dispute_cafe": "{t} ಅವರ ಲೆಕ್ಕಕ್ಕೂ ನೀವು ಹೇಳಿದ ಲೆಕ್ಕಕ್ಕೂ ವ್ಯತ್ಯಾಸ ಇದೆ. ಅದನ್ನು ಜನ್‌ಎಐ ಕೆಫೆಯಲ್ಲಿ ಬಗೆಹರಿಸಿಕೊಳ್ಳಿ. ನಮಸ್ಕಾರ.",
    "call_goodbye": " ನಮಸ್ಕಾರ.",
})

# --- the levels of the final spec: their sentences live in lang/more/, one file per level ---
from bele.lang import more as _more  # noqa: E402

_more.add_to(MESSAGES, "kn")
