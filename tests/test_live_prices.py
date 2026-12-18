"""Live prices from data.gov.in (bele.forecast.live): cleaning, the disk cache, and the fall-back order. No network:
the API call is replaced by recorded records (read from the two resources on 17 Dec 2026)."""

import json
from datetime import date

import pytest

from bele.forecast import live as L
from bele.market import ROOT, load_snapshot

DAILY = [  # the daily resource's spelling (lower case, numbers)
    {"state": "Karnataka", "district": "Davangere", "market": "Davangere APMC", "commodity": "Maize", "variety": "Local",
     "grade": "Local", "arrival_date": "16/12/2026", "min_price": 2929, "max_price": 3192, "modal_price": 3144},
    {"state": "Karnataka", "district": "Bengaluru", "market": "Bengaluru APMC", "commodity": "Maize", "variety": "Popcorn",
     "grade": "FAQ", "arrival_date": "16/12/2026", "min_price": 6500, "max_price": 12000, "modal_price": 9250},
    {"state": "Karnataka", "district": "Bengaluru", "market": "Bengaluru APMC", "commodity": "Maize",
     "variety": "Hybrid/Local", "grade": "FAQ", "arrival_date": "16/12/2026", "min_price": 3400, "max_price": 3600,
     "modal_price": 3500},
    {"state": "Karnataka", "district": "Dharwad", "market": "APMC Hubballi", "commodity": "Maize", "variety": "Local",
     "grade": "Local", "arrival_date": "16/12/2026", "min_price": 2805, "max_price": 3011, "modal_price": 3001},
    {"state": "Karnataka", "district": "Belagavi", "market": "Ramdurga APMC", "commodity": "Maize", "variety": "Local",
     "grade": "FAQ", "arrival_date": "16/12/2026", "min_price": 3179, "max_price": 3179, "modal_price": 3179},
    {"state": "Maharashtra", "district": "X", "market": "Davangere APMC", "commodity": "Maize", "variety": "Local",
     "grade": "FAQ", "arrival_date": "16/12/2026", "min_price": 1, "max_price": 2, "modal_price": 2},
]
HISTORY = {"Arrival_Date": "15/06/2023", "Commodity": "Maize", "District": "Davangere", "Grade": "FAQ",
           "Market": "Davangere", "Max_Price": "1975", "Min_Price": "1655", "Modal_Price": "1861", "State": "Karnataka",
           "Variety": "Local"}  # the history resource's spelling (capitalised, strings)


def test_records_of_both_resources_become_rows_of_the_18_yards_under_their_old_names():
    rows = [r for r in (L.clean(x, "maize") for x in DAILY) if r]
    assert [(r["Market"], r["Modal_x0020_Price"], r["Market_As_Reported"]) for r in rows] == [
        ("Davangere", "3144", "Davangere APMC"), ("Bangalore", "3500", "Bengaluru APMC"),
        ("Hubli (Amaragol)", "3001", "APMC Hubballi")]  # popcorn, a yard outside the 18 and another state are left out
    h = L.clean(HISTORY, "maize")
    assert (h["Market"], h["Arrival_Date"], h["Modal_x0020_Price"]) == ("Davangere", "15/06/2023", "1861")
    assert L.canonical("Mysuru APMC") == "Mysore (Bandipalya)" and L.canonical("Ballari APMC") == "Bellary"
    assert L.canonical("Ramdurga APMC") is None


def test_the_key_comes_from_the_environment_and_never_shows(monkeypatch):
    monkeypatch.delenv("DATA_GOV_IN_API_KEY", raising=False)
    monkeypatch.delenv("DATA_GOV_IN_KEY", raising=False)
    assert L.api_key() == (L.SAMPLE_KEY, "data.gov.in public sample key")
    monkeypatch.setenv("DATA_GOV_IN_API_KEY", "secret-own-key")
    assert L.api_key()[0] == "secret-own-key"
    assert "secret-own-key" not in json.dumps(L.status(ROOT / "data"))


