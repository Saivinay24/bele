"""The farmer's bids page (Vinay's design, 17 Dec 2026): the lot's own farmer sees every bid as the money that reaches
his hand while the round is open; no buyer can open it; the lot's case view stays sealed as before."""

from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from test_api import FLAT
from test_roles import H, Stage

from bele.adapters.simulated import PriceBook
from bele.api.app import create_app
from bele.levels.seller import bids as B
from bele.wiring import DEMO_PRICES


@pytest.fixture()
def st(tmp_path):
    app = create_app(f"sqlite:///{tmp_path / 'bids.db'}", price_book=PriceBook(DEMO_PRICES, {"maize": "test"}),
                     ranges=FLAT, voice_enabled=False, demo=True)
    with TestClient(app) as c:
        yield Stage(c)


def test_bids_come_in_one_by_one_for_the_farmer_only_and_all_are_in_before_the_close(st):
    cid = st.list_lot(dues=False)
    st.reply(cid, {"intent": "yes"})
    clock = st.app.state.clock
    first = st.c.get(f"/api/cases/{cid}/bids", headers=st.farmer[cid]).json()
    assert first["round"]["open"] and first["invited"] >= 2
    total = first["bids_total"]
    assert total >= 2 and first["bids_in"] < total  # at the invitation not every simulated bid is shown yet
    seen = [first["bids_in"]]
    for _ in range(8):
        clock.advance(B.SIM_ARRIVAL_SPAN_S / 8 / 60)
        seen.append(st.c.get(f"/api/cases/{cid}/bids", headers=st.farmer[cid]).json()["bids_in"])
    assert seen == sorted(seen) and seen[-1] == total  # never fewer, and all in well before the 4 hour close
    page = st.c.get(f"/api/cases/{cid}/bids", headers=st.farmer[cid]).json()
    assert page["round"]["open"]
    for b in page["bids"]:  # the money is the engine's own ranking row, in paise, with the day it arrived
        assert b["in_hand_paise"] > 0 and b["price_per_qtl"] > 0 and b["arrived_at"] and b["simulated"] is True
    assert page["best_in_hand_paise"] == max(b["in_hand_paise"] for b in page["bids"])
    # the case view of the same lot is still sealed, and nobody but the lot's farmer opens the page
    view = st.c.get(f"/api/cases/{cid}", headers=st.farmer[cid]).json()
    assert all(set(e["data"]) == {"bid_id", "sealed"} for e in view["events"] if e["type"] == "bid_received")
    assert st.c.get(f"/api/cases/{cid}/bids", headers=st.buyer).status_code in (401, 403)
    assert st.c.get(f"/api/cases/{cid}/bids").status_code == 401
    other = st.list_lot(dues=False)
    assert st.c.get(f"/api/cases/{cid}/bids", headers=st.farmer[other]).status_code in (401, 403)


def test_after_the_close_the_page_holds_the_ranked_offers_and_the_choice(st):
    cid = st.list_lot(dues=False)
    st.reply(cid, {"intent": "yes"})
    st.app.state.clock.advance(241)
    page = st.c.get(f"/api/cases/{cid}/bids", headers=st.farmer[cid]).json()
    assert page["round"]["open"] is False and page["bids_in"] == page["bids_total"] and page["outcome"]
    options = st.c.get(f"/api/cases/{cid}", headers=st.farmer[cid]).json()["pending"]["options"]
    # the same money he is read in the chat
    assert {o["bid_id"]: o["in_hand_paise"] for o in options}.items() <= {b["bid_id"]: b["in_hand_paise"] for b in page["bids"]}.items()
    # and the same name, in his script (the lot is in Kannada): not the English name of the ranking row
    assert {o["bid_id"]: o["buyer_name_local"] for o in options}.items() <= {b["bid_id"]: b["buyer_name_local"] for b in page["bids"]}.items()
    assert any(b["buyer_name_local"] != b["buyer_name"] for b in page["bids"])
    st.reply(cid, {"intent": "choose_option", "option": 1})
    st.reply(cid, {"intent": "yes"})
    page = st.c.get(f"/api/cases/{cid}/bids", headers=st.farmer[cid]).json()
    assert page["outcome"]["chosen_bid_id"] == options[0]["bid_id"]


def test_the_prototype_round_length_is_set_only_by_its_switch(tmp_path, monkeypatch):
    def closes_in(env):
        for k in ("BELE_BID_ROUND_MINUTES",):
            monkeypatch.delenv(k, raising=False)
        for k, v in env.items():
            monkeypatch.setenv(k, v)
        app = create_app(f"sqlite:///{tmp_path / (str(len(env)) + '.db')}", price_book=PriceBook(DEMO_PRICES, {"maize": "t"}),
                         ranges=FLAT, voice_enabled=False, demo=True)
        with TestClient(app) as c:
            s = Stage(c)
            cid = s.list_lot(dues=False)
            s.reply(cid, {"intent": "yes"})
            r = c.get(f"/api/cases/{cid}/bids", headers=s.farmer[cid]).json()["round"]
            from datetime import datetime
            return datetime.fromisoformat(r["closes_at"]) - datetime.fromisoformat(r["opened_at"])
    assert closes_in({}) == timedelta(minutes=240)
    assert closes_in({"BELE_BID_ROUND_MINUTES": "1"}) == timedelta(minutes=1)


def test_a_sample_farmers_lot_allows_a_field_visit_by_itself_but_a_persons_lot_never_does(tmp_path, monkeypatch):
    monkeypatch.setenv("BELE_DEAL_LOCK", "1")
    app = create_app(f"sqlite:///{tmp_path / 'visit.db'}", price_book=PriceBook(DEMO_PRICES, {"maize": "t"}),
                     ranges=FLAT, voice_enabled=False, demo=True)
    import json

    with TestClient(app) as c:
        s = Stage(c)
        sample, person = s.list_lot(dues=False), s.list_lot(dues=False)
        for cid in (sample, person):
            s.reply(cid, {"intent": "yes"})
        keys = app.state.keys
        r = c.post(f"/api/deal/lots/{keys.public_lot_id(person)}/visit", headers=s.buyer)
        assert r.status_code == 200 and r.json()["status"] == "requested", r.text  # nobody is marked a sample farmer
        from bele.repos.store import ServerStore

        ServerStore(app.state.agent.store.engine).put("seed_farmers", json.dumps([app.state.agent.view(sample).farmer_id]))
        r = c.post(f"/api/deal/lots/{keys.public_lot_id(sample)}/visit", headers=s.buyer)
        assert r.status_code == 200 and r.json()["status"] == "allowed" and r.json()["simulated"] is True, r.text
        assert c.post(f"/api/deal/lots/{keys.public_lot_id(sample)}/visit/done", headers=s.buyer).status_code == 200
