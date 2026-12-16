"""The sample lot has one price book. Root cause of "1,610 against 1,620" (16 Dec 2026): the running app anchored the
simulated bids on the real Agmarknet week, while a clone without the download and the eval scripts anchored on the
illustrative table in wiring.DEMO_PRICES. Same lot id, same buyers, two reference prices, two best bids."""
from __future__ import annotations

from fastapi.testclient import TestClient
from test_api import FLAT
from test_roles import Stage

from bele.adapters.simulated import PriceBook
from bele.api.app import create_app
from bele.geo import MANDIS
from bele.market import load_snapshot
from bele.wiring import DEMO_PRICES, stage_price_book

SAMPLE = {"lot": {"crop": "maize", "quantity_qtl": 20, "home_mandi": "Davangere", "village_cluster": "Mayakonda",
                  "trader_quote_per_qtl": 1480},
          "dues": {"trader_id": "T01", "trader_name": "Manjunath", "principal_rupees": 15000, "rate_pa": 0.24,
                   "days_outstanding": 120}}


def best_bid(tmp_path, monkeypatch, book, name) -> tuple[str, float, float]:
    monkeypatch.setenv("BELE_DEMO_IDS", "694")
    app = create_app(f"sqlite:///{tmp_path / name}", price_book=book, ranges=FLAT, voice_enabled=False, demo=True)
    with TestClient(app) as c:
        st = Stage(c)
        v = c.post("/api/cases", json=SAMPLE, headers=st.person("9900011122", "Basavaraj")).json()
        cid = v["case_id"]
        from test_roles import H
        st.farmer[cid] = H(v["farmer_key"])
        r = st.reply(cid, {"intent": "yes"})
        if r["pending"] and r["pending"]["kind"] == "tell_trader":
            st.reply(cid, {"intent": "no"})
        st.advance(400)
        if st.view(cid).state.value == "bidding":
            st.advance(400)
        top = st.options(cid)["pending"]["options"][0]
        return cid, top["price_per_qtl"], top["net_to_hand_rupees"] if "net_to_hand_rupees" in top else 0.0


def test_the_stage_book_is_the_real_week_from_the_committed_snapshot():
    pb = stage_price_book()
    snap = {m["market"]: m["modal_price_per_qtl"] for m in load_snapshot("maize")["markets"]}
    assert set(pb.table["maize"]) == set(MANDIS)
    assert all(pb.table["maize"][m] == snap[m] for m in MANDIS)
    assert "real" in pb.source("maize") and "2017-06-25" in pb.source("maize")
    assert "illustrative" in pb.source("onion")  # other crops stay labelled


def test_the_sample_lot_is_1620_on_the_stage_book_and_1610_on_the_tests_table(tmp_path, monkeypatch):
    cid_a, real, _ = best_bid(tmp_path, monkeypatch, stage_price_book(), "a.db")
    cid_b, table, _ = best_bid(tmp_path, monkeypatch, PriceBook(DEMO_PRICES, {"maize": "test"}), "b.db")
    assert cid_a == cid_b  # the same lot id, so the same seeded buyers
    assert real == 1620.0  # the deck, the film, the README
    assert table == 1610.0  # the illustrative table: tests only, never a figure quoted outward
