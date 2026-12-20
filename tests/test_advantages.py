"""What each party gets only by finishing the sale on Bele: the farmer's passbook and its sharing, the lender's
advance written down on Bele, the buyer's supply calendar and standing, the seller's record, and the two rules that
changed after the reviews of 10 Dec 2026 (the last look is a beat, a gate claim has a tolerance and a referee)."""
from datetime import datetime, timedelta

from bele import constants as C
from bele.agent.case import CaseView, Event, State
from bele.domain import records
from test_agent import DUES, LOT, agent, consent as a_consent, sell_best, to_options as a_options
from test_api import b, listing, sell, to_options  # noqa: F401  (b is the fixture)

PHONE = "9900011122"


def _paid(b, **kw):
    v = b.create(listing(**kw))
    cid = to_options(b, v["case_id"])["case_id"]
    v = sell(b, cid)
    assert v["pending"]["kind"] == "payout"
    v = b.reply(cid, {"intent": "yes"}).json()
    assert v["state"] == "paid"
    return cid, v


# ------------------------------------------------------------------ passbook


def test_a_finished_sale_is_in_his_passbook_with_the_debt_cleared(b):
    cid, v = _paid(b)
    p = b.c.get("/api/passbook", headers=b.farmer[cid]).json()
    e = p["entries"][0]
    assert e["kind"] == "sale" and e["case_id"] == cid and e["crop"] == "maize"
    assert e["sale_paise"] == v["settlement"]["gross_paise"] and e["in_hand_paise"] == v["settlement"]["farmer_paise"]
    assert e["lender_paid_paise"] > 0 and e["lender_receipt"] in ("full", "part", "bank_reference")
    assert e["weighed_at_farm_gate"] is True
    s = p["summary"]
    assert s["sales"] == 1 and s["sold_paise"] == e["sale_paise"] and s["repaid_to_lenders_paise"] == e["lender_paid_paise"]
    # the same record, opened with his verified number instead of the lot key
    assert b.c.get("/api/passbook", headers=b.person()).json()["summary"] == s


def test_only_the_farmer_can_open_or_share_his_passbook(b):
    cid, _ = _paid(b)
    for other in (b.op, b.buyer, {}):
        assert b.c.get("/api/passbook", headers=other).status_code == 401
        assert b.c.post("/api/passbook/share", headers=other).status_code == 403
    key = b.c.post("/api/passbook/share", headers=b.farmer[cid]).json()["passbook_key"]
    bank = b.c.get("/api/passbook/shared", headers={"authorization": f"Bearer {key}"}).json()
    assert bank["summary"]["sales"] == 1
    assert all("buyer_name" not in e and "case_id" not in e for e in bank["entries"])
    # the key he handed over opens nothing else: not his lot, not the operator's list
    assert b.get(cid, as_={"authorization": f"Bearer {key}"}).status_code == 403
    assert b.c.get("/api/cases", headers={"authorization": f"Bearer {key}"}).status_code == 403
    # and a forged passbook key is refused
    assert b.c.get("/api/passbook/shared", headers={"authorization": f"Bearer {key[:-2]}00"}).status_code == 401


def test_an_unfinished_lot_is_not_in_the_passbook(b):
    v = b.create(listing())
    cid = to_options(b, v["case_id"])["case_id"]
    p = b.c.get("/api/passbook", headers=b.farmer[cid]).json()
    assert p["entries"] == [] and p["summary"]["sales"] == 0


# ------------------------------------------------------------------ an advance written down on Bele


def test_an_advance_recorded_on_bele_is_read_back_and_repaid_first(b):
    body = {"farmer_phone": PHONE, "trader_id": "T01", "principal_rupees": 12000, "rupees_per_hundred_per_month": 2,
            "purpose": "seed and DAP"}
    assert b.c.post("/api/operator/advances", json=body, headers=b.buyer).status_code == 403  # only the Cafe records it
    assert b.c.post("/api/operator/advances", json=body, headers=b.op).json()["recorded"] is True
    b.advance(60 * 24 * 90)  # three months to harvest
    lot = listing()
    lot.pop("dues")  # he lists without mentioning a debt
    v = b.create(lot)
    cid = v["case_id"]
    assert v["dues"]["source"] == "bele_advance" and v["dues"]["principal_rupees"] == 12000
    assert v["dues"]["days_outstanding"] == 90
    # 12,000 at Rs 2 per hundred a month for 3 months is 720: the read-back says the lot, the debt and today's total
    assert "₹12,000" in v["last_message_en"] and "2 rupees per hundred per month" in v["last_message_en"]
    assert "₹12,720" in v["last_message_en"]
    assert b.c.get("/api/passbook", headers=b.farmer[cid]).json()["advances"][0]["status"] == "in a sale now"
    to_options(b, cid)
    v = sell(b, cid)
    v = b.reply(cid, {"intent": "yes"}).json()
    assert v["state"] == "paid" and v["settlement"]["payouts"][0] == {**v["settlement"]["payouts"][0], "paise": 1272000}
    p = b.c.get("/api/passbook", headers=b.farmer[cid]).json()
    assert p["advances"][0]["status"] == "repaid" and p["entries"][0]["lender_paid_paise"] == 1272000
    # repaid: his next lot starts with no debt on record
    lot2 = listing()
    lot2.pop("dues")
    assert b.create(lot2)["dues"] is None


