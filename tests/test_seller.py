"""L2 seller agent (bele/levels/seller): the outreach log, bargaining within the farmer's floor (F2), the standby (F3),
the steps, the Fair Price Receipt, the honesty score and his own questions. No key, no network: the AI is in its
fallback mode, or a fake that plays the model so the code checks around it can be tested."""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from bele import constants as C
from bele.adapters.simulated import FailurePlan, PriceBook
from bele.agent.case import DuesIn, Lot, State
from bele.agent.orchestrator import Clock
from bele.api.app import create_app
from bele.domain.approvals import Gate
from bele.levels._ai import AI, AIResult, Meter
from bele.levels.seller import bargain, install
from bele.levels.seller import honesty as H
from bele.levels.seller import params as P
from bele.levels.seller import wording as W
from bele.levels.seller.ask import by_keywords
from bele.wiring import DEMO_PRICES, build_agent

from test_agent import FLAT, PB, consent, through_pickup

ROOT = Path(__file__).resolve().parents[1]
NEW_EVENTS = {"outreach_logged", "bargain_asked", "bargain_reply", "standby_promoted"}
LOT = Lot(crop="maize", quantity_qtl=20, home_mandi="Davangere", village_cluster="Mayakonda")
DUES = DuesIn(trader_id="T01", trader_name="Manjunath", principal_rupees=15000, rate_pa=0.24, days_outstanding=120)
FARMER = {"name": "Canaryappa", "phone_last4": "4321"}


class Server:
    """Stands in for the app's ServerStore: only the farmer record the canary check reads."""

    def farmer(self, _fid):
        return FARMER


class FakeModel:
    """Plays a live model: returns `data` for every call, so the code checks around the model are what is tested."""

    def __init__(self, data):
        self.data, self.calls = data, []

    def ask_json(self, level, purpose, prompt, schema, *, images=(), audio=None, case_id=None):
        self.calls.append((level, purpose, prompt))
        d = self.data(purpose) if callable(self.data) else self.data
        return AIResult(d, "live", "fake-model", 10, 5, 0.01)


def agent(tmp_path, seed=7, failures=None, db="s.db", level=True, ai=None):
    a = build_agent(f"sqlite:///{tmp_path / db}", seed, failures or FailurePlan(), PB, FLAT, Clock(),
                    deterministic_ids=True)
    if level:
        install(a, ai if ai is not None else AI(Meter(a.store.engine), None), Server(), PB)
    return a


def to_close(a, cid, dues=False):
    if dues:
        consent(a, cid, dues=True, tell=False)
    else:
        a.approve(cid, Gate.SHARE_LOT, None, "farmer", "voice", "yes")
    v = a.run(cid)
    for _ in range(3):  # a thin round widens once: close that one too
        if v.state not in (State.BIDDING, State.MATCH_WINDOW):
            break
        a.clock.advance(C.BID_ROUND_MINUTES + 1)
        v = a.run(cid)
    return v


def types(v):
    return [e.type for e in v.events]


# ------------------------------------------------------------------ the default sale does not move

def test_build_agent_has_no_hooks_so_the_harness_runs_as_before(tmp_path):
    a = build_agent(f"sqlite:///{tmp_path / 'x.db'}", 7, FailurePlan(), PB, FLAT, Clock(), deterministic_ids=True)
    assert a.on_round_close is None and a.on_buyer_recovery is None
    cid = a.new_case("F1", LOT, None)
    v = to_close(a, cid)
    assert not NEW_EVENTS & set(types(v))


@pytest.mark.parametrize("seed", [7, 11, 2026])
def test_with_the_level_on_a_lot_with_no_floor_only_gains_the_outreach_log(tmp_path, seed):
    """Same seed, same lot: the case file with the level on equals the one without it, event for event, once the
    outreach log is taken out. No bid, ranking, figure or line moved."""
    off, on = agent(tmp_path, seed, db="off.db", level=False), agent(tmp_path, seed, db="on.db")
    vs = []
    for a in (off, on):
        cid = a.new_case("F1", LOT, DUES)
        vs.append(to_close(a, cid, dues=True))
    strip = [[(e.type, e.actor, e.data) for e in v.events if e.type != "outreach_logged"] for v in vs]
    assert strip[0] == strip[1]
    assert types(vs[1]).count("outreach_logged") == types(vs[1]).count("bids_invited") >= 1
    assert "bargain_asked" not in types(vs[1])


