"""L1, the shared research engine: one store of daily mandi prices, every gap filled by a stated rule and flagged, the
snapshot week equal to the where-to-sell prices, and who may read or run it. No key and no network are needed."""
from __future__ import annotations

import json
from datetime import date, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from bele.adapters.simulated import PriceBook
from bele.api.app import create_app
from bele.levels.research import GET_QUERY, GETS, PRICES, RUN, STATUS
from bele.levels.research import params as P
from bele.levels.research.engine import MARKETS, bolbhav, district_of, latest_week, road_km, run_daily, \
    seed_snapshot, week_of
from bele.levels.research.sources import AgmarknetMirror, DataGovIn, Fetch, fold_day, parse_data_gov_in
from bele.levels.research.store import ResearchStore
from bele.market import ROOT, load_snapshot
from bele.wiring import DEMO_PRICES
from test_api import CANARY_DUES, CANARY_NAME, CANARY_PHONE, FLAT
from test_market import buyer, lot, wts
from test_roles import FARMER_CANARY, H, Stage

RAW = ROOT / "data" / "raw"
HAVE_RAW = (RAW / "maize").exists() and any((RAW / "maize").glob("*.csv"))
needs_raw = pytest.mark.skipif(not HAVE_RAW, reason="data/raw/maize not downloaded")
NOW = datetime(2026, 12, 16, 9, 0)


def mem_store() -> ResearchStore:
    return ResearchStore(create_engine("sqlite://"))


class Fake:
    """A source with prices set by the test: {date: {market: modal}}. Counts its fetches."""
    name, real, url = "fake", True, "test://fake"

    def __init__(self, by_day: dict[date, dict[str, float]]) -> None:
        self.by_day, self.calls = by_day, 0

    def status(self, crop="maize"):
        return "ok"

    def fetch(self, crop, day):
        self.calls += 1
        rows = [{"market": m, "district": None, "modal": p, "min": p - 10, "max": p + 10, "arrivals_t": 5.0,
                 "source_url": "test://fake"} for m, p in self.by_day.get(day, {}).items()]
        return Fetch(rows=rows, http_calls=0)


@pytest.fixture()
def st(tmp_path):
    app = create_app(f"sqlite:///{tmp_path / 'research.db'}", price_book=PriceBook(DEMO_PRICES, {"maize": "test"}),
                     ranges=FLAT, voice_enabled=False, demo=True)
    with TestClient(app) as c:
        yield Stage(c)


# ---------------------------------------------------------------- the snapshot week equals where-to-sell

@needs_raw
def test_snapshot_week_research_prices_equal_the_where_to_sell_modal_prices():
    store = mem_store()
    srcs = [AgmarknetMirror(RAW)]
    seed_snapshot(store, srcs, "maize", NOW)
    snap = load_snapshot("maize")
    assert store.last_day("maize") == snap["data_last_date"]
    assert [m["market"] for m in snap["markets"]] == list(MARKETS)
    for m in snap["markets"]:
        wk = latest_week(store.rows("maize", market=m["market"], real_only=True))
        assert (wk["week_of"], wk["modal_price_per_qtl"]) == (m["price_week_of"], m["modal_price_per_qtl"]), m["market"]


@needs_raw
def test_over_http_the_research_week_equals_the_buyers_where_to_sell_row_for_every_market(st):
    cid = lot(st, "9811100001")
    rows = {r["market"]: r for r in wts(st, st.buyer, cid).json()["markets"]}
    res = st.c.get(PRICES, headers=st.buyer).json()
    assert len(res["markets"]) == len(rows) == 18
    for m in res["markets"]:
        w = rows[m["market"]]
        assert (m["week"]["modal_price_per_qtl"], m["week"]["week_of"]) == (w["modal_price_per_qtl"], w["price_week_of"])


# ---------------------------------------------------------------- an estimate is always labelled

