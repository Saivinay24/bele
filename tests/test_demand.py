"""The demand view (P1-C): buyers post what they need this week (crop, quintals, week, never a price), and before he
lists the farmer hears one line, how many buyers within the invite radius need his crop, by kind. Plus the retailer
kind (two simulated stores, vegetables only), proved not to move a single maize bid."""
from __future__ import annotations

import re
from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from bele import constants as C
from bele.adapters.simulated import BUYERS, BuyerNetwork, FailurePlan, PriceBook
from bele.agent import messages as MSG
from bele.agent.demand_line import demand_line
from bele.api.app import create_app
from bele.domain.demand import parse_week, summarize, week_start
from bele.lang import LANGUAGES, get
from bele.wiring import DEMO_PRICES
from test_api import FLAT

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = {"kn": re.compile("[ಀ-೿]"), "te": re.compile("[ఀ-౿]"), "hi": re.compile("[ऀ-ॿ]")}
ANY_FARMER_SCRIPT = re.compile("[ऀ-ॿఀ-೿]")
PRICE_KEY = re.compile(r"price|rate|rupee|paise|amount|bid", re.IGNORECASE)
PB = PriceBook(DEMO_PRICES, {"maize": "test"})
PHONE = "9900011122"


def _app(tmp_path, monkeypatch, name="d.db"):
    monkeypatch.setenv("BELE_DEMO_IDS", "694")  # repeatable lot ids, so the same simulated bids every run
    return create_app(f"sqlite:///{tmp_path / name}", price_book=PB, ranges=FLAT, voice_enabled=False, demo=True)


class Stage:
    def __init__(self, c: TestClient):
        self.c = c
        s = c.post("/api/demo/session").json()
        self.op = {"authorization": f"Bearer {s['operator_key']}"}
        self.demo = {"authorization": f"Bearer {s['demo_key']}"}
        self.buyer = {"authorization": f"Bearer {s['buyer_key']}"}
        self._people: dict[str, dict] = {}

    def person(self, lang="kn", phone=PHONE):
        if (lang, phone) not in self._people:
            sms = self.c.post("/api/farmers/otp", json={"phone": phone}).json()["simulated_sms"]
            r = self.c.post("/api/farmers/verify", json={"phone": phone, "code": sms.split("code is ")[1][:6],
                                                         "name": "Basavaraj", "lang": lang})
            r.raise_for_status()
            self._people[(lang, phone)] = {"x-bele-person": r.json()["person_key"]}
        return self._people[(lang, phone)]

    def list_lot(self, crop="maize", qty=20, mandi="Davangere", lang="kn", cluster="Mayakonda", dues=None):
        body = {"lot": {"crop": crop, "quantity_qtl": qty, "home_mandi": mandi, "village_cluster": cluster}, "lang": lang}
        if dues:
            body["dues"] = dues
        r = self.c.post("/api/cases", json=body, headers=self.person(lang))
        r.raise_for_status()
        v = r.json()
        return v, {"authorization": f"Bearer {v['farmer_key']}"}

    def register(self, name, kind, mandi="Davangere", crops=None):
        body = {"name": name, "kind": kind, "mandi": mandi, **({"crops": crops} if crops is not None else {})}
        return self.c.post("/api/operator/buyers", json=body, headers=self.op)

    def this_week(self) -> str:
        now = date.fromisoformat(self.c.get("/api/health").json()["now"][:10])
        return week_start(now).isoformat()


@pytest.fixture()
def st(tmp_path, monkeypatch):
    with TestClient(_app(tmp_path, monkeypatch)) as c:
        yield Stage(c)


def walk(obj, path=""):
    """Every (key path, key) in a JSON value."""
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield f"{path}.{k}", k
            yield from walk(v, f"{path}.{k}")
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            yield from walk(v, f"{path}[{i}]")


def no_price_keys(obj):
    bad = [p for p, k in walk(obj) if PRICE_KEY.search(str(k))]
    assert bad == [], bad


# ------------------------------------------------------------------ the no-price rule


@pytest.mark.parametrize("extra", [{"price_per_qtl": 1600}, {"indicative_price": 1600}, {"rate": 16},
                                   {"max_price_per_qtl": 1700}, {"note": "will pay 1600"}])