def _data_dir(tmp_path):
    (tmp_path / "market_snapshot_maize.json").write_text((ROOT / "data" / "market_snapshot_maize.json").read_text())
    return tmp_path


def test_off_by_default_so_the_pinned_2017_figures_stand(tmp_path, monkeypatch):
    monkeypatch.delenv("BELE_LIVE_PRICES", raising=False)
    assert L.enabled() is False and L.extra_files(ROOT / "data", "maize") == []
    assert load_snapshot("maize")["week_of"] == "2017-06-25"
    assert L.bring_up(tmp_path) == {"enabled": False}


def test_a_live_answer_is_cached_and_a_failed_one_falls_back_to_the_cache_then_to_2017(tmp_path, monkeypatch):
    monkeypatch.setenv("BELE_LIVE_PRICES", "1")
    d = _data_dir(tmp_path)
    L._state.clear()
    # 1. the daily resource answers: rows go to the disk cache and this week's snapshot is built from them
    monkeypatch.setattr(L, "get_page", lambda *a, **k: {"records": DAILY, "total": len(DAILY), "updated_date": "x"})
    st = L.bring_up(d, force=True)
    assert st["ok"] and st["rows_kept"] == 3 and st["newest_day"] == "2026-12-16"
    snap = L.read_snapshot(d, "maize")
    assert snap["live"] and snap["data_last_date"] == "2026-12-16" and snap["week_of"] == "2026-12-16"
    dv = next(m for m in snap["markets"] if m["market"] == "Davangere")
    assert dv["modal_price_per_qtl"] == 3144.0 and dv["price_week_of"] == "2026-12-16"
    bl = next(m for m in snap["markets"] if m["market"] == "Bangalore")
    assert bl["modal_price_per_qtl"] == 3500.0  # the popcorn row did not double it
    # a yard with no price in the window is left out and named, never carried from 2017
    assert "Harihara" in {a["market"] for a in snap["looked_for_but_absent"]}
    assert L.status(d)["using"] == "live answer of the daily resource"

    # 2. the network fails: nothing raises, the cache still serves the same day, and the status says so
    def boom(*a, **k):
        raise RuntimeError("ReadTimeout: <key>")
    monkeypatch.setattr(L, "get_page", boom)
    st = L.bring_up(d, force=True)
    assert st["ok"] is False and "ReadTimeout" in st["error"]
    assert L.read_snapshot(d, "maize")["data_last_date"] == "2026-12-16"
    assert L.status(d)["using"] == "disk cache of earlier live answers"
    assert L.status(d)["newest_price_day"] == "2026-12-16"

    # 3. the cache is gone or damaged too: no live snapshot is read, the caller gets the committed 2017 one
    L.snapshot_file(d, "maize").write_text("{ not json")
    assert L.read_snapshot(d, "maize") is None
    (L.live_dir(d, "maize") / "daily.csv").write_text("")
    assert L.build_snapshot(d, "maize") is None
    assert L.status(d)["newest_price_day"] is None


def test_the_history_loader_reads_the_recent_rows_only_when_live_is_on(tmp_path, monkeypatch):
    pd = pytest.importorskip("pandas")
    from bele.forecast.data import load, market_series

    raw = tmp_path / "raw" / "maize"
    raw.mkdir(parents=True)
    (raw / "2017.csv").write_text("Karnataka,Davangere,Davangere,Local,Cereals,10,1400,1500,1450,20/06/2017\n")
    L.write_csv(L.recent_dir(tmp_path, "maize") / "datagovin_recent.csv", [L.clean(HISTORY, "maize")])
    L.write_csv(L.live_dir(tmp_path, "maize") / "daily.csv", [r for r in (L.clean(x, "maize") for x in DAILY) if r])
    monkeypatch.delenv("BELE_LIVE_PRICES", raising=False)
    assert len(load(raw, "maize")) == 1
    monkeypatch.setenv("BELE_LIVE_PRICES", "1")
    df = load(raw, "maize")
    assert sorted(df[df.market == "Davangere"].date.dt.date) == [date(2017, 6, 20), date(2023, 6, 15), date(2026, 12, 16)]
    s = market_series(df, "Karnataka", "Davangere").dropna()
    assert float(s.iloc[-1]) == 3144.0 and s.index[-1] >= pd.Timestamp("2026-12-16")