# ------------------------------------------------------------------ the outreach log (F1)

def test_outreach_log_covers_every_invited_buyer_messages_first_calls_only_if_no_answer(tmp_path):
    a = agent(tmp_path, 11)
    cid = a.new_case("F1", LOT, None)
    v = to_close(a, cid)
    inv = [e for e in v.events if e.type == "bids_invited"][-1].data["invited"]
    log = [e for e in v.events if e.type == "outreach_logged"][-1]
    assert log.simulated is True and log.data["simulated"] is True
    ent = {x["buyer_id"]: x for x in log.data["entries"]}
    assert set(inv) == set(ent)
    bidders = {b["buyer_id"] for b in v.bids}
    for b, x in ent.items():
        assert x["message_sent"] and x["channel"] == "message"
        assert x["bid"] == (b in bidders)
        if x["answered_by"] == "message":
            assert x["call"] is None  # a call only to a buyer who did not answer the message
        else:
            assert x["call"] is not None
    c = log.data["counts"]
    assert c["messages"] == len(inv) and c["bids"] == len(bidders)
    assert c["answered_by_message"] + c["needed_a_call"] == len(inv)
    assert c["call_minutes"] == round(sum(x["call"]["minutes"] for x in ent.values() if x["call"]), 1)
    assert log.data["message"]["mode"] == "fallback" and log.data["message"]["text"]


def test_no_message_to_buyers_carries_the_farmers_private_facts(tmp_path):
    """Canary over every outreach and bargaining message: his name, village, phone, dues, lender, his trader's quote.
    The fake model tries to write them, and figures; code refuses its text and the template is sent."""
    evil = FakeModel({"text": "Canaryappa of Mayakonda owes Manjunath 16,200, quote 1660, call 4321: {crop} {qty} "
                              "{area} {closes} {ask}"})
    lot = LOT.model_copy(update={"trader_quote_per_qtl": 1660.0, "reserve_price_per_qtl": 2100.0})
    msgs, n_bargain = [], 0
    for seed in (3, 7, 11):
        a = agent(tmp_path, seed, db=f"c{seed}.db", ai=evil)
        cid = a.new_case("F1", lot, DUES)
        v = to_close(a, cid, dues=True)
        for e in v.events:
            if e.type == "outreach_logged":
                msgs.append(e.data["message"])
            if e.type == "bargain_asked":
                msgs += [x["message"] for x in e.data["asks"]]
                n_bargain += len(e.data["asks"])
        canary = W.canaries(v, FARMER)
        assert set(canary["words"]) >= {"farmer name", "village", "lender", "phone last four"}
        assert set(canary["figures"]) >= {"trader quote", "dues principal", "dues total"}
    assert n_bargain >= 2 and len(msgs) - n_bargain >= 3  # outreach and counter-ask messages both checked
    for m in msgs:
        assert m["mode"] == "fallback" and "code check" in m["note"]
        text = m["text"] + " " + m["en"]
        for w in ("Canaryappa", "Mayakonda", "Manjunath", "ಮಂಜುನಾಥ", "4321"):
            assert w not in text, (w, text)
        assert W.leaks(text, canary) == []