def test_a_need_with_a_price_or_any_other_extra_field_is_refused(st, extra):
    body = {"crop": "maize", "quantity_qtl": 100, "week": st.this_week(), **extra}
    r = st.c.post("/api/buyer/needs", json=body, headers=st.buyer)
    assert r.status_code == 422 and r.json()["error"]["code"] == "INVALID_INPUT", r.json()
    assert st.c.get("/api/buyer/needs", headers=st.buyer).json() == []  # nothing was stored


def test_no_demand_answer_and_no_stored_need_carries_a_price(st):
    r = st.c.post("/api/buyer/needs", json={"crop": "maize", "quantity_qtl": 100, "week": st.this_week()},
                  headers=st.buyer)
    assert r.status_code == 200, r.json()
    no_price_keys(r.json())
    no_price_keys(st.c.get("/api/buyer/needs", headers=st.buyer).json())
    no_price_keys(st.c.get("/api/demand", params={"crop": "maize"}, headers=st.person()).json())
    v, _ = st.list_lot()
    seen = [e["data"] for e in v["events"] if e["type"] == "demand_seen"]
    assert len(seen) == 1
    no_price_keys(seen[0])
    # and there is no price column anywhere in the table
    import sqlite3
    db = sqlite3.connect(st.c.app.state.agent.store.engine.url.database)
    cols = [r[1] for r in db.execute("PRAGMA table_info(needs)")]
    assert cols and not [c for c in cols if PRICE_KEY.search(c)], cols


# ------------------------------------------------------------------ posting, listing, closing


def test_a_buyer_can_post_only_for_crops_he_buys(st):
    store = st.register("Sagar Fresh Store", "retailer")
    assert store.status_code == 200 and store.json()["crops"] == list(C.RETAILER_CROPS)
    sk = {"authorization": f"Bearer {store.json()['buyer_key']}"}
    wk = st.this_week()
    r = st.c.post("/api/buyer/needs", json={"crop": "maize", "quantity_qtl": 20, "week": wk}, headers=sk)
    assert r.status_code == 403 and r.json()["error"]["code"] == "FORBIDDEN"
    r = st.c.post("/api/buyer/needs", json={"crop": "tomato", "quantity_qtl": 20, "week": wk}, headers=sk)
    assert r.status_code == 200 and r.json()["crop"] == "tomato"
    # a store cannot be registered as buying grain; a mill registered for maize only cannot post onion
    assert st.register("Grain Store", "retailer", crops=["maize"]).status_code == 400
    mill = st.register("Kundwada Feed Mill", "processor", crops=["maize"]).json()
    mk = {"authorization": f"Bearer {mill['buyer_key']}"}
    assert st.c.post("/api/buyer/needs", json={"crop": "onion", "quantity_qtl": 20, "week": wk}, headers=mk).status_code == 403
    assert st.c.post("/api/buyer/needs", json={"crop": "maize", "quantity_qtl": 20, "week": wk}, headers=mk).status_code == 200
    assert st.c.post("/api/buyer/needs", json={"crop": "rice", "quantity_qtl": 20, "week": wk}, headers=mk).status_code == 422
    # only a buyer key posts a need; a farmer's person key or the Cafe's key cannot
    assert st.c.post("/api/buyer/needs", json={"crop": "maize", "quantity_qtl": 20, "week": wk},
                     headers=st.op).status_code == 403
    assert st.c.post("/api/buyer/needs", json={"crop": "maize", "quantity_qtl": 20, "week": wk}).status_code == 401


