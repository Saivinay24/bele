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