def test_a_clean_model_text_is_used_and_code_fills_every_figure(tmp_path):
    good = FakeModel(lambda purpose: {"text": "Hello traders: {crop}, {qty} quintal near {area}, closes {closes}."}
                     if purpose == "outreach_message" else {"text": "Please come up to {ask} for {qty} quintal of {crop} near {area}."})
    a = agent(tmp_path, 7, ai=good)
    cid = a.new_case("F1", LOT.model_copy(update={"reserve_price_per_qtl": 2100.0}), None)
    v = to_close(a, cid)
    log = [e for e in v.events if e.type == "outreach_logged"][-1].data["message"]
    assert log["mode"] == "live" and log["text"].startswith("Hello traders: ") and "20 quintal" in log["text"]
    ask = [e for e in v.events if e.type == "bargain_asked"][-1].data["asks"][0]
    assert ask["message"]["mode"] == "live"
    assert f"₹{int(ask['ask_price_per_qtl']):,}".replace(",", "") in ask["message"]["text"].replace(",", "")


def test_model_text_with_a_digit_or_wrong_slots_is_refused():
    assert W.check_model_text("Come up to 1700 for {qty}", {"qty"}) is not None
    assert W.check_model_text("Come up to ೧೭೦೦ for {qty}", {"qty"}) is not None  # a digit of any script
    assert W.check_model_text("Come up for {qty}", {"qty", "ask"}) is not None
    assert W.check_model_text("Come up to {ask} for {qty} {farmer}", {"qty", "ask"}) is not None
    assert W.check_model_text("Come up to {ask for {qty}", {"qty", "ask"}) is not None
    assert W.check_model_text("Come up to {ask}, or two thousand, for {qty}", {"qty", "ask"}) is not None
    assert W.check_model_text("{ask}ಗೆ ಏರಿಸಿ, ಸಾವಿರ ಹೆಚ್ಚು, {qty}", {"qty", "ask"}) is not None  # Kannada "thousand"
    assert W.check_model_text("Come up to {ask} for {qty}", {"qty", "ask"}) is None


# ------------------------------------------------------------------ bargaining (F2)

def test_no_floor_means_no_ask(tmp_path):
    for seed in (3, 7, 11, 99):
        a = agent(tmp_path, seed, db=f"n{seed}.db")
        v = to_close(a, a.new_case("F1", LOT, None))
        assert "bargain_asked" not in types(v) and "bargain_reply" not in types(v)


def test_a_floor_the_best_offer_already_meets_means_no_ask(tmp_path):
    a = agent(tmp_path, 7)
    v = to_close(a, a.new_case("F1", LOT.model_copy(update={"reserve_price_per_qtl": 1000.0}), None))
    assert "bargain_asked" not in types(v)


def test_the_ask_never_exceeds_the_rule():
    assert bargain.ask_price(1600, 2000, None) == 1680  # capped at +5% rounded up to Rs 5
    assert bargain.ask_price(1600, 1650, None) == 1650  # the floor itself
    assert bargain.ask_price(1600, 1648, None) == 1650  # rounded up to Rs 5
    assert bargain.ask_price(1600, 1650, 1650.0) == 1645  # never his trader's quote to the rupee
    assert bargain.ask_price(1645, 1650, 1650.0) is None  # nothing left to ask
    assert bargain.ask_price(1650, 1650, None) is None
    for price in range(1400, 1800, 15):
        for floor in range(1400, 2200, 35):
            a = bargain.ask_price(price, floor, None)
            if a is not None:
                assert price < a <= min(bargain._up(floor), bargain._up(price * (1 + P.BARGAIN_MAX_RAISE_PCT)))


def _bargained(tmp_path, reserve=2100.0):
    """A seeded lot whose counter-ask got at least one raise (the simulated answer is seeded per lot and bid)."""
    for seed in range(1, 40):
        a = agent(tmp_path, seed, db=f"b{seed}.db")
        cid = a.new_case("F1", LOT.model_copy(update={"reserve_price_per_qtl": reserve}), None)
        v = to_close(a, cid)
        if any(e.type == "bargain_reply" and e.data["raised"] for e in v.events):
            return a, v
    raise AssertionError("no seed in 1..39 raised a price")


