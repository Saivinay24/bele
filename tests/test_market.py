"""The buyer's market screens (PLAN_FINAL_BUILD 4.1): lots near him by distance, where he could sell one, and the village
told only to the buyer the farmer chose. Read-only, real prices from the committed snapshot, every figure an estimate
that says so. Fixed ranges and voice off, so no model or network is touched."""
from __future__ import annotations

import json
import re
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

from bele import constants as C
from bele.adapters.simulated import PriceBook
from bele.api.app import create_app
from bele.domain.ranking import transport_per_qtl
from bele.geo import MANDIS, farm_to_mandi_km
from bele.market import ROOT, YARD_COORDS, build_snapshot, dumps, farm_to_market_km, load_snapshot, mandi_to_market_km, \
    snapshot_path
from bele.wiring import DEMO_PRICES
from test_api import CANARY_DUES, CANARY_NAME, CANARY_PHONE, FLAT
from test_roles import FARMER_CANARY, H, Stage

VILLAGE_CANARY = "Kurubarahalli-Canary-Village"
QUOTE_CANARY = 1618.37  # what his lender quoted him: never shown to a buyer
RIVAL_PRICE = 2101.5  # another buyer's bid: never shown to a buyer


@pytest.fixture()
def st(tmp_path):
    app = create_app(f"sqlite:///{tmp_path / 'market.db'}", price_book=PriceBook(DEMO_PRICES, {"maize": "test"}),
                     ranges=FLAT, voice_enabled=False, demo=True)
    with TestClient(app) as c:
        yield Stage(c)


def lot(st: Stage, phone: str, mandi="Davangere", crop="maize", qty=20.0, cluster="Mayakonda", share=True, dues=False,
        **extra) -> str:
    body = {"lot": {"crop": crop, "quantity_qtl": qty, "home_mandi": mandi, "village_cluster": cluster, **extra}}
    if dues:
        body["dues"] = {"trader_id": "T01", "trader_name": CANARY_NAME, "principal_rupees": CANARY_DUES,
                        "rate_pa": 0.24, "days_outstanding": 120}
    r = st.c.post("/api/cases", json=body, headers=st.person(phone))
    r.raise_for_status()
    cid = r.json()["case_id"]
    st.farmer[cid] = H(r.json()["farmer_key"])
    if share:
        v = st.reply(cid, {"intent": "yes"})
        if v["pending"] and v["pending"]["kind"] == "tell_trader":
            st.reply(cid, {"intent": "no"})
    return cid


def buyer(st: Stage, name: str, mandi: str, **kw) -> dict:
    r = st.c.post("/api/operator/buyers", json={"name": name, "mandi": mandi, **kw}, headers=st.op)
    r.raise_for_status()
    return H(r.json()["buyer_key"])


def nearby(st: Stage, who) -> dict:
    r = st.c.get("/api/buyer/nearby", headers=who)
    assert r.status_code == 200, r.text
    return r.json()


def wts(st: Stage, who, cid: str, price=None, **truck):
    params = {"lot_id": st.app.state.keys.public_lot_id(cid), **truck}
    if price is not None:
        params["price_per_qtl"] = price
    return st.c.get("/api/buyer/where-to-sell", params=params, headers=who)


def pid(st, cid):
    return st.app.state.keys.public_lot_id(cid)


def event_count(st: Stage) -> int:
    return sum(len(st.agent.view(cid).events) for cid, _f, _at in st.agent.store.list_cases())


# ---------------------------------------------------------------- nearby

def test_nearby_is_nearest_first_from_each_buyers_own_mandi(st):
    shimoga = buyer(st, "Malnad Traders", "Shimoga")
    a = lot(st, "9811111111", "Davangere")
    b = lot(st, "9822222222", "Honnali")
    c = lot(st, "9833333333", "H.B. Halli")
    for who, base in ((st.buyer, "Davangere"), (shimoga, "Shimoga")):
        out = nearby(st, who)
        assert out["of"] == base and isinstance(out["snapshot_note"], str) and "estimate" in out["snapshot_note"]
        rows = out["lots"]
        assert [r["distance_km"] for r in rows] == sorted(r["distance_km"] for r in rows)
        for r in rows:
            home = r["area"].removeprefix("near ")
            assert r["distance_km"] == round(farm_to_mandi_km(home, base), 1)
            assert r["freight_per_qtl_to_you"] == round(transport_per_qtl(r["distance_km"], r["quantity_qtl"]), 2)
        assert {r["lot_id"] for r in rows} == {pid(st, x) for x in (a, b, c)}
    assert nearby(st, st.buyer)["lots"][0]["lot_id"] == pid(st, a)  # his own yard's lot first
    assert nearby(st, shimoga)["lots"][0]["lot_id"] == pid(st, b)  # Honnali is nearer Shimoga than Davangere is
    assert nearby(st, shimoga)["lots"][-1]["lot_id"] == pid(st, c)