def test_the_store_refuses_an_estimate_without_its_method():
    s = mem_store()
    row = {"crop": "maize", "market": "Davangere", "district": "Davangere", "obs_date": "2017-06-22", "modal": 1500.0,
           "min": None, "max": None, "arrivals_t": None, "source": "bele estimate", "source_url": None,
           "fetched_at": "x", "estimate": True, "method": ""}
    with pytest.raises(ValueError):
        s.put(row)
    with pytest.raises(Exception), s.engine.begin() as c:  # the table itself: CHECK on method
        c.execute(text("INSERT INTO price_obs (crop, market, obs_date, modal, source, fetched_at, estimate, method) "
                       "VALUES ('maize', 'Davangere', '2017-06-22', 1500, 'x', 'x', 1, '')"))
    with pytest.raises(Exception), s.engine.begin() as c:
        c.execute(text("INSERT INTO price_obs (crop, market, obs_date, modal, source, fetched_at, estimate) "
                       "VALUES ('maize', 'Davangere', '2017-06-22', 1500, 'x', 'x', 1)"))
    assert s.rows("maize") == []


@needs_raw
def test_every_row_returned_is_either_reported_or_an_estimate_with_its_method(st):
    res = st.c.get(PRICES, headers=st.buyer).json()
    assert res["rows_estimated"] > 0 and res["rows_real"] > 0
    store = st.app.state.research["store"]
    for r in store.rows("maize"):
        if r["estimate"]:
            assert r["method"].startswith(("own_last_real(", "neighbours_idw(")) and r["source"] == "bele estimate"
            assert r["source_url"] is None and r["min"] is None and r["arrivals_t"] is None
        else:
            assert r["method"].startswith("reported") and r["source"] == "agmarknet_mirror" and r["source_url"]
    for m in res["markets"]:
        if m["latest"]:
            assert isinstance(m["latest"]["estimate"], bool) and m["latest"]["method"]
            assert m["latest"]["source"] == ("bele estimate" if m["latest"]["estimate"] else "agmarknet_mirror")
        assert m["week"]["estimate"] is False  # the weekly figure is built from real rows only


# ---------------------------------------------------------------- the gap rules

D = date(2017, 6, 19)  # a Monday


def test_own_last_real_price_within_seven_days_then_neighbours_then_nothing():
    s = mem_store()
    src = Fake({D: {"Davangere": 1600.0, "Harihara": 1580.0, "Honnali": 1500.0},
                D + timedelta(days=1): {"Harihara": 1590.0, "Honnali": 1510.0}})
    run_daily(s, [src], D, ["maize"], NOW)
    run_daily(s, [src], D + timedelta(days=1), ["maize"], NOW)
    dav = s.get("maize", "Davangere", (D + timedelta(days=1)).isoformat())
    assert dav["estimate"] and dav["modal"] == 1600.0 and dav["method"] == "own_last_real(2017-06-19, 1 day before)"
    # Shimoga never reported: same-day neighbours within 150 km, weighted 1/km
    shi = s.get("maize", "Shimoga", D.isoformat())
    near = [(road_km("Shimoga", m), p) for m, p in (("Davangere", 1600.0), ("Harihara", 1580.0), ("Honnali", 1500.0))]
    want = sum(p / km for km, p in near) / sum(1 / km for km, _ in near)
    assert shi["estimate"] and abs(shi["modal"] - want) < 1e-9 and shi["method"].startswith("neighbours_idw(")
    # Bangalore: no own price and no neighbour within 150 km -> no row at all
    assert s.get("maize", "Bangalore", D.isoformat()) is None
    assert s.runs("maize", D.isoformat())[0]["rows_missing"] >= 1