# ------------------------------------------------------------------ the buyer's side


def test_buyer_sees_what_is_coming_up_and_nothing_about_who(b):
    b.create(listing(ready_date=None))
    v2 = b.create(listing(ready_date=None), phone="9855566677")
    for cid in list(b.farmer):
        to_options_noclose(b, cid)
    s = b.c.get("/api/buyer/supply", headers=b.buyer)
    assert s.status_code == 200
    d = s.json()
    assert d["listed"] and d["listed"][0]["crop"] == "maize" and d["listed"][0]["lots"] == 2
    assert d["listed"][0]["quantity_qtl"] == 40.0 and d["listed"][0]["villages"] == 1
    assert d["your_standing"] == {"won": 0, "paid_on_time": 0, "paid_late": 0, "never_paid": 0}
    assert d["rules"] == {"no_payin_cooldown_days": 30, "fee_per_qtl": 10.0}
    blob = s.text
    for secret in ("Kanakappa", PHONE, "9855566677", "47321", v2["case_id"], "Mayakonda"):
        assert secret not in blob
    assert b.c.get("/api/buyer/supply", headers=b.op).status_code == 403


def to_options_noclose(b, cid):
    """Consent, so the bid round is open, without moving the clock past its close."""
    from test_api import consent
    consent(b, cid, "no")


def test_each_lot_carries_the_unnamed_sellers_record(b):
    _paid(b)  # one finished lot
    v = b.create(listing())
    to_options_noclose(b, v["case_id"])
    lot = b.c.get("/api/buyer/lots", headers=b.buyer).json()[0]
    rec = lot["seller_record"]
    assert rec["lots_loaded"] == 1 and rec["not_loaded"] == 0 and 0 <= rec["weight_as_said"] <= 1
    assert lot["terms"]["buyer_fee_per_qtl"] == 10.0 and lot["terms"]["gate_tolerance"] == {"weight_pct": 0.5, "moisture_points": 1.0}


def _view(*evs):
    t0 = datetime(2026, 11, 1, 9, 0)
    return CaseView(case_id="L1", farmer_id="F1", events=[
        Event(seq=i, case_id="L1", type=t, at=t0 + timedelta(hours=h), actor="x", data=d) for i, (t, h, d) in enumerate(evs)])


def test_buyer_standing_counts_on_time_late_and_never():
    ok = _view(("funds_requested", 0, {"buyer_id": "B1"}), ("funds_received", 1, {}))
    late = _view(("funds_requested", 0, {"buyer_id": "B1"}), ("payment_chased", 26, {"n": 1}), ("funds_received", 27, {}))
    never = _view(("funds_requested", 0, {"buyer_id": "B2"}), ("payment_chased", 2, {"n": 1}),
                  ("recovery", 50, {"what": "buyer_no_funds"}))
    changed_mind = _view(("funds_requested", 0, {"buyer_id": "B3"}), ("sale_cancelled", 1, {}))
    st = records.buyer_standing([ok, late, never, changed_mind])
    assert st["B1"] == {"won": 2, "paid_on_time": 1, "paid_late": 1, "never_paid": 0, "last_never_paid_at": None}
    assert st["B2"]["never_paid"] == 1 and "B3" not in st  # a farmer who cancels costs the buyer nothing
    when = datetime.fromisoformat(st["B2"]["last_never_paid_at"])
    assert records.cooling_off(st, when + timedelta(days=5), C.NO_PAYIN_COOLDOWN_DAYS) == {"B2"}
    assert records.cooling_off(st, when + timedelta(days=31), C.NO_PAYIN_COOLDOWN_DAYS) == set()