def test_same_distance_is_ordered_by_harvest_date(st):
    late = lot(st, "9811111111", ready_date="2027-02-01")
    undated = lot(st, "9822222222")
    early = lot(st, "9833333333", ready_date="2027-01-05")
    assert [r["lot_id"] for r in nearby(st, st.buyer)["lots"]] == [pid(st, x) for x in (early, late, undated)]


def test_any_crop_shows_with_whether_he_buys_it(st):
    store = buyer(st, "Fresh Shelf Stores", "Davangere", kind="retailer")
    m = lot(st, "9811111111", crop="maize")
    o = lot(st, "9822222222", crop="onion")
    rows = {r["lot_id"]: r for r in nearby(st, store)["lots"]}
    assert rows[pid(st, m)]["you_buy_this_crop"] is False and rows[pid(st, o)]["you_buy_this_crop"] is True
    rows = {r["lot_id"]: r for r in nearby(st, st.buyer)["lots"]}  # a trader buys every crop
    assert rows[pid(st, m)]["you_buy_this_crop"] is True and rows[pid(st, o)]["you_buy_this_crop"] is True


def test_a_lot_not_yet_shared_never_shows(st):
    draft = lot(st, "9811111111", share=False)  # listed, no yes to sharing yet
    asking = lot(st, "9822222222", dues=True, share=False)
    st.reply(asking, {"intent": "yes"})  # yes to sharing taken, but the lender question is pending: not out yet
    assert st.view(asking).state.value == "ask_trader"
    assert nearby(st, st.buyer)["lots"] == []
    for cid in (draft, asking):
        assert wts(st, st.buyer, cid).status_code == 404
    st.reply(asking, {"intent": "no"})
    assert [r["lot_id"] for r in nearby(st, st.buyer)["lots"]] == [pid(st, asking)]


def test_state_bid_flag_and_a_sold_lot_leaves(st):
    cid = lot(st, "9811111111")
    r = nearby(st, st.buyer)["lots"][0]
    assert r["state"] == "open_for_bids" and r["bids_close_at"] and r["your_bid"] is False
    st.bid(cid)
    assert nearby(st, st.buyer)["lots"][0]["your_bid"] is True
    st.advance(400)
    if st.view(cid).state.value == "bidding":
        st.advance(400)
    r = nearby(st, st.buyer)["lots"][0]
    assert r["state"] == "coming_up" and r["bids_close_at"] is None and r["your_bid"] is True
    st.choose(cid, st.options(cid))  # the farmer confirms the demo buyer's bid: sold
    assert nearby(st, st.buyer)["lots"] == []
    assert wts(st, st.buyer, cid).status_code == 404


def test_nearby_carries_today_by_the_servers_clock(st):
    """The stage demo advances the server's clock; "in N days" must be counted from the server's today, not the
    browser's. Three days skipped: a harvest two days after the first today reads one day in the past."""
    start = st.app.state.clock.now().date()
    lot(st, "9811111111", ready_date=(start + timedelta(days=2)).isoformat())
    assert nearby(st, st.buyer)["today"] == start.isoformat()
    st.advance(3 * 24 * 60)
    out = nearby(st, st.buyer)
    assert out["today"] == (start + timedelta(days=3)).isoformat() == st.c.get("/api/health").json()["now"][:10]
    r = out["lots"][0]  # unsold: the round closed and the farmer is deciding
    assert (date.fromisoformat(r["harvest_date"]) - date.fromisoformat(out["today"])).days == -1


def test_won_rows_carry_today_by_the_servers_clock(st):
    cid = lot(st, "9811111111")
    st.bid(cid)
    st.advance(400)
    if st.view(cid).state.value == "bidding":
        st.advance(400)
    st.choose(cid, st.options(cid))
    st.advance(2 * 24 * 60)
    w = st.c.get("/api/buyer/won", headers=st.buyer).json()
    assert w and all(r["today"] == st.app.state.clock.now().date().isoformat() for r in w)