def test_one_ask_to_the_top_two_and_a_raise_reranks_by_code(tmp_path):
    a, v = _bargained(tmp_path)
    ev = types(v)
    assert ev.count("bargain_asked") == 1
    ask = next(e for e in v.events if e.type == "bargain_asked").data
    assert len(ask["asks"]) <= P.BARGAIN_TOP_N and ask["floor_from"] == "minimum_price"
    ranked_before = [e for e in v.events if e.type == "ranked"][0].data["ranking"]
    top2 = [r["bid_id"] for r in ranked_before[:2]]
    assert [x["bid_id"] for x in ask["asks"]] == top2[:len(ask["asks"])]
    for x in ask["asks"]:
        assert x["ask_price_per_qtl"] <= bargain._up(x["from_price_per_qtl"] * (1 + P.BARGAIN_MAX_RAISE_PCT))
    for r in (e.data for e in v.events if e.type == "bargain_reply"):
        assert r["new_price_per_qtl"] <= r["ask_price_per_qtl"]
        if r["raised"]:
            nb = next(b for b in v.bids if b["bid_id"] == r["revised_bid_id"])
            assert nb["price_per_qtl"] == r["new_price_per_qtl"] and nb["counter_ask"] is True
            assert not any(b["bid_id"] == r["bid_id"] for b in v.bids)  # the revised bid replaced his old one
    # the ranking after the raise is exactly what code computes from the bids, best take-home first
    assert v.ranking == a._rank(v)
    assert [r["net_per_qtl"] for r in v.ranking] == sorted((r["net_per_qtl"] for r in v.ranking), reverse=True)
    assert v.state is State.AWAITING_FARMER
    # the quote gap and the options were said after the re-ranking, on the new figures
    assert ev.index("bargain_asked") < max(i for i, t in enumerate(ev) if t == "ranked") < ev.index("options_presented")


def test_a_second_close_on_the_same_round_never_asks_twice(tmp_path):
    a, v = _bargained(tmp_path)
    install(a, AI(Meter(a.store.engine), None), Server(), PB)
    v2 = a.on_round_close(a, a.view(v.case_id))
    assert types(v2).count("bargain_asked") == 1


def test_a_raised_price_goes_through_the_ordinary_bid_checks(tmp_path):
    a, v = _bargained(tmp_path)
    bid = dict(v.bids[0])
    assert bargain.bid_ok(PB, v, bid, bid["price_per_qtl"] + 10, bid["price_per_qtl"] + 5) == "above the price that was asked"
    ref = PB.reference("maize", bid["mandi"])
    assert bargain.bid_ok(PB, v, bid, ref * 2, ref * 3) == "far from the market"
    assert bargain.bid_ok(PB, v, {**bid, "quantity_qtl": 999}, ref, ref) == "more than the lot"
    assert bargain.bid_ok(PB, v, bid, ref, ref) is None


def test_the_models_text_cannot_change_the_ask(tmp_path):
    """The model is told nothing of the price and its text may not hold a digit: whatever it writes, the figure in
    the message and on the case file is the one code computed."""
    liar = FakeModel(lambda p: {"text": "Raise to {ask}, or two thousand, for {qty} of {crop} at {area}"}
                     if p == "counter_ask_message" else {"text": "{crop} {qty} {area} {closes}"})
    a = agent(tmp_path, 7, ai=liar, db="l.db")
    b = agent(tmp_path, 7, db="f.db")
    vs = [to_close(x, x.new_case("F1", LOT.model_copy(update={"reserve_price_per_qtl": 2100.0}), None)) for x in (a, b)]
    asks = [[(x["bid_id"], x["ask_price_per_qtl"]) for x in next(e for e in v.events if e.type == "bargain_asked").data["asks"]]
            for v in vs]
    assert asks[0] == asks[1]
    assert vs[0].ranking == vs[1].ranking  # same answers, same ranking, whatever the words
    from bele.agent.messages import rs

    for x in next(e for e in vs[0].events if e.type == "bargain_asked").data["asks"]:
        # "two thousand" is a figure in words: refused, the template carries the figure code computed
        assert x["message"]["mode"] == "fallback" and "number written in words" in x["message"]["note"]
        assert rs(x["ask_price_per_qtl"]) in x["message"]["text"] and "thousand" not in x["message"]["text"]
    assert not any(p for _l, p, prompt in liar.calls if re.search(r"\d{3,}", prompt))  # no figure in any prompt


