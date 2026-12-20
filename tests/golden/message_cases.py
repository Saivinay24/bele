"""Representative arguments for every message function, one case per branch. The Kannada golden snapshot
(messages_kn.json) was written from these cases on the code as it was before the language layer (HEAD 5f379b1),
and test_lang.py checks the table-driven messages reproduce it byte for byte. The same cases drive the Telugu
and Hindi checks (every case renders, no placeholder is left unfilled)."""
from __future__ import annotations

from datetime import datetime
from types import SimpleNamespace as NS


def lot(moisture=None, quote=None, crop="maize", qty=20.0):
    return NS(crop=crop, quantity_qtl=qty, moisture_pct=moisture, trader_quote_per_qtl=quote)


def dues(source="farmer", agreed=None, rate=None, principal=15000.0, days=120, name="Manjunath"):
    return NS(trader_name=name, source=source, agreed_total_rupees=agreed, rate_pa=rate, principal_rupees=principal,
              days_outstanding=days)


def total(rupees):
    return NS(total_paise=int(rupees * 100))


def row(name="Davangere Maize Merchants", price=2150.0, qty=20.0, delay=0, bank=0, trader=0, truck=0, in_hand=None,
        below=False, left=0, cash=None, net=2100.0):
    r = {"buyer_name": name, "price_per_qtl": price, "quantity_qtl": qty, "payment_delay_days": delay,
         "net_per_qtl": net, "below_reserve": below}
    if bank:
        r["to_bank_paise"] = bank * 100
    if trader:
        r["to_trader_paise"] = trader * 100
    if truck:
        r["truck_paise"] = truck * 100
    if in_hand is not None:
        r["in_hand_paise"] = in_hand * 100
    if left:
        r["dues_left_paise"] = left * 100
    if cash is not None:
        r["cash_paise"] = cash * 100
    return r


STORE_REC = {"action": "store", "horizon_days": 60, "low": 2310.0}
MID_REC = {"action": "sell_now", "mid": 2300.0, "best_now_per_qtl": 2100.0}
FLAT_REC = {"action": "sell_now", "mid": 2120.0, "best_now_per_qtl": 2100.0}