def test_an_own_price_older_than_seven_days_is_not_used_and_estimates_never_feed_estimates():
    s = mem_store()
    old = D - timedelta(days=P.OWN_LAST_DAYS + 1)
    src = Fake({old: {"Bangalore": 1700.0}, D: {"Davangere": 1600.0}})
    run_daily(s, [src], old, ["maize"], NOW)
    for k in range(1, P.OWN_LAST_DAYS + 2):
        run_daily(s, [src], old + timedelta(days=k), ["maize"], NOW)
    assert s.get("maize", "Bangalore", (old + timedelta(days=7)).isoformat())["estimate"] is True
    assert s.get("maize", "Bangalore", D.isoformat()) is None  # 8 days old: no own price, no neighbours
    # one neighbour reporting is fewer than NEIGHBOUR_MIN: Harihara gets no neighbour estimate on D
    assert s.get("maize", "Harihara", D.isoformat()) is None


def test_a_daily_run_is_idempotent_and_fetches_once_per_crop_per_day():
    s = mem_store()
    src = Fake({D: {"Davangere": 1600.0, "Harihara": 1580.0, "Honnali": 1500.0}})
    a = run_daily(s, [src], D, ["maize"], NOW)[0]
    rows = s.rows("maize")
    b = run_daily(s, [src], D, ["maize"], NOW)[0]
    assert src.calls == 1 and a["already_run"] is False and b["already_run"] is True
    assert s.rows("maize") == rows and len(s.runs("maize")) == 1 and b["llm_tokens"] == 0


def test_a_late_report_replaces_an_estimate_and_a_real_row_is_never_replaced():
    s = mem_store()
    base = {"crop": "maize", "market": "Davangere", "district": "Davangere", "obs_date": "2017-06-22", "min": None,
            "max": None, "arrivals_t": None, "source_url": None, "fetched_at": "t"}
    assert s.put({**base, "modal": 1500.0, "source": "bele estimate", "estimate": True, "method": "own_last_real(x)"}) \
        == "inserted"
    assert s.put({**base, "modal": 1510.0, "source": "bele estimate", "estimate": True, "method": "own_last_real(y)"}) \
        == "kept"
    assert s.put({**base, "modal": 1600.0, "source": "agmarknet_mirror", "estimate": False, "method": "reported"}) \
        == "upgraded"
    assert s.put({**base, "modal": 1700.0, "source": "data_gov_in", "estimate": False, "method": "reported"}) == "kept"
    assert [(r["modal"], r["estimate"]) for r in s.rows("maize")] == [(1600.0, False)]


def test_fold_day_is_the_market_series_daily_step():
    rows = [{"market": "X", "modal": 1000.0, "min": 900.0, "max": 1100.0, "arrivals_t": 3.0},
            {"market": "X", "modal": 1200.0, "min": 1100.0, "max": 1300.0, "arrivals_t": 1.0},
            {"market": "X", "modal": 5000.0, "min": 900.0, "max": 1100.0, "arrivals_t": 9.0},  # outside max x 2: dropped
            {"market": "Y", "modal": 800.0, "min": None, "max": None, "arrivals_t": None}]
    f = fold_day(rows)
    assert f["X"]["modal"] == (1000 * 3 + 1200 * 1) / 4 and (f["X"]["min"], f["X"]["max"]) == (900.0, 1300.0)
    assert f["X"]["arrivals_t"] == 4.0 and f["Y"]["modal"] == 800.0 and f["Y"]["arrivals_t"] is None
    assert week_of(date(2017, 6, 22)) == date(2017, 6, 25) and week_of(date(2017, 6, 25)) == date(2017, 6, 25)


def test_a_crop_with_no_data_gets_no_invented_price():
    s = mem_store()
    r = run_daily(s, [AgmarknetMirror(RAW)], D, ["onion"], NOW)[0]
    assert (r["rows_real"], r["rows_estimated"], r["rows_missing"]) == (0, 0, len(MARKETS))
    assert r["sources"]["agmarknet_mirror"]["status"].startswith("not run")


# ---------------------------------------------------------------- data.gov.in