def test_he_sees_and_closes_only_his_own_needs_and_weeks_are_checked(st):
    wk = st.this_week()
    other = st.register("Honnali Grain Co", "trader").json()
    ok = {"authorization": f"Bearer {other['buyer_key']}"}
    mine = st.c.post("/api/buyer/needs", json={"crop": "maize", "quantity_qtl": 80, "week": wk}, headers=st.buyer).json()
    theirs = st.c.post("/api/buyer/needs", json={"crop": "maize", "quantity_qtl": 40, "week": wk}, headers=ok).json()
    assert [n["need_id"] for n in st.c.get("/api/buyer/needs", headers=st.buyer).json()] == [mine["need_id"]]
    assert st.c.delete(f"/api/buyer/needs/{theirs['need_id']}", headers=st.buyer).status_code == 404
    assert st.c.delete(f"/api/buyer/needs/{mine['need_id']}", headers=st.buyer).json() == {"closed": mine["need_id"]}
    assert st.c.get("/api/buyer/needs", headers=st.buyer).json() == []
    assert st.c.delete(f"/api/buyer/needs/{mine['need_id']}", headers=st.buyer).status_code == 404  # already closed
    assert len(st.c.get("/api/buyer/needs", headers=ok).json()) == 1
    # an ISO week works and is stored as its Monday; a past week or one too far ahead is refused
    y, w, _ = date.fromisoformat(wk).isocalendar()
    r = st.c.post("/api/buyer/needs", json={"crop": "maize", "quantity_qtl": 10, "week": f"{y}-W{w:02d}"},
                  headers=st.buyer).json()
    assert r["week_start"] == wk and r["iso_week"] == f"{y}-W{w:02d}"
    assert st.c.post("/api/buyer/needs", json={"crop": "maize", "quantity_qtl": 10, "week": "2020-01-01"},
                     headers=st.buyer).status_code == 400
    assert st.c.post("/api/buyer/needs", json={"crop": "maize", "quantity_qtl": 10, "week": "2099-01-01"},
                     headers=st.buyer).status_code == 400
    assert st.c.post("/api/buyer/needs", json={"crop": "maize", "quantity_qtl": 10, "week": "next week"},
                     headers=st.buyer).status_code == 422
    assert parse_week("2026-12-16") == date(2026, 12, 14) == parse_week("2026-W51")


# ------------------------------------------------------------------ the farmer's count


def _need(bid, kind, mandi, crop="maize", qty=50, wk="2026-12-14"):
    return {"buyer_id": bid, "kind": kind, "mandi": mandi, "crop": crop, "quantity_qtl": qty, "week_start": wk}


def test_the_count_is_by_kind_within_the_invite_radius_this_week_only():
    needs = [_need("a", "trader", "Davangere"), _need("a", "trader", "Davangere", qty=30),  # one buyer, two posts
             _need("b", "processor", "Harihara"), _need("c", "fpo", "Honnali"),  # 18 and 50 km
             _need("d", "retailer", "Harappana Halli", crop="tomato"),  # another crop
             _need("e", "processor", "Shimoga"), _need("f", "bulk", "Shikaripura"),  # 92 and 85 km: outside
             _need("g", "trader", "Davangere", wk="2026-12-21")]  # next week
    s = summarize(needs, "maize", "Davangere", date(2026, 12, 16))
    assert C.INVITE_RADIUS_KM == 60.0 and s["within_km"] == C.INVITE_RADIUS_KM  # the invite ring, not a second radius
    assert s["buyers"] == 3 and s["by_kind"] == {"trader": 1, "processor": 1, "fpo": 1}
    assert s["quantity_qtl"] == 180 and s["week_start"] == "2026-12-14"
    # from Shimoga the far ones are near and Davangere is not
    assert summarize(needs, "maize", "Shimoga", date(2026, 12, 16))["by_kind"] == {"processor": 1, "fpo": 1, "bulk": 1}


def test_a_posted_need_moves_the_farmers_count_and_names_never_reach_him(st):
    before = st.c.get("/api/demand", params={"crop": "maize", "home_mandi": "Davangere"}, headers=st.person()).json()
    assert st.c.get("/api/demand", params={"crop": "maize"}).status_code == 401  # a farmer's verified number only
    st.c.post("/api/buyer/needs", json={"crop": "maize", "quantity_qtl": 120, "week": st.this_week()},
              headers=st.buyer).raise_for_status()
    after = st.c.get("/api/demand", params={"crop": "maize", "home_mandi": "Davangere"}, headers=st.person()).json()
    assert after["buyers"] == before["buyers"] + 1
    assert after["by_kind"].get("trader", 0) == before["by_kind"].get("trader", 0) + 1
    assert after["quantity_qtl"] == before["quantity_qtl"] + 120
    # a buyer 92 km away does not count for a Davangere farmer
    far = st.register("Shimoga Grain House", "trader", mandi="Shimoga").json()
    st.c.post("/api/buyer/needs", json={"crop": "maize", "quantity_qtl": 70, "week": st.this_week()},
              headers={"authorization": f"Bearer {far['buyer_key']}"}).raise_for_status()
    assert st.c.get("/api/demand", params={"crop": "maize"}, headers=st.person()).json()["buyers"] == after["buyers"]
    # no name, no buyer id, no per-buyer figure: not in the answer, not in the case event, not in the line he hears
    v, _ = st.list_lot()
    shown = repr(after) + "".join(repr(e["data"]) for e in v["events"] if e["type"] == "demand_seen") \
        + "".join(e["data"]["en"] + e["data"]["text"] for e in _lines(v))
    for name in [b.name for b in BUYERS] + ["Shiva Agro Traders", "Shimoga Grain House"]:
        assert name not in shown and MSG.names(name, "kn") not in shown, name
    for bid in [b.buyer_id for b in BUYERS] + ["WDEMO001", far["buyer_id"]]:
        assert bid not in shown, bid
    assert set(after) == {"crop", "week_start", "within_km", "home_mandi", "buyers", "by_kind", "quantity_qtl",
                          "includes_simulated"}


