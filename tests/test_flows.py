"""Cafe agent flows (levels/flows): every step checked by code, a code rule for every step, proposals only, need-to-
know facts, operator-only runs, and the call list. The bad answers below are the kinds measured from real models
(docs/LYZR_FIT_2026-12-19.md: an invented figure, a nudge to "accept", Kannada on an English screen)."""

from __future__ import annotations

import json

import pytest

from bele.levels._ai import AIResult
from bele.levels.flows import defs as D
from bele.levels.flows.engine import run, text_problems
from test_api import CANARY_DUES, CANARY_NAME, CANARY_PHONE, b, consent, listing, to_options  # noqa: F401


class FakeAI:
    """Answers each purpose from a dict; a purpose not in it is the labelled fallback (no model)."""

    def __init__(self, answers: dict):
        self.answers, self.seen = answers, []

    def ask_json(self, level, purpose, prompt, schema, *, images=(), audio=None, case_id=None):
        self.seen.append((level, purpose, prompt))
        if purpose not in self.answers:
            return AIResult(None, "fallback", None, 0, 0, 0.0, "no key")
        return AIResult(self.answers[purpose], "live", "lyzr:openai/gpt-4o", 10, 5, 0.1)


FACTS = {"lots": [{"ref": "L1", "crop": "maize", "quantity_qtl": 20, "mandi": "Davangere",
                   "stage": "offers read out, waiting for the farmer's choice", "hours_in_stage": 9, "needs_cafe": None,
                   "allowed_actions": ["call_farmer", "none"], "farmer_language": "kn"},
                  {"ref": "L2", "crop": "maize", "quantity_qtl": 35, "mandi": "Honnali", "stage": "stopped",
                   "hours_in_stage": 2, "needs_cafe": "handed back to a person",
                   "allowed_actions": ["call_farmer", "open_case"], "farmer_language": "te"}],
         "prices": [{"crop": "maize", "mandi": "Davangere", "per_qtl": 1650, "as_of": "2017-06-12",
                     "avg_30d_per_qtl": 1600, "change_pct": 3.1, "trend": "up", "avg_window_days": 30, "source": "x"}],
         "actions": D.ACTIONS}
GOOD = {"flow_price_notes": {"notes": [{"crop": "maize", "mandi": "Davangere", "trend": "up",
                                        "line": "Maize at Davangere is Rs 1,650 a quintal (2017-06-12), 3.1% above its "
                                                "30-day average of Rs 1,600."}]},
        "flow_triage": {"items": [{"ref": "L2", "action": "call_farmer", "priority": 1, "why": "Handed back to a person."},
                                  {"ref": "L1", "action": "call_farmer", "priority": 2,
                                   "why": "He has not chosen an offer for 9 hours."}]},
        "flow_plan_lines": {"headline": "Two farmers to call today",
                            "lines": [{"ref": "L2", "text": "Call the Honnali farmer: his sale was handed back."},
                                      {"ref": "L1", "text": "Call the Davangere farmer about choosing an offer."}]}}


def test_good_answers_are_used_and_every_step_says_its_model():
    out = run(FakeAI(GOOD), "morning_run", D.MORNING, FACTS)
    assert [s["by"] for s in out["steps"]] == ["lyzr:openai/gpt-4o"] * 3
    assert out["state"]["plan"]["headline"] == "Two farmers to call today" and out["by_rule"] == 0