def test_a_running_app_takes_new_prices_without_a_restart(tmp_path, monkeypatch):
    """The 6 hourly refresh calls app.state.reload_prices: the price book the simulated buyers hold changes in place."""
    pytest.importorskip("pandas")
    import bele.api.app as A
    from fastapi.testclient import TestClient

    raw = tmp_path / "raw" / "maize"
    raw.mkdir(parents=True)
    rows = "".join(f"Karnataka,D,{m},Local,Cereals,10,1400,1500,1450,20/06/2017\n" for m in A.MANDIS)
    (raw / "2017.csv").write_text(rows)
    (tmp_path / "market_snapshot_maize.json").write_text((ROOT / "data" / "market_snapshot_maize.json").read_text())
    monkeypatch.setattr(A, "DATA", tmp_path)
    monkeypatch.setenv("BELE_LIVE_PRICES", "1")
    monkeypatch.setenv("BELE_STAND_IN_THREAD", "0")
    app = A.create_app(f"sqlite:///{tmp_path / 'reload.db'}", voice_enabled=False, demo=True)
    with TestClient(app) as c:
        book = app.state.agent.sys.network.prices
        assert book.reference("maize", "Davangere") == 1450.0
        new = [{**DAILY[0], "market": f"{m} APMC", "district": "D", "modal_price": 3000 + i, "min_price": 2900, "max_price": 3200}
               for i, m in enumerate(A.MANDIS)]
        L.write_csv(L.live_dir(tmp_path, "maize") / "daily.csv", [r for r in (L.clean(x, "maize") for x in new) if r])
        assert book.reference("maize", "Davangere") == 1450.0  # nothing moves until the refresh says so
        out = app.state.reload_prices()
        assert out["reloaded"] and "2026-12-16" in out["price_reference"]
        assert book.reference("maize", "Davangere") == 3000.0  # the same object the simulated buyers hold
        assert "2026-12-16" in c.get("/api/health").json()["price_reference"]


def test_the_range_provider_runs_end_to_end_on_merged_history_with_the_recent_coverage(tmp_path, monkeypatch):
    """ChronosRanges.ranges with the model replaced by a stand-in: the whole path the seeded app takes (it once failed
    on a name used before its import, and only the seed's log showed it)."""
    pd = pytest.importorskip("pandas")
    import numpy as np

    from bele.forecast import model as M
    from bele.forecast import service as S
    from bele.forecast.data import load

    raw = tmp_path / "raw" / "maize"
    raw.mkdir(parents=True)
    days = pd.date_range("2024-06-01", "2026-12-14", freq="3D")
    (raw / "2026.csv").write_text("".join(f"Karnataka,D,Davangere,Local,Cereals,10,1900,2100,{2000 + i % 50},{d:%d/%m/%Y}\n"
                                          for i, d in enumerate(days)))
    monkeypatch.setenv("BELE_LIVE_PRICES", "1")
    monkeypatch.setattr(M, "chronos_batch", lambda ctxs, h: [M.RawForecast(np.full(h, 1900.0), np.full(h, 2000.0), np.full(h, 2100.0))
                                                             for _ in ctxs])
    S.ChronosRanges.ranges.cache_clear()
    got = S.ChronosRanges({"maize": load(raw, "maize")}, ROOT / "evidence").ranges("maize", "Davangere")
    S.ChronosRanges.ranges.cache_clear()
    assert got is not None
    rngs, meta = got
    assert [r.horizon_days for r in rngs] == [28, 56] and meta["as_of"] <= "2026-12-14"
    # with live prices the coverage carried is the one measured on recent origins, and the one of record is kept beside it
    assert "recent prices" in meta["coverage_measured_on"]
    assert rngs[0].measured_coverage < meta["coverage_of_record_2015_2017"][4]