# ------------------------------------------------------------------ what he hears


def _lines(v):
    return [e for e in v["events"] if e["type"] == "said" and e["actor"] == "agent"]


@pytest.mark.parametrize("lang", ["kn", "te", "hi"])
def test_the_line_is_said_once_before_the_question_with_the_right_counts(st, lang):
    v, _ = st.list_lot(lang=lang)
    seen = next(e["data"] for e in v["events"] if e["type"] == "demand_seen")
    said = _lines(v)
    assert len(said) == 2  # the demand line, then the read-back with its one question, unchanged
    line, consent = said[0]["data"], said[1]["data"]
    s, en = demand_line(seen, lang)
    assert line["text"] == s and line["en"] == en and line["lang"] == lang
    assert SCRIPTS[lang].search(s) and not re.search("[A-Za-z]{2,}", s), s
    assert get(lang).crops["maize"] in s and "60" in s
    nums = [int(x) for x in re.findall(r"\d+", s) if x != "60"]
    assert nums[0] == seen["buyers"] and sorted(nums[1:]) == sorted(seen["by_kind"].values()), (s, seen)
    assert sum(seen["by_kind"].values()) == seen["buyers"] > 0
    assert consent["en"].endswith(MSG._e("consent_ask"))  # the read-back and its question, still last
    assert v["last_message"] == consent["text"]


@pytest.mark.parametrize("lang", ["kn", "te", "hi"])
def test_each_kind_is_said_in_the_farmers_words(lang):
    s, en = demand_line({"crop": "maize", "within_km": 60.0, "buyers": 7,
                         "by_kind": {"trader": 2, "processor": 1, "fpo": 1, "bulk": 1, "retailer": 2}}, lang)
    assert en == ("This week 7 buyers within 60 km need maize: 2 yard traders, 1 mill, 1 farmers' company, "
                  "1 bulk buyer, 2 stores. Prices come only in the sealed bids.")
    for key in ("demand_trader_n", "demand_processor_1", "demand_fpo_1", "demand_bulk_1", "demand_retailer_n"):
        assert get(lang).messages[key].replace("{n}", "") .strip() in s, (lang, key, s)
    one, en1 = demand_line({"crop": "onion", "within_km": 60.0, "buyers": 1, "by_kind": {"retailer": 1}}, lang)
    assert en1 == "This week 1 buyer within 60 km needs onion: 1 store. Prices come only in the sealed bids."
    assert get(lang).crops["onion"] in one


@pytest.mark.parametrize("lang", ["kn", "te", "hi"])
def test_when_nobody_needs_it_he_hears_one_honest_line_and_the_buyers_are_still_asked(st, lang, monkeypatch):
    s, en = demand_line(summarize([], "tur", "Davangere", date(2026, 12, 16)), lang)
    assert en == "No buyer within 60 km has posted a need for tur this week. I will still ask all nearby buyers."
    assert get(lang).crops["tur"] in s and SCRIPTS[lang].search(s)
    # in a real case: no simulated and no posted need at all this week
    monkeypatch.setattr(BuyerNetwork, "standing_needs", lambda self, wk: [])
    v, me = st.list_lot(lang=lang, cluster=f"Z{lang}")
    seen = next(e["data"] for e in v["events"] if e["type"] == "demand_seen")
    assert seen["buyers"] == 0 and seen["by_kind"] == {}
    assert _lines(v)[0]["data"]["en"] == ("No buyer within 60 km has posted a need for maize this week. I will still "
                                          "ask all nearby buyers.")
    v = st.c.post(f"/api/cases/{v['case_id']}/reply", json={"intent": "yes"}, headers=me).json()
    assert v["state"] == "bidding" and any(e["type"] == "bids_invited" for e in v["events"])