def test_acres_and_harvest_date_pass_through(st):
    cid = lot(st, "9811111111", acres=2.5, ready_date="2027-01-10")
    plain = lot(st, "9822222222")
    rows = {r["lot_id"]: r for r in nearby(st, st.buyer)["lots"]}
    assert rows[pid(st, cid)]["acres"] == 2.5 and rows[pid(st, cid)]["harvest_date"] == "2027-01-10"
    assert rows[pid(st, plain)]["acres"] is None and rows[pid(st, plain)]["harvest_date"] is None
    assert st.c.get(f"/api/cases/{cid}", headers=st.farmer[cid]).json()["lot"]["acres"] == 2.5
    assert st.c.get(f"/api/cases/{plain}", headers=st.farmer[plain]).json()["lot"]["acres"] is None
    assert st.view(cid).lot.acres == 2.5
    for bad in (0, -1, 500.5):
        r = st.c.post("/api/cases", headers=st.person("9833333333"),
                      json={"lot": {"crop": "maize", "quantity_qtl": 20, "home_mandi": "Davangere",
                                    "village_cluster": "Mayakonda", "acres": bad}})
        assert r.status_code == 422, bad


def test_nearby_and_where_to_sell_never_show_who_or_what_is_owed(st):
    rival = buyer(st, "Rival Traders", "Davangere")
    body = {"lot": {"crop": "maize", "quantity_qtl": 20, "home_mandi": "Davangere", "village_cluster": VILLAGE_CANARY,
                    "trader_quote_per_qtl": QUOTE_CANARY},
            "dues": {"trader_id": "T01", "trader_name": CANARY_NAME, "principal_rupees": CANARY_DUES, "rate_pa": 0.24,
                     "days_outstanding": 120}}
    r = st.c.post("/api/cases", json=body, headers=st.person(CANARY_PHONE, FARMER_CANARY))
    r.raise_for_status()
    cid = r.json()["case_id"]
    st.farmer[cid] = H(r.json()["farmer_key"])
    st.reply(cid, {"intent": "yes"})
    st.reply(cid, {"intent": "no"})
    st.bid(cid, buyer=rival, price=RIVAL_PRICE)
    texts = [st.c.get("/api/buyer/nearby", headers=st.buyer).text,
             wts(st, st.buyer, cid).text, wts(st, st.buyer, cid, price=1500).text]
    st.advance(400)
    texts += [st.c.get("/api/buyer/nearby", headers=st.buyer).text, wts(st, st.buyer, cid, price=1500).text]
    v = st.view(cid)
    assert json.loads(texts[0])["lots"][0]["lot_id"] == pid(st, cid)
    for t in texts:
        for word in (VILLAGE_CANARY, FARMER_CANARY, CANARY_PHONE, CANARY_NAME, str(CANARY_DUES), str(QUOTE_CANARY),
                     str(RIVAL_PRICE), cid, v.farmer_id, "T01", "Rival", "farmer_id", "dues", "case_id"):
            assert word not in t, word


# ---------------------------------------------------------------- where to sell