def test_without_a_key_data_gov_in_does_not_run_and_makes_no_request(monkeypatch):
    import httpx

    monkeypatch.delenv("DATA_GOV_IN_KEY", raising=False)
    monkeypatch.setattr(httpx, "get", lambda *a, **k: (_ for _ in ()).throw(AssertionError("no request without key")))
    src = DataGovIn(set(MARKETS))
    assert src.status() == "not run: no key"
    f = src.fetch("maize", D)
    assert (f.status, f.rows, f.http_calls, f.bytes) == ("not run: no key", [], 0, 0)


DOC_RECORDS = [  # the documented field names (resource page, read 16 Dec 2026)
    {"State": "Karnataka", "District": "Davangere", "Market": "Davangere", "Commodity": "Maize", "Variety": "Local",
     "Grade": "FAQ", "Arrival_Date": "19/06/2017", "Min_x0020_Price": "1500", "Max_x0020_Price": "1700",
     "Modal_x0020_Price": "1600"},
    {"State": "Karnataka", "District": "Davangere", "Market": "Davangere", "Commodity": "Maize", "Variety": "Hybrid",
     "Grade": "FAQ", "Arrival_Date": "19/06/2017", "Min_x0020_Price": "1600", "Max_x0020_Price": "1800",
     "Modal_x0020_Price": "1700"},
    {"State": "Karnataka", "District": "Davangere", "Market": "Davangere", "Commodity": "Paddy", "Variety": "x",
     "Grade": "FAQ", "Arrival_Date": "19/06/2017", "Min_x0020_Price": "1", "Max_x0020_Price": "2",
     "Modal_x0020_Price": "2"},
    {"State": "Telangana", "District": "x", "Market": "Davangere", "Commodity": "Maize", "Variety": "x", "Grade": "FAQ",
     "Arrival_Date": "19/06/2017", "Min_x0020_Price": "1", "Max_x0020_Price": "2", "Modal_x0020_Price": "2"},
    {"State": "Karnataka", "District": "x", "Market": "Somewhere Else", "Commodity": "Maize", "Variety": "x",
     "Grade": "FAQ", "Arrival_Date": "19/06/2017", "Min_x0020_Price": "1", "Max_x0020_Price": "2",
     "Modal_x0020_Price": "2"},
    {"State": "Karnataka", "District": "Davangere", "Market": "Harihara", "Commodity": "Maize", "Variety": "x",
     "Grade": "FAQ", "Arrival_Date": "18/06/2017", "Min_x0020_Price": "1", "Max_x0020_Price": "2",
     "Modal_x0020_Price": "2"},
]


def test_the_data_gov_in_parser_reads_the_documented_and_the_lower_case_field_names():
    rows = parse_data_gov_in(DOC_RECORDS, "maize", D, set(MARKETS))
    assert [(r["market"], r["modal"], r["min"], r["max"]) for r in rows] == [("Davangere", 1650.0, 1500.0, 1800.0)]
    lower = [{"state": r["State"], "district": r["District"], "market": r["Market"], "commodity": r["Commodity"],
              "arrival_date": r["Arrival_Date"], "min_price": r["Min_x0020_Price"], "max_price": r["Max_x0020_Price"],
              "modal_price": r["Modal_x0020_Price"]} for r in DOC_RECORDS]
    assert parse_data_gov_in(lower, "maize", D, set(MARKETS)) == rows
    assert parse_data_gov_in(DOC_RECORDS, "onion", D, set(MARKETS)) == []  # commodity name not verified: nothing