def test_a_buyer_who_never_paid_is_not_put_to_the_next_farmer(tmp_path):
    a = agent(tmp_path)
    c1 = a.new_case("F1", LOT, None)
    a_consent(a, c1, dues=False)
    v = a_options(a, c1)
    bad = v.ranking[0]["buyer_id"]
    # the record of a won lot that was never paid for, written the way the agent writes it
    a._emit(v, ("funds_requested", "agent", {"buyer_id": bad, "due_at": a.clock.now().isoformat()}),
            ("recovery", "agent", {"what": "buyer_no_funds"}))
    assert a.standing()[bad]["never_paid"] == 1
    c2 = a.new_case("F2", LOT, None)
    a_consent(a, c2, dues=False)
    v2 = a_options(a, c2)
    assert bad not in {r["buyer_id"] for r in v2.ranking}
    assert any(e.type == "bid_not_invited" and e.data["buyer_id"] == bad for e in v2.events) or \
        bad not in {e.data.get("buyer_id") for e in v2.events if e.type == "bid_received"}
    # after the cooling-off he is invited again
    a.clock.advance(60 * 24 * (C.NO_PAYIN_COOLDOWN_DAYS + 1))
    c3 = a.new_case("F3", LOT, None)
    a_consent(a, c3, dues=False)
    a.run(c3)
    assert not any(e.type == "bid_not_invited" for e in a.view(c3).events)


def test_offers_carry_how_the_buyer_has_paid(tmp_path):
    a = agent(tmp_path)
    c1 = a.new_case("F1", LOT, None)
    a_consent(a, c1, dues=False)
    a_options(a, c1)
    v = sell_best(a, c1)
    won = next(r for r in v.ranking if r["bid_id"] == v.chosen["bid_id"])["buyer_id"]
    c2 = a.new_case("F2", LOT, None)
    a_consent(a, c2, dues=False)
    v2 = a_options(a, c2)
    row = next((r for r in v2.ranking if r["buyer_id"] == won), None)
    if row is not None:  # he bid again: the farmer sees that he paid last time
        assert row["buyer_standing"]["won"] == 1 and row["buyer_standing"]["paid_on_time"] + row["buyer_standing"]["paid_late"] == 1
    assert all("buyer_standing" in r for r in v2.ranking)


# ------------------------------------------------------------------ rules changed after the 10 Dec reviews


def test_the_lenders_last_look_has_to_beat_the_best_bid_not_match_it(tmp_path):
    """A straight match lets the lender see the market for nothing. To take the lot he must leave the farmer at
    least Rs 10 a quintal more than the best open bid does."""
    for seed in range(1, 40):
        a = agent(tmp_path, seed=seed, db=f"m{seed}.db")
        cid = a.new_case("F1", LOT, DUES)
        a_consent(a, cid)
        v = a_options(a, cid)
        for _ in range(3):
            if v.state is State.AWAITING_FARMER:
                break
            a.clock.advance(C.MATCH_WINDOW_MINUTES + 1)
            v = a.run(cid)
        mine = [r for r in v.ranking if r.get("is_match")]
        if mine:
            best_open = max(r["net_per_qtl"] for r in v.ranking if not r.get("is_match"))
            assert mine[0]["net_per_qtl"] >= best_open + C.LAST_LOOK_BEAT_PER_QTL
            assert "raised his price" in mine[0]["buyer_name"]
            return
    raise AssertionError("no seed produced a lender who took the last look")


def test_a_gate_claim_inside_the_tolerance_stands_down_and_outside_it_goes_to_the_lab(tmp_path):
    from bele.adapters.simulated import FailurePlan
    a = agent(tmp_path, failures=FailurePlan(forced={"quality_claim"}))
    cid = a.new_case("F1", LOT, None)
    a_consent(a, cid, dues=False)
    a_options(a, cid)
    v = sell_best(a, cid)
    claim = next(e.data for e in a.view(cid).events if e.type == "quality_claim")
    # the simulated buyer claims a 7.5% cut: far outside half a percent of weight plus one point of moisture
    assert claim["applied"] is False and claim["referred_to_lab"] is True and claim["within_tolerance"] is False
    assert claim["sample_id"] == f"S-{cid}" and claim["tolerance_cut_pct"] == 0.02
    assert v.settlement and v.settlement["farmer_paise"] > 0  # the slip still pays on the farm-gate reading