def test_every_price_is_the_snapshots_and_freight_is_the_ranking_models(st):
    cid = lot(st, "9811111111", "Honnali", qty=35)
    snap = load_snapshot("maize")
    by = {m["market"]: m for m in snap["markets"]}
    out = wts(st, st.buyer, cid, price=1450).json()
    assert out["lot"] == {"crop": "maize", "quantity_qtl": 35, "area": "near Honnali"}
    assert out["your_price_per_qtl"] == 1450
    assert out["snapshot"]["week_of"] == snap["week_of"] == "2017-06-25"
    assert out["snapshot"]["source"] == "Agmarknet modal price, public mirror" and out["snapshot"]["real"] is True
    assert out["freight_note"] == "truck hire only; tolls and loading not included; an estimate from Bele's truck cost model"
    assert {m["market"] for m in out["markets"]} == set(by)
    for m in out["markets"]:
        s = by[m["market"]]
        assert m["estimate"] is True and m["big"] is s["big"]
        assert m["modal_price_per_qtl"] == s["modal_price_per_qtl"] and m["price_week_of"] == s["price_week_of"]
        assert m["distance_km"] == round(farm_to_market_km("Honnali", m["market"]), 1)
        if m["market"] in MANDIS:  # a cluster yard: the same distance a bid to that mandi is ranked on
            assert m["distance_km"] == round(farm_to_mandi_km("Honnali", m["market"]), 1)
        assert m["freight_per_qtl"] == round(transport_per_qtl(m["distance_km"], 35), 2)
        # the margin, to the paisa per quintal and to the rupee for the lot
        assert m["net_at_market_per_qtl"] == round(m["modal_price_per_qtl"] - m["freight_per_qtl"], 2)
        assert m["est_margin_per_qtl"] == round(m["net_at_market_per_qtl"] - 1450, 2)
        assert m["est_margin_lot"] == round(m["est_margin_per_qtl"] * 35)
    # one worked row by hand: Honnali's own yard, 15 km farm leg, 35 qtl in one truck at the Rs 1,500 minimum fare
    h = next(m for m in out["markets"] if m["market"] == "Honnali")
    assert h["distance_km"] == 15.0 and h["freight_per_qtl"] == round(1500 / 35, 2) == 42.86
    assert h["net_at_market_per_qtl"] == round(1570.0 - 42.86, 2) == 1527.14
    assert h["est_margin_per_qtl"] == 77.14 and h["est_margin_lot"] == 2700
    # no price passed: no margin, everything else the same
    out2 = wts(st, st.buyer, cid).json()
    assert out2["your_price_per_qtl"] is None
    assert all(m["est_margin_per_qtl"] is None and m["est_margin_lot"] is None for m in out2["markets"])
    assert [m["net_at_market_per_qtl"] for m in out2["markets"]] == [m["net_at_market_per_qtl"] for m in out["markets"]]


def test_the_two_truck_bases_to_the_rupee(st):
    """A delivered bid ("Bele arranges the truck") is priced at his delivery mandi and the farm leg is paid out of the
    sale; only his own vehicle carries the farm leg. The sample: Rs 1,590 delivered at Davangere, Davangere yard at
    Rs 1,596.33, is about +Rs 6 a quintal, not the -Rs 69 the farm-gate basis gives."""
    cid = lot(st, "9811111111", "Davangere", qty=20)
    own = wts(st, st.buyer, cid, price=1590, pickup_by_buyer="true").json()
    dlv = wts(st, st.buyer, cid, price=1590, pickup_by_buyer="false", delivery_mandi="Davangere").json()
    assert own["basis"] == "farm_gate_own_vehicle" and own["delivery_mandi"] is None
    assert dlv["basis"] == "delivered_at_Davangere" and dlv["delivery_mandi"] == "Davangere"
    assert "own vehicle" in own["basis_note"] and "delivered at Davangere" in dlv["basis_note"]
    o = {m["market"]: m for m in own["markets"]}
    d = {m["market"]: m for m in dlv["markets"]}
    # Davangere: own vehicle, 15 km farm leg at the Rs 1,500 minimum fare for 20 qtl; delivered, nothing to haul
    assert (o["Davangere"]["distance_km"], o["Davangere"]["freight_per_qtl"]) == (15.0, 75.0)
    assert (o["Davangere"]["est_margin_per_qtl"], o["Davangere"]["est_margin_lot"]) == (-68.67, -1373)
    assert (d["Davangere"]["distance_km"], d["Davangere"]["freight_per_qtl"]) == (0.0, 0.0)
    assert (d["Davangere"]["est_margin_per_qtl"], d["Davangere"]["est_margin_lot"]) == (6.33, 127)
    # Honnali: own vehicle 65.4 km from the farm (15 + 50.4), delivered 50.4 km from Davangere; Rs 32 a km, 20 qtl
    assert (o["Honnali"]["distance_km"], o["Honnali"]["freight_per_qtl"]) == (65.4, 104.64)
    assert (o["Honnali"]["est_margin_per_qtl"], o["Honnali"]["est_margin_lot"]) == (-124.64, -2493)
    assert (d["Honnali"]["distance_km"], d["Honnali"]["freight_per_qtl"]) == (50.4, 80.64)
    assert (d["Honnali"]["est_margin_per_qtl"], d["Honnali"]["est_margin_lot"]) == (-100.64, -2013)
    for m in dlv["markets"]:
        assert m["estimate"] is True
        assert m["distance_km"] == round(mandi_to_market_km("Davangere", m["market"]), 1)
        if m["market"] != "Davangere":
            assert m["freight_per_qtl"] == round(transport_per_qtl(m["distance_km"], 20), 2)
    # a delivery at another mandi: zero freight there, and the distance is mandi to market (no farm leg)
    hb = {m["market"]: m for m in wts(st, st.buyer, cid, price=1590, pickup_by_buyer="false",
                                       delivery_mandi="Harihara").json()["markets"]}
    assert hb["Harihara"]["freight_per_qtl"] == 0.0 and hb["Harihara"]["distance_km"] == 0.0
    assert hb["Davangere"]["distance_km"] == round(mandi_to_market_km("Harihara", "Davangere"), 1)
    # delivered with no mandi named: his registered mandi (the demo buyer's is Davangere)
    assert wts(st, st.buyer, cid, pickup_by_buyer="false").json()["basis"] == "delivered_at_Davangere"
    # neither parameter: the response as it was, with the farm-gate basis said
    plain = wts(st, st.buyer, cid, price=1590).json()
    assert plain["basis"] == "farm_gate_own_vehicle" and plain["markets"] == own["markets"]