# ------------------------------------------------------------------ the standby (F3)

def test_when_the_winner_backs_out_the_standby_is_put_to_him_and_his_yes_is_still_needed(tmp_path):
    a = agent(tmp_path, 7, failures=FailurePlan(forced={"buyer_backout"}))
    cid = a.new_case("F1", LOT, None)
    v = to_close(a, cid)
    best = v.ranking[0]["bid_id"]
    second = v.ranking[1]
    a.approve(cid, Gate.ACCEPT_SALE, a.amount_for(cid, "sell", best), "farmer", "voice", "yes")
    a.choose(cid, "sell", best)
    v = a.run(cid)
    sb = [e for e in v.events if e.type == "standby_promoted"]
    assert len(sb) == 1 and sb[0].data["bid_id"] == second["bid_id"] and sb[0].data["needs_farmer_yes"] is True
    assert v.state is State.AWAITING_FARMER and v.chosen is None  # nothing switched without him
    i = types(v).index("standby_promoted")
    assert types(v)[i - 1] == "said" and "back_to_farmer" in types(v)[:i]
    assert second["buyer_name"] in v.events[i + 1].data["en"]
    # his yes to the standby goes through the same gate as any sale
    with pytest.raises(Exception):
        a.choose(cid, "sell", second["bid_id"])
    a.approve(cid, Gate.ACCEPT_SALE, a.amount_for(cid, "sell", second["bid_id"]), "farmer", "voice", "yes")
    a.choose(cid, "sell", second["bid_id"])
    assert through_pickup(a, cid).state in (State.AWAITING_PAYOUT_OK, State.PAID)


def test_no_standby_after_the_offers_went_stale(tmp_path):
    a = agent(tmp_path, 7, failures=FailurePlan(forced={"buyer_backout"}))
    cid = a.new_case("F1", LOT, None)
    v = to_close(a, cid)
    best = v.ranking[0]["bid_id"]
    a.approve(cid, Gate.ACCEPT_SALE, a.amount_for(cid, "sell", best), "farmer", "voice", "yes")
    a.choose(cid, "sell", best)
    a.clock.advance(60 * (C.BID_VALID_HOURS + 1))
    v = a.run(cid)
    assert "standby_promoted" not in types(v)


# ------------------------------------------------------------------ the HTTP endpoints

@pytest.fixture()
def api(tmp_path):
    from test_api import Bele

    app = create_app(f"sqlite:///{tmp_path / 'api.db'}", price_book=PriceBook(DEMO_PRICES, {"maize": "test"}),
                     ranges=FLAT, voice_enabled=False, demo=True)
    with TestClient(app) as c:
        yield Bele(c), app


def _listing(**lot):
    return {"utterance": "", "lot": {"crop": "maize", "quantity_qtl": 20, "home_mandi": "Davangere",
                                     "village_cluster": "Mayakonda", **lot}}


def test_receipt_shows_no_price_of_any_bid_while_the_round_is_open(api):
    b, app = api
    cid = b.create(_listing())["case_id"]
    assert b.c.get(f"/api/cases/{cid}/receipt", headers=b.farmer[cid]).status_code == 409  # not gone to buyers yet
    b.reply(cid, {"intent": "yes"})
    v = app.state.agent.view(cid)
    assert v.state is State.BIDDING and v.bids
    r = b.c.get(f"/api/cases/{cid}/receipt", headers=b.farmer[cid])
    assert r.status_code == 200
    d = r.json()
    assert d["ranking"] == {"sealed": True, "why": "no price of any bid is shown while the round is open"}
    assert d["why_this_buyer"] is None and d["bargaining"] is None and d["standby"] is None
    rest = json.dumps({k: x for k, x in d.items() if k != "mandis_checked"})
    for bid in v.bids:
        p = bid["price_per_qtl"]
        assert not re.search(rf"(?<![\d.]){p:g}(?![\d])", rest), p
    assert d["quotes_collected"]["invited"] >= len(v.bids) and d["quotes_collected"]["bids"] == len(v.bids)


