"""Findings of the proof pass (16 Dec 2026) and what was decided about each.

P2-1 (privacy matrix): while the sealed round is open the farmer's own case view names each bidder. Decided 16 Dec:
the farmer MAY see who bid; every price stays hidden from him until the round closes; a buyer never sees another
buyer, so the round stays sealed. This file pins that decision in both directions."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from test_api import FLAT
from test_roles import H, Stage

from bele.adapters.simulated import PriceBook
from bele.api.app import create_app
from bele.wiring import DEMO_PRICES


@pytest.fixture()
def st(tmp_path):
    app = create_app(f"sqlite:///{tmp_path / 'findings.db'}", price_book=PriceBook(DEMO_PRICES, {"maize": "test"}),
                     ranges=FLAT, voice_enabled=False, demo=True)
    with TestClient(app) as c:
        yield Stage(c)


def test_open_round_the_farmer_sees_who_bid_but_no_price_and_a_buyer_sees_no_rival(st):
    rival = st.c.post("/api/operator/buyers", json={"name": "Rival Canary Traders", "mandi": "Davangere"},
                      headers=st.op).json()["buyer_key"]
    cid = st.list_lot(dues=False)
    st.reply(cid, {"intent": "yes"})
    pid = st.app.state.keys.public_lot_id(cid)
    r = st.c.post(f"/api/buyer/lots/{pid}/bids", headers=H(rival),
                  json={"mandi": "Davangere", "price_per_qtl": 2155.37, "quantity_qtl": 20, "payment_delay_days": 0})
    assert r.status_code == 200, r.text
    view = st.c.get(f"/api/cases/{cid}", headers=st.farmer[cid])
    assert view.json()["state"] == "bidding"
    # the farmer: the bidder's name is his to see (the decision), the price is not, the events stay sealed
    assert "Rival Canary Traders" in view.text
    assert "2155.37" not in view.text
    events = [e for e in view.json()["events"] if e["type"] == "bid_received"]
    assert events and all(set(e["data"]) == {"bid_id", "sealed"} for e in events)
    # another buyer: nothing of the rival on any screen he can open, neither the name nor the price
    for path in ("/api/buyer/lots", "/api/buyer/nearby", "/api/buyer/won", "/api/buyer/me", "/api/buyer/supply"):
        other = st.c.get(path, headers=st.buyer)
        assert other.status_code == 200, (path, other.text)
        assert "Rival Canary Traders" not in other.text, path
        assert "2155.37" not in other.text, path