def test_a_delivery_mandi_outside_the_cluster_is_refused(st):
    cid = lot(st, "9811111111")
    for bad in ("Bangalore", "Nowhere", ""):
        r = wts(st, st.buyer, cid, pickup_by_buyer="false", delivery_mandi=bad)
        assert r.status_code == 422 and r.json()["error"]["code"] == "INVALID_INPUT", bad
    assert wts(st, st.buyer, cid, pickup_by_buyer="maybe").status_code == 422


def test_maize_has_both_cluster_and_big_yards(st):
    cid = lot(st, "9811111111")
    ms = {m["market"]: m for m in wts(st, st.buyer, cid).json()["markets"]}
    assert set(MANDIS) <= set(ms)  # every cluster yard
    assert {"Ranebennur", "Haveri", "Bangalore"} <= set(ms)  # yards beyond the cluster
    assert ms["Ranebennur"]["big"] is True and any(not m["big"] for m in ms.values())
    assert any(m["big"] and name not in MANDIS for name, m in ms.items())


@pytest.mark.parametrize("crop", ["onion", "tomato"])
def test_a_crop_with_no_market_data_gets_no_markets_and_no_illustrative_price(st, crop):
    cid = lot(st, "9811111111", crop=crop)
    out = wts(st, st.buyer, cid, price=900).json()
    assert out["markets"] == [] and out["snapshot"]["real"] is False and out["snapshot"]["note"]
    assert out["snapshot"]["week_of"] is None
    for p in DEMO_PRICES[crop].values():  # wiring.ILLUSTRATIVE_PRICES never appears as a market price
        assert f"{p:g}" not in json.dumps(out["markets"])


def test_where_to_sell_is_for_registered_buyers_only(st):
    cid = lot(st, "9811111111")
    tr = H(st.register("Third Truck Co", "Davangere")["transporter_key"])
    keys = st.app.state.keys
    for who, hdr, code in [("no key", {}, 401), ("farmer", st.farmer[cid], 403), ("transporter", tr, 403),
                           ("operator", st.op, 403), ("demo", st.demo, 403),
                           ("unregistered buyer", H(keys.issue("buyer", "WNOBODY1")), 403),
                           ("forged buyer", H("buyer.WDEMO001." + "0" * 32), 401)]:
        for url in ("/api/buyer/where-to-sell", "/api/buyer/nearby"):
            r = st.c.get(url, params={"lot_id": pid(st, cid)}, headers=hdr)
            assert r.status_code == code, (url, who, r.status_code)
            assert set(r.json()["error"]) >= {"code", "message"}


def test_a_lot_he_cannot_see_is_not_found(st):
    cid = lot(st, "9811111111")
    for lid in ("PNOSUCHLOT0", cid):  # a made-up id, and the case id itself
        r = st.c.get("/api/buyer/where-to-sell", params={"lot_id": lid}, headers=st.buyer)
        assert r.status_code == 404 and r.json()["error"]["code"] == "NOT_FOUND"
    assert st.c.get("/api/buyer/where-to-sell", headers=st.buyer).status_code == 422  # no lot id
    assert wts(st, st.buyer, cid, price=-5).status_code == 422