@pytest.mark.parametrize("purpose,bad,why", [
    ("flow_price_notes", {"notes": [{"crop": "maize", "mandi": "Davangere", "trend": "up",
                                     "line": "Maize is Rs 1,800 a quintal today."}]}, "a figure that is not in the facts"),
    ("flow_price_notes", {"notes": [{"crop": "maize", "mandi": "Davangere", "trend": "down",
                                     "line": "Maize at Davangere is Rs 1,650."}]}, "trend down but the figures say up"),
    ("flow_price_notes", {"notes": [{"crop": "maize", "mandi": "Davangere", "trend": "up",
                                     "line": "Maize will rise next week, Rs 1,650 now."}]}, "deciding or promising"),
    ("flow_triage", {"items": [{"ref": "L2", "action": "relist", "priority": 1, "why": "Relist it."}]},
     "was not offered"),
    ("flow_triage", {"items": [{"ref": "L1", "action": "call_farmer", "priority": 1, "why": "Call him."}]},
     "needs the Cafe but was left out"),
    ("flow_triage", {"items": [{"ref": "L9", "action": "none", "priority": 3, "why": "x"}]}, "unknown lot L9"),
    ("flow_plan_lines", {"headline": "Today",
                         "lines": [{"ref": "L2", "text": "ನೀವು ಒಪ್ಪಿಗೆಯನ್ನಾಡಿದರೆ ಉತ್ತಮ ಆಫರ್ ನೀಡಲಾಗಿದೆ."},
                                   {"ref": "L1", "text": "Call him."}]}, "not English"),
    ("flow_plan_lines", {"headline": "Today",
                         "lines": [{"ref": "L2", "text": "Tell him to accept on the best offer."},
                                   {"ref": "L1", "text": "Call him."}]}, "deciding or promising"),
])
def test_a_bad_answer_is_refused_with_its_reason_and_the_rule_answers(purpose, bad, why):
    answers = {**GOOD, purpose: bad}
    out = run(FakeAI(answers), "morning_run", D.MORNING, FACTS)
    step = next(s for s in out["steps"] if s["agent"] == "bele-" + next(x.agent for x in D.MORNING if x.purpose == purpose))
    assert step["by"] == "rule" and any(why in r for r in step["refused"]), step
    # the flow still finishes, and what the operator sees still passes every check
    for line in out["state"]["plan"]["lines"]:
        assert line["ref"] in {"L1", "L2"}
    assert {i["action"] for i in out["state"]["triage"]["items"]} <= {"call_farmer", "open_case", "cosign"}


def test_no_model_at_all_still_gives_a_plan_by_rule():
    out = run(FakeAI({}), "morning_run", D.MORNING, FACTS)
    assert out["by_rule"] == 3 and all(s["fell_back"] == "no key" for s in out["steps"])
    items = out["state"]["triage"]["items"]
    assert items[0]["ref"] == "L2" and items[0]["priority"] == 1  # the lot handed back comes first
    for line in out["state"]["plan"]["lines"]:  # the rule's own lines pass the checks the model's must pass
        assert not text_problems(line["text"], FACTS, {"L1", "L2"}), line


def test_ring_note_never_calls_a_flag_proof_or_blocks_anyone():
    facts = {"pattern": "fixed_step_winner", "rule": "a buyer who topped at least 3 closed rounds", "buyers": [{"ref": "B1"}],
             "lots_count": 3, "measures": {"step_rupees": 5, "wins": 3}}
    bad = {"flow_ring_read": {"plain": "B1 is guilty of fraud; block him.", "evidence": ["Won 3 rounds by Rs 5."]}}
    out = run(FakeAI(bad), "ring_note", D.RING, facts)
    assert out["steps"][0]["by"] == "rule" and "fraud" in " ".join(out["steps"][0]["refused"])
    good = {"flow_ring_read": {"plain": "B1 topped 3 rounds by the same Rs 5 step.", "evidence": ["Won 3 rounds by Rs 5."]},
            "flow_ring_note": {"note": "B1 won 3 rounds by a fixed Rs 5 step; look closer.", "questions": ["Who else bid?"],
                               "suggest": "look_closer"}}
    out = run(FakeAI(good), "ring_note", D.RING, facts)
    assert out["by_rule"] == 0


# ------------------------------------------------------------------ over HTTP, on the real app (no model: rules)