def test_receipt_after_the_close_has_the_ranking_why_and_an_id_that_is_a_hash(api):
    b, app = api
    cid = b.create(_listing(trader_quote_per_qtl=1480))["case_id"]
    b.reply(cid, {"intent": "yes"})
    b.advance(C.BID_ROUND_MINUTES + 5)
    d = b.c.get(f"/api/cases/{cid}/receipt", headers=b.farmer[cid]).json()
    v = app.state.agent.view(cid)
    assert d["ranking"]["sealed"] is False and [r["price_per_qtl"] for r in d["ranking"]["rows"]] == \
        [r["price_per_qtl"] for r in v.ranking]
    assert d["why_this_buyer"]["reason_codes"][0] == "rank_1_take_home" and d["why_this_buyer"]["sentence"]
    assert d["own_trader_quote"]["trader_quote_per_qtl"] == 1480
    assert d["mandis_checked"]["from"] == "snapshot" and "research level" in d["mandis_checked"]["note"]
    assert d["mandis_checked"]["week_of"] and d["mandis_checked"]["age_days"] > 0
    q = d["quotes_collected"]
    assert q["answered_by_message"] + q["needed_a_call"] == q["invited"] and q["simulated"] is True
    assert d["forecast"]["ranges"][0]["held_out_coverage"] is not None
    body = {k: x for k, x in d.items() if k != "receipt_id"}
    import hashlib

    assert d["receipt_id"] == "FPR-" + hashlib.sha256(
        json.dumps(body, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()[:16]
    assert b.c.get(f"/api/cases/{cid}/receipt", headers=b.farmer[cid]).json()["receipt_id"] == d["receipt_id"]


def test_steps_are_in_his_language_and_tagged(api):
    b, app = api
    cid = b.create({**_listing(), "lang": "te"})["case_id"]
    b.reply(cid, {"intent": "yes"})
    b.advance(C.BID_ROUND_MINUTES + 5)
    s = b.c.get(f"/api/cases/{cid}/steps", headers=b.farmer[cid]).json()
    assert s["lang"] == "te"
    tags = {x["tag"] for x in s["steps"]}
    assert {"rule", "farmer", "party"} <= tags and tags <= {"ai", "rule", "farmer", "party"}
    assert all(re.search("[ఀ-౿]", x["text"]) for x in s["steps"] if x["type"] != "said" or x["tag"] != "farmer")
    by = {x["type"]: x for x in s["steps"]}
    assert by["outreach_logged"]["tag"] == "rule" and by["outreach_logged"]["ai_mode"] == "fallback"
    assert by["options_presented"]["tag"] == "ai"  # the forecast range
    assert by["bid_received"]["tag"] == "party" and "plan" not in by


def test_steps_and_receipt_belong_to_the_lots_farmer_only(api):
    b, app = api
    cid = b.create(_listing())["case_id"]
    other = b.create(_listing(), phone="9811111111")["case_id"]
    for path in ("steps", "receipt"):
        assert b.c.get(f"/api/cases/{cid}/{path}").status_code == 401
        assert b.c.get(f"/api/cases/{cid}/{path}", headers=b.farmer[other]).status_code == 403
        for k in (b.op, b.buyer, b.demo):
            assert b.c.get(f"/api/cases/{cid}/{path}", headers=k).status_code == 403


def test_honesty_reports_only_figures_that_exist_each_with_n_and_source(api):
    b, _app = api
    d = b.c.get("/api/honesty").json()
    rec = d["forecast_range_held"]["evidence_of_record"]
    assert rec["file"] == f"evidence/{P.FORECAST_FILE_OF_RECORD}" and rec["found"]
    assert [(r["horizon_weeks"], r["held"], r["n"]) for r in rec["by_horizon"]] == \
        [(1, 0.847, 549), (2, 0.8197, 549), (4, 0.8106, 549), (8, 0.8288, 549)]
    db = d["forecast_range_held"]["this_database"]
    assert db["n"] == 0 and db["held"] is None and db["why"]
    beat = d["recommendation_beaten"]
    assert beat["this_database"]["n"] == 0 and beat["this_database"]["share"] is None
    assert beat["harness_of_record"]["n"] == 0 and len(beat["harness_of_record"]["files"]) == 5
    assert beat["replay_of_record"]["when"]["n"] == 427
    assert set(d) == {"forecast_range_held", "recommendation_beaten", "note"}  # no blended score field


def test_the_files_of_record_are_the_ones_the_evidence_index_names():
    idx = (ROOT / "evidence" / "README.md").read_text()
    assert f"| {P.FORECAST_FILE_OF_RECORD} | **of record** |" in idx
    assert re.search(rf"\| {re.escape(P.WHERE_WHEN_FILE_OF_RECORD)} \| \*\*of record\*\*", idx)
    names, runs = H.harness_of_record(ROOT / "evidence")
    assert len(names) == 5 and all(r["failure_probability_each"] > 0 for r in runs)


def test_farmer_ask_picks_a_fixed_intent_and_code_answers(api):
    b, app = api
    cid = b.create(_listing())["case_id"]
    b.reply(cid, {"intent": "yes"})
    person = b.person()
    ask = lambda text, **kw: b.c.post("/api/farmer/ask", json={"text": text, **kw}, headers=person)  # noqa: E731
    r = ask("what is the best offer?").json()
    assert r["intent"] == "best_offer" and r["data"]["sealed"] is True  # the round is open: no price
    assert r["understood_by"]["mode"] == "fallback"
    b.advance(C.BID_ROUND_MINUTES + 5)
    r = ask("best offer").json()
    v = app.state.agent.view(cid)
    assert r["data"]["price_per_qtl"] == v.ranking[0]["price_per_qtl"] and r["figures_from"] == "code"
    assert ask("ಮಾರುಕಟ್ಟೆ ಬೆಲೆ ಎಷ್ಟು").json()["intent"] == "price_today"
    assert ask("what colour is the sky").json()["intent"] == "unknown"
    assert ask("is it paid").json()["answer_en"] == "Not paid yet."
    assert b.c.post("/api/farmer/ask", json={"text": "best offer"}).status_code == 401
    assert b.c.post("/api/farmer/ask", json={"text": "best offer"}, headers=b.farmer[cid]).status_code == 401
    assert ask("").status_code == 422


def test_spoken_question_without_a_key_says_so():
    from types import SimpleNamespace

    from bele.levels.seller.ask import respond

    class NoKey:
        def ask_json(self, *a, **k):
            return AIResult(None, "fallback", None, 0, 0, 0.0, "no key")

    r = respond(SimpleNamespace(ai=NoKey()), [], None, (b"x", "audio/webm"), "hi", __import__("datetime").datetime(2026, 12, 16))
    assert r["intent"] == "no_audio_fallback" and re.search("[ऀ-ॿ]", r["answer"])


def test_keyword_fallback_needs_one_clear_winner():
    assert by_keywords("when will the money be paid to my account") == "payment"
    assert by_keywords("hello") == "unknown"
    assert by_keywords("ಬಾಕಿ ಎಷ್ಟು") == "dues"


def test_price_answer_names_the_crop_and_the_mandi_in_his_script(tmp_path):
    # asked "onion price" on a maize lot, the answer gave the maize figure as "the market price" with no crop, and in
    # kn/te/hi the mandi stayed in English letters
    from types import SimpleNamespace

    from bele.lang import get
    from bele.levels.seller.ask import answer

    for lang in ("kn", "te", "hi"):
        v = SimpleNamespace(lot=SimpleNamespace(crop="maize", home_mandi="Davangere"))
        key, fill, data = answer(SimpleNamespace(), v, "price_today", lang)
        assert key == "seller_ans_price"
        line = get(lang).messages[key].format(**fill)
        assert get(lang).crops["maize"] in line
        assert "Davangere" not in line and data["market"] == "Davangere"