def test_where_to_sell_and_nearby_write_nothing(st):
    cid = lot(st, "9811111111")
    st.bid(cid)
    before = event_count(st)
    for _ in range(3):
        wts(st, st.buyer, cid, price=1500).raise_for_status()
        nearby(st, st.buyer)
    assert event_count(st) == before


# ---------------------------------------------------------------- the village, only to the buyer the farmer chose

def test_village_is_told_only_to_the_chosen_buyer_after_the_confirm(st):
    rival = buyer(st, "Rival Traders", "Davangere")
    cid = lot(st, "9811111111", cluster=VILLAGE_CANARY)
    st.bid(cid, buyer=rival, price=2101)
    st.bid(cid)
    st.advance(400)
    if st.view(cid).state.value == "bidding":
        st.advance(400)
    v = st.options(cid)
    n = next(o["n"] for o in v["pending"]["options"] if o["buyer_name"] == "Shiva Agro Traders")
    st.reply(cid, {"intent": "choose_option", "option": n})  # named, not yet confirmed
    for who in (st.buyer, rival):
        assert st.c.get("/api/buyer/won", headers=who).json() == []
        assert VILLAGE_CANARY not in st.c.get("/api/buyer/nearby", headers=who).text
    st.reply(cid, {"intent": "yes"})  # his confirm
    w = st.c.get("/api/buyer/won", headers=st.buyer).json()
    assert len(w) == 1 and w[0]["village_cluster"] == VILLAGE_CANARY
    assert w[0]["truck"] == "bele" and w[0]["delivery_mandi"] == "Davangere"  # his bid's own basis for where-to-sell
    assert VILLAGE_CANARY not in st.c.get("/api/buyer/won", headers=rival).text
    assert VILLAGE_CANARY not in st.c.get("/api/buyer/nearby", headers=rival).text


# ---------------------------------------------------------------- the stage control: lots at other villages

NEARBY_DEMO_NAMES = ("Manjappa", "Gangamma", "Ravikumar")


def test_demo_nearby_lots_show_the_ordering_and_never_the_farmers(st):
    r = st.c.post("/api/demo/nearby-lots", headers=st.demo)
    assert r.status_code == 200, r.text
    made = r.json()["cases"]
    assert len(made) == 3
    today = st.app.state.clock.now().date()
    res = st.c.get("/api/buyer/nearby", headers=st.buyer)
    rows = res.json()["lots"]
    assert [r["distance_km"] for r in rows] == sorted(r["distance_km"] for r in rows)
    got = [(r["crop"], r["quantity_qtl"], r["acres"], r["harvest_date"], r["area"]) for r in rows]
    assert got == [("tomato", 12, 1.0, today.isoformat(), "near Davangere"),
                   ("onion", 35, 4.0, (today + timedelta(days=3)).isoformat(), "near Harihara"),
                   ("maize", 60, 5.0, (today + timedelta(days=6)).isoformat(), "near Honnali")]
    assert rows[0]["distance_km"] == 15.0 and all(r["state"] == "open_for_bids" for r in rows)
    for word in NEARBY_DEMO_NAMES + ("demo-nearby", "Kondajji", "Kunkuva", "Hadadi", *made):
        assert word not in res.text, word
    # ordinary lots in the ordinary bid round: the simulated buyers bid on them
    st.advance(400)
    assert all(st.view(cid).bids for cid in made)
    # a second press adds nothing while those farmers still have a lot open
    assert st.c.post("/api/demo/nearby-lots", headers=st.demo).json()["cases"] == []
    # stage only: no demo key, or demo controls off, gets nothing
    assert st.c.post("/api/demo/nearby-lots", headers=st.buyer).status_code == 403


def test_demo_nearby_lots_are_off_without_the_demo_flag(tmp_path):
    app = create_app(f"sqlite:///{tmp_path / 'off.db'}", price_book=PriceBook(DEMO_PRICES, {"maize": "test"}),
                     ranges=FLAT, voice_enabled=False, demo=False)
    with TestClient(app) as c:
        assert c.post("/api/demo/nearby-lots").status_code == 404