# (case name, function name, positional args, keyword args)
CASES: list[tuple[str, str, tuple, dict]] = [
    ("ask_consent/plain", "ask_consent", (lot(), None, None), {}),
    ("ask_consent/moisture_quote_claim", "ask_consent",
     (lot(14.5, 1900.0), dues(source="trader_claim", agreed=18000.0), total(18000)), {}),
    ("ask_consent/agreed", "ask_consent", (lot(quote=2000.0), dues(agreed=16400.0), total(16400)), {}),
    ("ask_consent/rate_said", "ask_consent", (lot(13.0), dues(rate=0.30), total(16500)), {}),
    ("ask_consent/rate_default", "ask_consent", (lot(), dues(rate=None, days=95), total(16140)), {}),
    ("ask_consent/onion_bags", "ask_consent", (lot(crop="onion", qty=7.5), None, None), {}),
    ("ask_consent/unknown_crop", "ask_consent", (lot(crop="cotton"), None, None), {}),
    ("ask_tell_trader", "ask_tell_trader", ("Manjunath",), {}),
    ("last_look_skipped", "last_look_skipped", ("Manjunath",), {}),
    ("trader_agreed", "trader_agreed", ("Manjunath", 16200.0), {}),
    ("dues_dispute", "dues_dispute", ("Manjunath", 16200.0, 19000.0), {}),
    ("dues_dispute_settled/his", "dues_dispute_settled", ("Manjunath", "his", 19000.0, 0.0), {}),
    ("dues_dispute_settled/mine", "dues_dispute_settled", ("Manjunath", "mine", 16200.0, 2800.0), {}),
    ("bids_open/1", "bids_open", (1,), {}),
    ("bids_open/9", "bids_open", (9,), {}),
    ("widened", "widened", (), {}),
    ("options/none", "options", ([], None, None), {}),
    ("options/one_full", "options",
     ([row(bank=5000, trader=16200, truck=1100, in_hand=20700, below=True, left=300, delay=1)], STORE_REC, None),
     {"reserve": 2200.0, "trader": "Manjunath"}),
    ("options/two_mid", "options",
     ([row(in_hand=43000, delay=3), row("KMF Cattle Feed Plant (Shikaripura)", 2100.0, cash=41000, delay=0)],
      MID_REC, None), {}),
    ("options/three_reserve_matched", "options",
     ([row("Manjunath (raised his price)", 2050.0, in_hand=40000, below=True),
       row("Sri Basaveshwara Traders", 2000.0, in_hand=39000, below=True, delay=2),
       row("Harihara Feed Mills", 1990.0, in_hand=38500, below=True, delay=7)], FLAT_REC, "Manjunath"),
     {"reserve": 2200.0}),
    ("options/three_no_rec", "options",
     ([row(in_hand=43000), row("Vijayanagara Grains", in_hand=42000), row("Malnad Agro Bulk", in_hand=41000),
       row("Shiva Agro Traders", in_hand=40000)], None, None), {"trader": "Manjunath"}),
    ("village_load/1", "village_load", (1, 350.0, "Davangere Maize Merchants"), {}),
    ("village_load/2", "village_load", (2, 620.0, "Harappanahalli Starch Works"), {}),
    ("quote_is_better", "quote_is_better", (2250.0,), {}),
    ("confirm_sale/trader", "confirm_sale",
     (row(bank=0, trader=16200, truck=1100, in_hand=25700, delay=2), "Manjunath", 20.0), {}),
    ("confirm_sale/plain", "confirm_sale", (row("Shivamogga Poultry Feeds", in_hand=43000), None, 20.0), {}),
    ("confirm_sale/bank", "confirm_sale", (row(bank=12000, in_hand=31000, delay=1), None, 20.0), {}),
    ("confirm_store/trader", "confirm_store", (30000.0, "Manjunath", 16200.0, 13800.0, 0.09), {}),
    ("confirm_store/no_trader", "confirm_store", (30000.0, None, 0.0, 30000.0, 0.12), {}),
    ("sale_agreed/today", "sale_agreed", ("Davangere Maize Merchants", 0), {}),
    ("sale_agreed/1", "sale_agreed", ("Davangere Maize Merchants", 1), {}),
    ("sale_agreed/3", "sale_agreed", ("Honnali Commission Mandi", 3), {}),
    ("funds_in", "funds_in", ("Davangere Maize Merchants",), {}),
    ("buyer_did_not_pay", "buyer_did_not_pay", ("Davangere Maize Merchants",), {}),
    ("sale_cancelled", "sale_cancelled", ("Tungabhadra Raitha FPO",), {}),
    ("payout_held", "payout_held", (), {}),
    ("buyer_backed_out", "buyer_backed_out", ("Harihara Onion and Potato Traders",), {}),
    ("offers_expired", "offers_expired", (), {}),
    ("truck_booked/plain", "truck_booked", ("7 t LCV", 0), {}),
    ("truck_booked/morning_1", "truck_booked", ("7 t LCV", 1, datetime(2026, 12, 9, 9, 5)), {}),
    ("truck_booked/afternoon_2", "truck_booked", ("10 t truck", 2, datetime(2026, 12, 9, 13, 30)), {}),
    ("truck_booked/evening", "truck_booked", ("buyer's own truck", 0, datetime(2026, 12, 9, 18, 0)), {}),
    ("truck_booked/night", "truck_booked", ("7 t LCV", 0, datetime(2026, 12, 9, 0, 15)), {}),
    ("truck_booked/late_night", "truck_booked", ("7 t LCV", 3, datetime(2026, 12, 9, 22, 40)), {}),
    ("truck_rebooked", "truck_rebooked", (), {}),
    ("payment_chased/1", "payment_chased", (1, 24), {}),
    ("payment_chased/2", "payment_chased", (2,), {}),
    ("settlement_slip/plain", "settlement_slip", (43000.0, None, 0.0, 0.0, 43000.0), {}),
    ("settlement_slip/everything", "settlement_slip", (41000.0, "Manjunath", 16200.0, 1100.0, 23700.0),
     {"dues_total": 16500.0, "still_owed": 300.0, "weighed_qtl": 19.4, "declared_qtl": 20.0, "moisture_pct": 15.5,
      "moisture_cut_pct": 0.015, "told_in_hand": 25700.0, "disputed": 2800.0, "claim": True, "payee": "Basavaraj"}),
    ("settlement_slip/trader_full", "settlement_slip", (43000.0, "Manjunath", 16200.0, 1100.0, 25700.0),
     {"weighed_qtl": 20.0, "declared_qtl": 20.0, "told_in_hand": 25700.0}),
    ("settlement_slip/loan", "settlement_slip", (46000.0, None, 30500.0, 1200.0, 12000.0),
     {"loan": True, "trader_after_loan": "Manjunath", "trader_after_loan_paid": 2300.0,
      "trader_after_loan_owed": 500.0}),
    ("settlement_slip/loan_owed_only", "settlement_slip", (46000.0, None, 30500.0, 0.0, 15500.0),
     {"loan": True, "trader_after_loan": "Manjunath", "trader_after_loan_paid": 0.0, "trader_after_loan_owed": 800.0}),
    ("paid/plain", "paid", (43000.0,), {}),
    ("paid/full", "paid", (25700.0, "Manjunath", 16200.0, {"acknowledged": True, "kind": "full"}), {}),
    ("paid/part", "paid", (25700.0, "Manjunath", 16200.0, {"acknowledged": True, "kind": "part"}), {}),
    ("paid/none", "paid", (25700.0, "Manjunath", 16200.0, {"acknowledged": False, "utr": "UTR8812345"}), {}),
    ("loan_slip/owed", "loan_slip", (30000.0, "Manjunath", 30000.0, 0.0, "EWR-77"), {"still_owed": 2000.0}),
    ("loan_slip/trader", "loan_slip", (30000.0, "Manjunath", 16200.0, 13800.0, "EWR-77"), {}),
    ("loan_slip/plain", "loan_slip", (30000.0, None, 0.0, 30000.0, "EWR-77"), {}),
    ("stored/owed", "stored", (2000.0,), {}),
    ("stored/clear", "stored", (), {}),
    ("loan_rejected", "loan_rejected", (), {}),
    ("stopped", "stopped", ("every bidder backed out",), {}),
    ("need_approval", "need_approval", ("release payout",), {}),
    ("dues_not_covered", "dues_not_covered", ("Manjunath", 52000.0, 9000.0), {}),
    ("dues_not_covered/bank", "dues_not_covered", ("the bank", 52000.0, 9000.0), {}),
    # weigh first (20 Dec 2026): added after the language layer, written into messages_kn.json as new entries only
    ("harvest_scheduled/hours", "harvest_scheduled", ("Ravi Feeds", 2350.0, 117500.0, 2880.0), {}),
    ("harvest_scheduled/minutes", "harvest_scheduled", ("Ravi Feeds", 2350.0, 117500.0, 10.0), {}),
    ("buyer_here", "buyer_here", ("Ravi Feeds",), {}),
    ("buyer_no_show", "buyer_no_show", ("Ravi Feeds",), {}),
    ("slip_ready", "slip_ready", (), {}),
    ("weight_mismatch", "weight_mismatch", (48.62, 48.26), {}),
    ("weight_agreed", "weight_agreed", (48.62, 114257.0, "Ravi Feeds"), {}),
    ("truck_leaves", "truck_leaves", (), {}),
]