def test_the_new_code_holds_no_farmer_language_text_and_the_blocks_sit_at_the_end():
    for path in ("src/bele/agent/demand_line.py", "src/bele/domain/demand.py"):
        assert not ANY_FARMER_SCRIPT.search((ROOT / path).read_text(encoding="utf-8")), path
    for code in ("kn", "te", "hi", "en"):
        text = (ROOT / "src" / "bele" / "lang" / f"{code}.py").read_text(encoding="utf-8")
        assert text.count("# --- demand view ---") == 1, code
        assert "demand_" not in text.split("# --- demand view ---")[0], code
    for code in LANGUAGES:
        assert {k for k in get(code).messages if k.startswith("demand_")} == \
               {k for k in MSG.en_messages() if k.startswith("demand_")}
    review = (ROOT / "docs" / "LANG_REVIEW.md").read_text(encoding="utf-8")
    assert "`demand_line_n`" in review and "Hasiru Mart (Davangere store)" in review


# ------------------------------------------------------------------ the retailer kind


def test_retailer_is_a_kind_the_cafe_registers_and_the_stores_buy_vegetables_only(st):
    assert "retailer" in C.BUYER_KINDS and "retailer" in st.c.get("/api/meta").json()["buyer_kinds"]
    r = st.register("Basavanagudi Fresh Store", "retailer", crops=["tomato"])
    assert r.status_code == 200 and r.json()["kind"] == "retailer" and r.json()["crops"] == ["tomato"]
    me = st.c.get("/api/buyer/me", headers={"authorization": f"Bearer {r.json()['buyer_key']}"}).json()
    assert me["kind"] == "retailer" and me["crops"] == ["tomato"]
    stores = [b for b in BUYERS if b.kind == "retailer"]
    assert len(stores) == 2 and all(set(b.crops) == set(C.RETAILER_CROPS) for b in stores)
    net = BuyerNetwork(2026, FailurePlan(), PB)
    tomato_bids = 0
    for i in range(30):
        for crop in ("maize", "ragi", "tur"):
            res = net.invite(f"L{i:08X}", 1, crop, 20, "Davangere", C.INVITE_RADIUS_KM)
            assert not {"B14", "B15"} & set(res["invited"]), crop
        res = net.invite(f"L{i:08X}", 1, "tomato", 20, "Davangere", C.INVITE_RADIUS_KM)
        assert "B14" in res["invited"]  # the Davangere store; the Shivamogga one is 92 km off, outside the first ring
        tomato_bids += sum(b["buyer_id"] == "B14" for b in res["bids"])
    assert tomato_bids > 10
    for code in ("te", "hi", "kn"):
        for b in stores:
            local = MSG.names(b.name, code)
            assert SCRIPTS[code].search(local) and not re.search("[A-Za-z]{3,}", local), (code, local)


# ------------------------------------------------------------------ the maize market is unchanged

# Recorded on main 984ae8b, BEFORE the stores and the demand line were added: ten seeded maize lots listed through
# the API (BELE_DEMO_IDS=694), bids closed, the full ranking as (buyer, price a quintal, paise reaching his hand).
# Do not re-record: if a figure moves, find what drew from the bid streams.
MAIZE_LOTS = [("Davangere", 20, True), ("Davangere", 35, False), ("Harihara", 12, False), ("Honnali", 50, True),
              ("Shimoga", 25, False), ("Shikaripura", 8, False), ("H.B. Halli", 80, False),
              ("Harappana Halli", 20, True), ("Davangere", 60, False), ("Honnali", 15, False)]