def _sample_ranking(tmp_path, name: str, extras: str | None) -> tuple[str, list]:
    """The stage's sample lot (BELE_DEMO_IDS=694) to its offers, with the extra lots pressed before it, while its
    round is open, or not at all. Returns its case id and ranking (bid ids carry the case id)."""
    app = create_app(f"sqlite:///{tmp_path / name}", price_book=PriceBook(DEMO_PRICES, {"maize": "test"}),
                     ranges=FLAT, voice_enabled=False, demo=True)
    with TestClient(app) as c:
        st = Stage(c)
        if extras == "before":
            st.c.post("/api/demo/nearby-lots", headers=st.demo).raise_for_status()
        cid = st.list_lot()
        st.open_round(cid)
        if extras == "during":
            st.c.post("/api/demo/nearby-lots", headers=st.demo).raise_for_status()
        st.advance(400)
        if st.view(cid).state.value == "bidding":
            st.advance(400)
        v = st.view(cid)
        # the stage buyer's own bid id ends in a random part (place_bid's uuid): blanked; the simulated ones are seeded
        return cid, [{**{k: r.get(k) for k in ("buyer_id", "price_per_qtl", "quantity_qtl", "mandi",
                                               "pickup_by_buyer", "in_hand_paise", "net_per_qtl")},
                      "bid_id": re.sub(r"-w-[0-9a-f]{6}$", "-w-<random>", r["bid_id"])} for r in v.ranking]


def test_extra_demo_lots_leave_the_sample_lots_id_bids_and_ranking_alone(tmp_path, monkeypatch):
    monkeypatch.setenv("BELE_DEMO_IDS", "694")
    alone = _sample_ranking(tmp_path, "alone.db", None)
    assert alone[0] == "LB3F96A64" and alone[1]
    assert _sample_ranking(tmp_path, "before.db", "before") == alone
    assert _sample_ranking(tmp_path, "during.db", "during") == alone


# ---------------------------------------------------------------- the snapshot file

def test_committed_snapshot_is_valid():
    p = snapshot_path("maize")
    assert p.is_file() and "raw" not in p.parts  # data/raw is gitignored: the snapshot lives beside it
    snap = json.loads(p.read_text())
    assert snap["source"] == "Agmarknet modal price, public mirror" and snap["real"] is True and snap["crop"] == "maize"
    last = date.fromisoformat(snap["data_last_date"])
    assert date.fromisoformat(snap["week_of"]) == max(date.fromisoformat(m["price_week_of"]) for m in snap["markets"])
    names = [m["market"] for m in snap["markets"]]
    assert len(names) == len(set(names)) and set(MANDIS) <= set(names)
    for m in snap["markets"]:
        assert set(m) == {"market", "district", "group", "modal_price_per_qtl", "price_week_of", "last_report_date",
                          "arrivals_52w_t", "big", "lat", "lon"}
        assert m["modal_price_per_qtl"] > 0
        rep, wk = date.fromisoformat(m["last_report_date"]), date.fromisoformat(m["price_week_of"])
        assert last - timedelta(days=C.MARKET_WINDOW_DAYS) <= rep <= last
        assert wk.weekday() == 6 and 0 <= (wk - rep).days <= 6  # the Sunday that ends the week of his last report
        assert m["big"] is (m["arrivals_52w_t"] >= C.MARKET_BIG_MIN_ARRIVALS_T)
        assert (m["lat"], m["lon"]) == (MANDIS.get(m["market"]) or YARD_COORDS[m["market"]])
        assert all(round(x, 3) == x for x in (m["lat"], m["lon"]))
        assert m["group"] == ("cluster" if m["market"] in MANDIS else m["group"])


def test_snapshot_cluster_prices_are_the_simulated_buyers_anchor():
    """The demo's bids anchor on PriceBook.from_agmarknet; the snapshot's cluster prices are the same weekly figures."""
    folder = ROOT / "data" / "raw" / "maize"
    if not (folder.exists() and any(folder.glob("*.csv"))):
        pytest.skip("data/raw/maize not downloaded")
    from bele.forecast.data import load

    pb = PriceBook.from_agmarknet(load(folder, "maize"), "maize")
    snap = load_snapshot("maize")
    for m in snap["markets"]:
        if m["market"] in MANDIS:
            assert m["modal_price_per_qtl"] == round(pb.reference("maize", m["market"]), 2)


def test_the_script_rebuilds_the_snapshot_byte_for_byte():
    folder = ROOT / "data" / "raw" / "maize"
    if not (folder.exists() and any(folder.glob("*.csv"))):
        pytest.skip("data/raw/maize not downloaded")
    from bele.forecast.data import load

    assert dumps(build_snapshot(load(folder, "maize"), "maize")) == snapshot_path("maize").read_text()
