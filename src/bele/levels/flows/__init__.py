"""Agent flows for the JanAI Cafe, and the call list (levels/flows/defs.py says what each flow does).

    POST /api/flows/morning-run            operator: every open lot, ranked, one offered action each
    POST /api/flows/sell-or-hold           operator: stored crop, the sell-or-store rule on today's price
    POST /api/flows/recovery/{cid}         operator: one stuck sale, diagnosis and next step
    POST /api/flows/ring-note/{flag_id}    operator: a review note for one ring flag
    GET  /api/flows/runs                   operator: the last runs, with their step traces
    POST /api/flows/calls                  farmer (his verified number) or buyer: "call me back"; operator: add a lot's
                                           farmer to the call list
    GET  /api/flows/calls                  operator: the call list
    GET  /api/flows/calls/mine             farmer: his own open request, if any
    POST /api/flows/calls/{id}/done        operator

Each flow step goes through the AI door (ctx.ai): a Lyzr agent when BELE_LYZR=1, Gemini otherwise, the code rule when
neither answers or the answer fails its check. A flow never calls a money or consent endpoint; it returns proposals and
the operator's tap goes to the endpoint that already existed. Facts sent to a model carry no farmer id, name, phone,
debt or bid price (defs.py).
"""

from __future__ import annotations

import json
from typing import Any, Literal

from fastapi import HTTPException, Request  # at module level: with postponed annotations FastAPI resolves it from here
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import text

from bele.agent.case import State
from bele.levels.flows import defs as D
from bele.levels.flows import params as P
from bele.levels.flows.engine import run

GETS = {"farmer": {"/api/flows/calls/mine"}, "operator": {"/api/flows/runs", "/api/flows/calls"}}

DDL = [
    "CREATE TABLE IF NOT EXISTS flow_runs (id INTEGER PRIMARY KEY AUTOINCREMENT, flow TEXT NOT NULL, at TEXT NOT NULL, "
    "by_operator TEXT, subject TEXT, body TEXT NOT NULL)",
    "CREATE TABLE IF NOT EXISTS flow_calls (id INTEGER PRIMARY KEY AUTOINCREMENT, role TEXT NOT NULL, party TEXT NOT NULL, "
    "name TEXT, phone_last4 TEXT, lang TEXT, reason TEXT NOT NULL, case_id TEXT, asked_by TEXT NOT NULL, at TEXT NOT NULL, "
    "status TEXT NOT NULL, done_by TEXT, done_at TEXT)",
]


class CallIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reason: Literal["sale", "price", "payment", "storage", "other"] = "other"
    case_id: str | None = Field(default=None, max_length=64)  # the operator adding a lot's farmer
    lang: Literal["kn", "te", "hi", "en"] | None = None


class Store:
    def __init__(self, engine) -> None:
        self.engine = engine
        with engine.begin() as c:
            for d in DDL:
                c.execute(text(d))

    def _all(self, sql: str, **a) -> list[dict]:
        with self.engine.connect() as c:
            return [dict(r._mapping) for r in c.execute(text(sql), a)]

    def save_run(self, flow: str, at: str, op: str | None, subject: str | None, body: dict) -> int:
        with self.engine.begin() as c:
            rid = c.execute(text("INSERT INTO flow_runs (flow, at, by_operator, subject, body) VALUES (:f, :a, :o, :s, :b)"),
                            {"f": flow, "a": at, "o": op, "s": subject, "b": json.dumps(body, ensure_ascii=False)}).lastrowid
            c.execute(text("DELETE FROM flow_runs WHERE id NOT IN (SELECT id FROM flow_runs ORDER BY id DESC LIMIT :n)"),
                      {"n": P.RUNS_KEPT})
        return int(rid)

    def runs(self, n: int = 10) -> list[dict]:
        out = []
        for r in self._all("SELECT * FROM flow_runs ORDER BY id DESC LIMIT :n", n=n):
            r["body"] = json.loads(r["body"])
            out.append(r)
        return out

    def add_call(self, row: dict) -> int:
        with self.engine.begin() as c:
            open_one = c.execute(text("SELECT id FROM flow_calls WHERE party = :p AND status = 'open'"),
                                 {"p": row["party"]}).first()
            if open_one:  # one open request per person: asking twice does not queue him twice
                return int(open_one[0])
            return int(c.execute(text(
                "INSERT INTO flow_calls (role, party, name, phone_last4, lang, reason, case_id, asked_by, at, status) "
                "VALUES (:role, :party, :name, :phone_last4, :lang, :reason, :case_id, :asked_by, :at, 'open')"),
                row).lastrowid)

    def calls(self, status: str | None = "open") -> list[dict]:
        rows = self._all("SELECT * FROM flow_calls" + (" WHERE status = :s" if status else "") + " ORDER BY id", s=status)
        for r in rows:
            r.pop("party")  # the operator calls a name and a number he can see at the Cafe, not an internal id
        return rows

    def mine(self, party: str) -> dict | None:
        rows = self._all("SELECT id, reason, at, status FROM flow_calls WHERE party = :p ORDER BY id DESC LIMIT 1", p=party)
        return rows[0] if rows else None

    def done(self, cid: int, by: str, at: str) -> bool:
        with self.engine.begin() as c:
            return c.execute(text("UPDATE flow_calls SET status = 'done', done_by = :b, done_at = :t WHERE id = :i AND "
                                  "status = 'open'"), {"b": by, "t": at, "i": cid}).rowcount == 1