MAIZE_RECORDED = {
    "LB3F96A64": [("B08", 1610.0, 1450000), ("B01", 1605.0, 1440000), ("B02", 1525.0, 1430000), ("B07", 1490.0, 1360000), ("B03", 1540.0, 1250700), ("B10", 1530.0, 1230700)],
    "L47569C62": [("B01", 1630.0, 5555000), ("B07", 1580.0, 5530000), ("B08", 1545.0, 5257500), ("B10", 1490.0, 5005700)],
    "LB1D4AF20": [("B07", 1545.0, 1854000), ("B01", 1595.0, 1764000), ("B03", 1540.0, 1654700), ("B10", 1495.0, 1600700)],
    "L7378F565": [("B02", 1615.0, 6455000), ("B04", 1585.0, 6305000), ("B01", 1570.0, 6020700), ("B08", 1550.0, 5920700), ("B09", 1520.0, 5980000), ("B10", 1500.0, 5730000), ("B05", 1475.0, 5573600)],
    "L4A3C248B": [("B04", 1635.0, 4087500), ("B10", 1610.0, 3829500), ("B09", 1550.0, 3875000), ("B03", 1575.0, 3742000), ("B05", 1505.0, 3530500)],
    "LCECC6C7F": [("B04", 1580.0, 1264000), ("B09", 1530.0, 1224000), ("B05", 1695.0, 1206000), ("B03", 1530.0, 1042600), ("B10", 1500.0, 1018600)],
    "LF5ABAF5B": [("B06", 1580.0, 12340000), ("B02", 1545.0, 12360000), ("B01", 1610.0, 12201600), ("B07", 1505.0, 12040000), ("B08", 1560.0, 11801600)],
    "LB613920B": [("B07", 1585.0, 1550000), ("B06", 1630.0, 1444500), ("B08", 1595.0, 1369000)],
    "L41CE9D83": [("B08", 1615.0, 9540000), ("B01", 1595.0, 9420000), ("B10", 1590.0, 9330700), ("B03", 1570.0, 9210700), ("B02", 1510.0, 9060000), ("B07", 1505.0, 9030000)],
    "L5C1A2F3C": [("B02", 1595.0, 2392500), ("B09", 1540.0, 2310000), ("B10", 1610.0, 2265000), ("B08", 1620.0, 2220700), ("B01", 1615.0, 2213200), ("B03", 1575.0, 2212500), ("B05", 1585.0, 2196100)],
}
DUES = {"trader_id": "T01", "trader_name": "Manjunath", "principal_rupees": 15000, "rate_pa": 0.24,
        "days_outstanding": 120}


def test_the_maize_market_is_the_one_recorded_before_the_stores_were_added(st):
    cids = []
    for i, (mandi, qty, dues) in enumerate(MAIZE_LOTS):
        v, me = st.list_lot(qty=qty, mandi=mandi, cluster=f"V{i}", dues=DUES if dues else None)
        v = st.c.post(f"/api/cases/{v['case_id']}/reply", json={"intent": "yes"}, headers=me).json()
        if v["pending"] and v["pending"]["kind"] == "tell_trader":
            st.c.post(f"/api/cases/{v['case_id']}/reply", json={"intent": "no"}, headers=me).raise_for_status()
        cids.append(v["case_id"])
    for _ in range(2):  # the H.B. Halli lot widens once
        st.c.post("/api/demo/advance", json={"minutes": 300}, headers=st.demo).raise_for_status()
    agent = st.c.app.state.agent
    got = {cid: [(r["buyer_id"], r["price_per_qtl"], r["in_hand_paise"]) for r in agent.view(cid).ranking]
           for cid in cids}
    assert got == MAIZE_RECORDED


# ------------------------------------------------------------------ a tomato lot, the fast path


def test_a_tomato_lot_runs_the_fast_path_to_paid_with_a_store_among_the_bidders(st):
    v, me = st.list_lot(crop="tomato", cluster="Tomato-1")
    cid = v["case_id"]
    assert any(e["type"] == "demand_seen" and e["data"]["crop"] == "tomato" for e in v["events"])
    seen, ranking = [], None
    for _ in range(40):
        v = st.c.get(f"/api/cases/{cid}", headers=me).json()
        if v["terminal"]:
            break
        p = v["pending"] or {}
        kind = p.get("kind")
        seen.append(kind or v["state"])
        if kind in ("consent", "confirm", "payout"):
            st.c.post(f"/api/cases/{cid}/reply", json={"intent": "yes"}, headers=me).raise_for_status()
        elif kind == "choose":
            ranking = v["ranking"]
            assert p.get("store") is None  # no warehouse option for a crop that does not keep
            st.c.post(f"/api/cases/{cid}/reply", json={"intent": "choose_option", "option": 1}, headers=me).raise_for_status()
        else:
            st.c.post("/api/demo/advance", json={"minutes": 720}, headers=st.demo).raise_for_status()
    assert v["state"] == "paid", seen
    assert {"consent", "choose", "confirm", "payout"} <= set(seen)
    assert any(r["buyer_kind"] == "retailer" for r in ranking), ranking  # a store bid in the same sealed round
    types = [e["type"] for e in v["events"]]
    assert "warehouse_booked" not in types and "truck_booked" in types and "paid_out" in types
    assert types.index("funds_received") < types.index("truck_booked") if "funds_received" in types else True
    assert not (v.get("recommendation") or {}).get("store_available")
    assert not any("warehouse" in (e["data"].get("en") or "").lower() for e in _lines(v))