def test_with_a_key_the_key_is_sent_but_never_stored_or_reported(monkeypatch):
    import httpx

    secret = "k3y-for-the-test-only"
    sent = {}

    class R:
        status_code, content = 200, b"{}" * 10

        def json(self):
            return {"records": DOC_RECORDS}

    def fake_get(url, params, timeout):
        sent.update(params)
        return R()

    monkeypatch.setattr(httpx, "get", fake_get)
    s = mem_store()
    run_daily(s, [DataGovIn(set(MARKETS), key=secret)], D, ["maize"], NOW)
    assert sent["api-key"] == secret and sent["filters[arrival_date]"] == "19/06/2017"
    dav = s.get("maize", "Davangere", D.isoformat())
    assert dav["source"] == "data_gov_in" and dav["estimate"] is False and secret not in json.dumps(s.rows("maize"))
    assert secret not in json.dumps(s.runs()) and s.runs()[0]["http_calls"] == 1

    def boom(url, params, timeout):
        raise RuntimeError(f"failed for {params['api-key']}")

    monkeypatch.setattr(httpx, "get", boom)
    f = DataGovIn(set(MARKETS), key=secret).fetch("maize", D)
    assert f.status.startswith("error") and secret not in f.status and "<key>" in f.status


# ---------------------------------------------------------------- the endpoints

def test_prices_need_a_signed_key_and_any_role_may_read_them(st):
    assert st.c.get(PRICES).status_code == 401
    assert st.c.get(PRICES, headers=H("buyer.WDEMO001." + "0" * 32)).status_code == 401
    cid = st.list_lot()
    for who in (st.buyer, st.tr, st.op, st.demo, st.farmer[cid]):
        assert st.c.get(PRICES, headers=who).status_code == 200


def test_status_is_public_and_says_what_ran_and_what_did_not(st, monkeypatch):
    monkeypatch.delenv("DATA_GOV_IN_KEY", raising=False)
    s = st.c.get(STATUS).json()
    by = {x["name"]: x for x in s["sources"]}
    assert by["data_gov_in"]["status"] == "not run: no key" and by["agmarknet_mirror"]["real"] is True
    assert {x["source"] for x in s["also_checked"]} >= {"e-NAM trade data"} and s["model_used"] is False
    assert "CC0" in s["mapping"]["licence"]
    if HAVE_RAW:
        st.c.get(PRICES, headers=st.buyer)
        s = st.c.get(STATUS).json()
        snap = load_snapshot("maize")
        assert s["as_of"] == snap["data_last_date"] and s["last_run"]["llm_tokens"] == 0
        assert s["age_days"] == (st.app.state.clock.now().date() - date.fromisoformat(snap["data_last_date"])).days
        assert s["last_run"]["http_calls"] == 0 and s["rows_real"] > 0


def test_run_is_for_the_cafe_or_the_demo_key(st):
    assert st.c.post(RUN).status_code == 401
    cid = st.list_lot()
    for who in (st.buyer, st.tr, st.farmer[cid]):
        assert st.c.post(RUN, headers=who).status_code == 403
    assert st.c.post(RUN, headers=st.op).status_code == 200
    r = st.c.post(RUN, headers=st.demo, json={"day": "2017-06-23"})
    assert r.status_code == 200 and r.json()["runs"][0]["day"] == "2017-06-23"
    again = st.c.post(RUN, headers=st.demo, json={"day": "2017-06-23"}).json()["runs"][0]
    assert again["already_run"] is True
    assert st.c.post(RUN, headers=st.op, json={"day": "2007-01-01"}).status_code == 422
    assert st.c.post(RUN, headers=st.op, json={"crops": ["opium"]}).status_code == 422


def test_the_demo_key_cannot_run_research_when_demo_mode_is_off(tmp_path):
    app = create_app(f"sqlite:///{tmp_path / 'r.db'}", price_book=PriceBook(DEMO_PRICES, {"maize": "test"}),
                     ranges=FLAT, voice_enabled=False, demo=False)
    with TestClient(app) as c:
        demo = app.state.keys.issue("demo", "stage")
        assert c.post(RUN, headers=H(demo)).status_code == 403


def test_bad_queries_are_refused(st):
    for params in ({"crop": "opium"}, {"mandi": "Atlantis"}, {"radius_km": 50}, {"mandi": "Davangere", "radius_km": 0},
                   {"mandi": "Davangere", "radius_km": 501}):
        r = st.c.get(PRICES, params=params, headers=st.buyer)
        assert r.status_code == 422 and r.json()["error"]["code"] == "INVALID_INPUT", params