def test_morning_run_over_http_is_cafe_only_and_sends_need_to_know_facts(b):
    v = b.create(listing())
    to_options(b, v["case_id"])
    b.advance(60 * 10)  # he has not chosen for 10 hours
    assert b.c.post("/api/flows/morning-run").status_code == 401
    assert b.c.post("/api/flows/morning-run", headers=b.buyer).status_code == 403
    assert b.c.post("/api/flows/morning-run", headers=b.farmer[v["case_id"]]).status_code == 403
    r = b.c.post("/api/flows/morning-run", headers=b.op)
    assert r.status_code == 200, r.text
    out = r.json()
    assert len(out["steps"]) == 3 and out["by_rule"] == 3  # voice is off in tests: no model, every step by rule
    p = next(x for x in out["proposals"] if x["case_id"] == v["case_id"])
    assert p["action"] == "call_farmer"
    sent = json.dumps(out["facts_sent"])
    for secret in (CANARY_PHONE, CANARY_NAME, str(CANARY_DUES), v["case_id"], v.get("farmer_id") or "F"):
        if secret != "F":
            assert secret not in sent, secret
    assert "bid" not in json.dumps(out["facts_sent"]["lots"]).replace("sealed bid round open", "")
    runs = b.c.get("/api/flows/runs", headers=b.op).json()["runs"]
    assert runs[0]["flow"] == "morning_run" and runs[0]["id"] == out["run_id"]
    assert b.c.get("/api/flows/runs", headers=b.buyer).status_code == 403


def test_recovery_and_sell_or_hold_over_http(b):
    v = b.create(listing())
    consent(b, v["case_id"])
    r = b.c.post(f"/api/flows/recovery/{v['case_id']}", headers=b.op)
    assert r.status_code == 200, r.text
    p = r.json()["proposals"][0]
    assert p["step"] in D.STEPS and p["cause"] and p["say_to_farmer"]
    assert b.c.post(f"/api/flows/recovery/{v['case_id']}", headers=b.buyer).status_code == 403
    assert b.c.post("/api/flows/recovery/NOPE", headers=b.op).status_code == 404
    r = b.c.post("/api/flows/sell-or-hold", headers=b.op)
    assert r.status_code == 200 and r.json()["proposals"] == []  # nothing stored yet


def test_ring_note_unknown_flag_is_404(b):
    assert b.c.post("/api/flows/ring-note/999", headers=b.op).status_code == 404


def test_call_list_farmer_buyer_and_cafe(b):
    me = b.person()
    assert b.c.post("/api/flows/calls", json={"reason": "price"}).status_code == 401
    r = b.c.post("/api/flows/calls", json={"reason": "price"}, headers=me)
    assert r.status_code == 200 and r.json()["lang"]
    again = b.c.post("/api/flows/calls", json={"reason": "sale"}, headers=me).json()
    assert again["call_id"] == r.json()["call_id"]  # asking twice does not queue him twice
    assert b.c.get("/api/flows/calls/mine", headers=me).json()["call"]["status"] == "open"
    assert b.c.post("/api/flows/calls", json={"reason": "payment"}, headers=b.buyer).status_code == 200
    v = b.create(listing(), phone="9811122233")
    assert b.c.post("/api/flows/calls", json={"reason": "sale", "case_id": v["case_id"]}, headers=b.op).status_code == 200
    assert b.c.post("/api/flows/calls", json={"reason": "sale"}, headers=b.op).status_code == 422
    calls = b.c.get("/api/flows/calls", headers=b.op).json()["calls"]
    assert len(calls) == 3 and {c["role"] for c in calls} == {"farmer", "buyer"}
    assert all("party" not in c for c in calls)
    assert b.c.get("/api/flows/calls", headers=b.buyer).status_code == 403
    assert b.c.post(f"/api/flows/calls/{calls[0]['id']}/done", headers=b.op).json()["status"] == "done"
    assert b.c.post(f"/api/flows/calls/{calls[0]['id']}/done", headers=b.op).status_code == 404
    assert b.c.get("/api/flows/calls/mine", headers=me).json()["call"]["status"] == "done"