def mount(app: Any, ctx: Any) -> None:
    store = Store(ctx.agent.store.engine)
    app.state.flows_store = store

    def now():
        return ctx.clock.now()

    def save(flow: str, op: str, subject: str | None, out: dict) -> dict:
        out["run_id"] = store.save_run(flow, now().isoformat(timespec="seconds"), op, subject, out)
        out["at"] = now().isoformat(timespec="seconds")
        return out

    def proposals(out: dict, refmap: dict, pick) -> None:
        """Map L-refs back to case ids for the operator's screen, after every check has run."""
        out["proposals"] = pick(out["state"], refmap)

    @app.post("/api/flows/morning-run")
    def morning_run(request: Request):
        _, op = ctx.need(request, "operator")
        facts, refmap, _ = D.lot_facts(ctx, ctx.agent.all_views(), now())
        out = run(ctx.ai, "morning_run", D.MORNING, facts)
        lots = {x["ref"]: x for x in facts["lots"]}

        def pick(st, rm):
            lines = {x["ref"]: x["text"] for x in st["plan"]["lines"]}
            return [{"ref": i["ref"], "case_id": rm[i["ref"]], "crop": lots[i["ref"]]["crop"],
                     "quantity_qtl": lots[i["ref"]]["quantity_qtl"], "action": i["action"], "priority": i["priority"],
                     "why": i["why"], "text": lines.get(i["ref"], i["why"])} for i in st["triage"]["items"]]
        proposals(out, refmap, pick)
        out["headline"] = out["state"]["plan"]["headline"]
        out["price_notes"] = out["state"]["prices"]["notes"]
        return save("morning_run", op, None, out)

    @app.post("/api/flows/sell-or-hold")
    def sell_or_hold(request: Request):
        _, op = ctx.need(request, "operator")
        facts, refmap, allowed = D.lot_facts(ctx, ctx.agent.all_views(), now(), only={State.STORED})
        out = run(ctx.ai, "sell_or_hold", D.SELL_OR_HOLD, facts)
        lots = {x["ref"]: x for x in facts["lots"]}

        def pick(st, rm):
            scripts = {x["ref"]: x["points"] for x in st["scripts"]["scripts"]}
            return [{"ref": r["ref"], "case_id": rm[r["ref"]], "crop": lots[r["ref"]]["crop"],
                     "quantity_qtl": lots[r["ref"]]["quantity_qtl"], "rule_says": r["rule_says"], "note": r["note"],
                     "talk": scripts.get(r["ref"], []),
                     "actions": [a for a in allowed[r["ref"]] if a != "none"]} for r in st["reads"]["reads"]]
        proposals(out, refmap, pick)
        return save("sell_or_hold", op, None, out)

    @app.post("/api/flows/recovery/{cid}")
    def recovery(cid: str, request: Request):
        _, op = ctx.need(request, "operator")
        v = ctx.get(cid)
        facts = D.recovery_facts(ctx, v, now())
        out = run(ctx.ai, "recovery", D.RECOVERY, facts, case_id=cid)
        st = out["state"]
        out["proposals"] = [{"case_id": cid, "cause": st["diagnosis"]["cause"], "evidence": st["diagnosis"]["evidence"],
                             "step": st["next"]["step"], "step_means": facts["possible_steps"][st["next"]["step"]],
                             "why": st["next"]["why"], "say_to_farmer": st["next"]["say_to_farmer"]}]
        return save("recovery", op, cid, out)

    @app.post("/api/flows/ring-note/{flag_id}")
    def ring_note(flag_id: int, request: Request):
        _, op = ctx.need(request, "operator")
        from bele.levels.buyers import params as BP
        from bele.levels.buyers.store import BuyersStore

        flag = next((f for f in BuyersStore(ctx.agent.store.engine).flags() if f["id"] == flag_id), None)
        if flag is None:
            raise HTTPException(404, {"code": "NOT_FOUND", "message": "no such flag"})
        facts, names = D.ring_facts(flag, BP.RING_RULES.get(flag["pattern"], flag.get("rule") or ""))
        out = run(ctx.ai, "ring_note", D.RING, facts)
        st = out["state"]

        def named(t: str) -> str:
            for ref in sorted(names, key=len, reverse=True):
                t = t.replace(ref, names[ref])
            return t
        out["proposals"] = [{"flag_id": flag_id, "plain": named(st["read"]["plain"]),
                             "evidence": [named(e) for e in st["read"]["evidence"]], "note": named(st["note"]["note"])[:200],
                             "questions": [named(q) for q in st["note"]["questions"]], "suggest": st["note"]["suggest"],
                             "decides": "the person reviewing; a flag never blocks a bid or a buyer"}]
        return save("ring_note", op, str(flag_id), out)

    @app.get("/api/flows/runs")
    def runs(request: Request, n: int = 10):
        ctx.need(request, "operator")
        return {"runs": store.runs(max(1, min(n, P.RUNS_KEPT)))}

    # ------------------------------------------------------------------ the call list

    @app.post("/api/flows/calls")
    def ask_call(body: CallIn, request: Request):
        at = now().isoformat(timespec="seconds")
        try:  # a Cafe, buyer or lot key first; else the farmer's verified number (ctx.person says why it refuses)
            role, sub = ctx.need(request, "operator", "buyer", "farmer")
        except HTTPException:
            role, sub = "person", None
        if role == "operator":
            if not body.case_id:
                raise HTTPException(422, {"code": "INVALID_INPUT", "message": "the operator adds a lot's farmer: case_id"})
            v = ctx.get(body.case_id)
            f = ctx.server.farmer(v.farmer_id) or {}
            row = {"role": "farmer", "party": v.farmer_id, "name": f.get("name"),
                   "phone_last4": f.get("last4") or f.get("phone_last4"), "lang": v.lang, "reason": body.reason,
                   "case_id": body.case_id, "asked_by": "operator"}
        elif role == "buyer":
            b = ctx.server.buyer(sub) or {}
            row = {"role": "buyer", "party": sub, "name": b.get("name"), "phone_last4": None,
                   "lang": body.lang or b.get("lang") or "en", "reason": body.reason, "case_id": None, "asked_by": "buyer"}
        else:
            if role == "farmer":
                fid = ctx.get(sub).farmer_id
                f = ctx.server.farmer(fid) or {}
            else:
                fid, f = ctx.person(request)
            row = {"role": "farmer", "party": fid, "name": f.get("name"),
                   "phone_last4": f.get("last4") or f.get("phone_last4"), "lang": body.lang or f.get("lang") or "kn",
                   "reason": body.reason, "case_id": None, "asked_by": "farmer"}
        row["at"] = at
        cid = store.add_call(row)
        return {"call_id": cid, "status": "open", "lang": row["lang"],
                "note": "a person at the JanAI Cafe calls back in this language; no call is made by a machine"}

    @app.get("/api/flows/calls")
    def calls(request: Request, status: str | None = "open"):
        ctx.need(request, "operator")
        return {"calls": store.calls(status if status in ("open", "done") else None)}

    @app.get("/api/flows/calls/mine")
    def my_call(request: Request):
        try:
            fid, _ = ctx.person(request)
        except HTTPException:
            role, sub = ctx.need(request, "farmer")
            fid = ctx.get(sub).farmer_id
        return {"call": store.mine(fid)}

    @app.post("/api/flows/calls/{call_id}/done")
    def call_done(call_id: int, request: Request):
        _, op = ctx.need(request, "operator")
        if not store.done(call_id, op, now().isoformat(timespec="seconds")):
            raise HTTPException(404, {"code": "NOT_FOUND", "message": "no open call with that id"})
        return {"call_id": call_id, "status": "done"}