@needs_raw
def test_radius_keeps_the_yards_within_it_nearest_first(st):
    res = st.c.get(PRICES, params={"mandi": "Davangere", "radius_km": 60}, headers=st.buyer).json()
    km = [m["distance_km"] for m in res["markets"]]
    assert res["markets"][0]["market"] == "Davangere" and km[0] == 0.0 and km == sorted(km) and max(km) <= 60
    assert {m["market"] for m in res["markets"]} == {m for m in MARKETS if road_km("Davangere", m) <= 60}
    one = st.c.get(PRICES, params={"mandi": "Kottur"}, headers=st.buyer).json()
    assert [m["market"] for m in one["markets"]] == ["Kottur"]
    assert "days old" in res["label"] and res["as_of"] == load_snapshot("maize")["data_last_date"]


def test_prices_carry_nothing_about_a_farmer_a_lot_or_a_bid(st):
    cid = st.list_lot()  # with dues to the canary lender, the canary name and phone
    b = buyer(st, "Canary Bidder Traders", "Harihara")
    for who in (st.buyer, st.tr, st.op, b, st.farmer[cid]):
        for params in ({}, {"mandi": "Davangere", "radius_km": 100}):
            t = st.c.get(PRICES, params=params, headers=who).text
            for canary in (CANARY_NAME, CANARY_PHONE, str(CANARY_DUES), FARMER_CANARY, cid,
                           st.app.state.keys.public_lot_id(cid), "Canary Bidder Traders"):
                assert canary not in t
    s = st.c.get(STATUS).text
    for canary in (CANARY_NAME, CANARY_PHONE, str(CANARY_DUES), FARMER_CANARY, cid):
        assert canary not in s


def test_research_never_calls_the_language_model(st):
    st.c.get(PRICES, headers=st.buyer)
    st.c.post(RUN, headers=st.op, json={"day": "2017-06-24"})
    assert all(x["level"] != "research" for x in st.app.state.ai.meter.summary()["by"])


def test_declared_gets_match_the_routes():
    assert GETS["public"] == {STATUS} and all(PRICES in GETS[r] for r in ("farmer", "buyer", "transporter",
                                                                          "operator"))
    assert GET_QUERY[PRICES] == {"crop": "maize"}


# ---------------------------------------------------------------- the mandi to district mapping

def test_the_bolbhav_extract_covers_every_research_yard_with_the_price_datas_district():
    b = bolbhav()
    assert b["licence"] == "CC0-1.0" and set(b["mandis"]) == set(MARKETS)
    snap = {m["market"]: m["district"] for m in load_snapshot("maize")["markets"]}
    for m in MARKETS:
        assert district_of(m) == snap[m], m


@needs_raw
def test_demo_mode_status_has_run_once_without_pressing_run(st):
    """Demo mode: the first read of the public status fills the store from the snapshot, so prices show at once."""
    assert st.app.state.research["store"].last_day("maize") is None
    s = st.c.get(STATUS).json()
    assert s["as_of"] == load_snapshot("maize")["data_last_date"] and s["rows_real"] > 0 and s["last_run"]
    runs = len(st.app.state.research["store"].runs())
    st.c.get(STATUS)
    assert len(st.app.state.research["store"].runs()) == runs  # once: a second read runs nothing


def test_outside_demo_mode_status_never_runs_the_store(tmp_path):
    app = create_app(f"sqlite:///{tmp_path / 'r.db'}", price_book=PriceBook(DEMO_PRICES, {"maize": "test"}),
                     ranges=FLAT, voice_enabled=False, demo=False)
    with TestClient(app) as c:
        s = c.get(STATUS).json()
        assert s["as_of"] is None and s["last_run"] is None
        assert app.state.research["store"].last_day("maize") is None
