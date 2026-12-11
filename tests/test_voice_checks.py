"""Plausibility checks run on the model's parsed fields, no network."""
from bele.voice.gemini import plausibility


def test_mishear_100_as_3_bags_is_asked_back():
    # eval case 7: 'ನೂರು ಚೀಲ' (100 bags) heard as 'ಮೂರು ಚೀಲ' (3 bags) on 8 kHz audio -> 1.5 quintal
    raw = {"quantity": 3, "quantity_unit": "bag", "bag_kg": 50, "quantity_span": "ಮೂರು ಚೀಲ", "has_dues": False}
    flags = plausibility(raw)
    assert [f.name for f in flags] == ["quantity"] and not flags[0].grounded


def test_normal_lot_passes():
    assert plausibility({"quantity": 20, "quantity_unit": "quintal", "has_dues": False}) == []


def test_dues_without_name_is_asked_back():
    flags = plausibility({"quantity": 70, "quantity_unit": "quintal", "has_dues": True, "trader_name": None})
    assert [f.name for f in flags] == ["trader_name"]


# ------------------------------------------------------------------ after the 9 Dec jury review (2.3)

from bele.voice.gemini import KN_NUMBER_WORDS, ground, numbers_in, rate_check  # noqa: E402


def test_every_number_from_1_to_99_has_a_kannada_word():
    """The table had no 11, 13, 14, 16 to 19, 21 to 24 ...: 'eighteen bags' in words could never be grounded."""
    have = {int(v) for v in KN_NUMBER_WORDS.values() if float(v).is_integer()}
    assert set(range(1, 100)) <= have
    assert KN_NUMBER_WORDS["ಹದಿನೆಂಟು"] == 18 and KN_NUMBER_WORDS["ಇಪ್ಪತ್ತಮೂರು"] == 23 == KN_NUMBER_WORDS["ಇಪ್ಪತ್ಮೂರು"]
    assert KN_NUMBER_WORDS["ತೊಂಬತ್ತೊಂಬತ್ತು"] == 99 and KN_NUMBER_WORDS["ನಲವತ್ತೈದು"] == 45


def test_spoken_amounts_are_read_as_numbers():
    assert 18.0 in numbers_in("ಹದಿನೆಂಟು ಚೀಲ")
    assert 25000.0 in numbers_in("ಇಪ್ಪತ್ತೈದು ಸಾವಿರ ಬಾಕಿ")
    assert 2500.0 in numbers_in("ಎರಡೂವರೆ ಸಾವಿರ")
    assert 1500.0 in numbers_in("ಸಾವಿರದ ಐನೂರು")
    assert 120.0 in numbers_in("ನೂರ ಇಪ್ಪತ್ತು")
    assert 2.5 in numbers_in("ಎರಡೂವರೆ ರೂಪಾಯಿ ಬಡ್ಡಿ")
    assert ground("ಹದಿನೆಂಟು ಚೀಲ ಮೆಕ್ಕೆಜೋಳ ಇದೆ", "quantity", 18, "ಹದಿನೆಂಟು ಚೀಲ", True).grounded


def test_two_and_a_half_rupees_reported_as_two_is_flagged():
    """HONEST_LOG 22: 'two and a half rupees' interest was heard as 24% a year and nothing flagged it."""
    tr = "ಮಂಜುನಾಥ ಅವರಿಗೆ ಹದಿನೈದು ಸಾವಿರ ಬಾಕಿ, ಎರಡೂವರೆ ರೂಪಾಯಿ ಬಡ್ಡಿ"
    wrong = rate_check({"interest_rate_pct_per_year": 24, "interest_span": "ಎರಡೂವರೆ ರೂಪಾಯಿ ಬಡ್ಡಿ"}, tr)
    assert [f.name for f in wrong] == ["interest_rate"] and not wrong[0].grounded
    assert rate_check({"interest_rate_pct_per_year": 30, "interest_span": "ಎರಡೂವರೆ ರೂಪಾಯಿ ಬಡ್ಡಿ"}, tr) == []
    assert rate_check({"interest_rate_pct_per_year": 24, "interest_span": "ಎರಡು ರೂಪಾಯಿ ಬಡ್ಡಿ"},
                      "ಎರಡು ರೂಪಾಯಿ ಬಡ್ಡಿ") == []


def test_a_debt_in_the_words_that_was_not_filled_in_is_asked_about():
    """HONEST_LOG 22: a Rs 5,000 debt was in the transcript and no field held it; the checks were silent."""
    raw = {"transcript": "ಇಪ್ಪತ್ತು ಕ್ವಿಂಟಾಲ್ ಮೆಕ್ಕೆಜೋಳ ಇದೆ. ಪ್ರಕಾಶ್ ಅವರಿಗೆ 5000 ಬಾಕಿ ಇದೆ.", "quantity": 20,
           "quantity_unit": "quintal", "has_dues": False}
    assert [f.name for f in plausibility(raw)] == ["dues"]
    raw["transcript"] = "ಇಪ್ಪತ್ತು ಕ್ವಿಂಟಾಲ್ ಮೆಕ್ಕೆಜೋಳ ಇದೆ."
    assert plausibility(raw) == []


def test_bags_without_a_weight_are_asked_back_not_assumed():
    raw = {"quantity": 40, "quantity_unit": "bag", "bag_kg": None, "quantity_span": "ನಲವತ್ತು ಚೀಲ", "has_dues": False}
    flags = plausibility(raw)
    assert [f.name for f in flags] == ["quantity"] and "kilos a bag holds" in flags[0].reason
    assert plausibility({**raw, "bag_kg": 60}) == []
