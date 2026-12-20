"""L2, the seller agent: the farmer's own trader, in the market every day and working only for him.

On top of the engine's sale (agent/orchestrator.py) this level adds, when the app mounts it:
  * the outreach log (F1): per round, the message each invited buyer was sent, whether he answered, a call only if he
    did not (simulated, its own seeded stream: no bid moves);
  * bargaining within the farmer's floor (F2): one counter-ask to the top two bidders when he set a floor or said his
    trader's quote and the best offer is below it; the ask is computed by code, a raise is a revised bid ranked again
    by code, the model only words the message;
  * the standby (F3): when the winner backs out or does not pay in, the next offer is put to him at once, his yes
    still needed;
  * GET /api/cases/{cid}/steps and GET /api/cases/{cid}/receipt (the lot's farmer), GET /api/honesty (public),
    POST /api/farmer/ask (a registered farmer).

The three behaviours run through two hooks on the agent (`on_round_close`, `on_buyer_recovery`) that only this mount
sets. An agent built by wiring.build_agent (the harness, the scenarios' own agents, the tests) has neither, so a
default sale there is byte for byte what it was.
"""

from __future__ import annotations

import base64
import binascii
from typing import Any

from fastapi import HTTPException, Request  # at module level: with postponed annotations FastAPI resolves it from here
from pydantic import BaseModel, Field

from bele.agent.case import CaseView
from bele.levels.seller import ask as ASK
from bele.levels.seller import bargain, bids, honesty, outreach, receipt, standby, steps
from bele.levels.seller import wording as W

# who may read each GET (the privacy matrix in eval/http_attacks.py reads this through levels.declared_gets)
GETS = {"public": {"/api/honesty"}, "farmer": {"/api/cases/{cid}/steps", "/api/cases/{cid}/receipt", "/api/cases/{cid}/bids"}}


class AskIn(BaseModel):
    text: str | None = Field(default=None, max_length=500)
    audio_b64: str | None = Field(default=None, max_length=2_000_000)
    mime: str = Field(default="audio/webm", max_length=40)
    lang: str | None = Field(default=None, max_length=5)
    mandi: str | None = Field(default=None, max_length=40)  # his home mandi, kept on his phone


def install(agent: Any, ai: Any, server: Any, price_book: Any) -> None:
    """Set the two hooks on an agent. Exposed so a test can drive the agent directly with the level switched on."""

    def farmer_of(v: CaseView) -> dict | None:
        try:
            return server.farmer(v.farmer_id) if server is not None else None
        except Exception:  # noqa: BLE001
            return None

    def on_round_close(a: Any, v: CaseView) -> CaseView:
        canary = W.canaries(v, farmer_of(v))
        items = outreach.log_items(a.sys.network.seed, v, ai, canary)
        if items:
            v = a._emit(v, *items)
        return bargain.run(a, v, ai, canary, price_book)

    def on_buyer_recovery(a: Any, v: CaseView, gone: dict) -> CaseView:
        return standby.promote(a, v, gone)

    agent.on_round_close = on_round_close
    agent.on_buyer_recovery = on_buyer_recovery


def mount(app: Any, ctx: Any) -> None:
    install(ctx.agent, ctx.ai, ctx.server, ctx.price_book)

    @app.get("/api/cases/{cid}/steps")
    def case_steps(cid: str, request: Request):
        """The lot's farmer: every step the agent took, in his language, tagged ai | rule | farmer | party."""
        ctx.need(request, "farmer", case_id=cid)
        v = ctx.run(cid)
        return {"case_id": cid, "lang": v.lang, "steps": steps.steps(v),
                "tags": {"ai": "the language model or the forecast model did this part; figures still from code",
                         "rule": "code did it", "farmer": "you said or chose it",
                         "party": "a buyer, your lender, the truck, settlement, the warehouse, the bank or the Cafe"}}

    @app.get("/api/cases/{cid}/bids")
    def case_bids(cid: str, request: Request):
        """The lot's farmer only: every bid so far as the money that reaches his hand, when it came, and when the
        round closes (levels/seller/bids.py). No buyer, transporter or Cafe key opens this."""
        ctx.need(request, "farmer", case_id=cid)
        return bids.build(ctx.agent, ctx.run(cid), ctx.clock.now())

    @app.get("/api/cases/{cid}/receipt")
    def case_receipt(cid: str, request: Request):
        """The lot's farmer: the Fair Price Receipt (one page). No price of any bid while the round is open."""
        ctx.need(request, "farmer", case_id=cid)
        v = ctx.run(cid)
        if not v.lot or not any(e.type == "bids_invited" for e in v.events):
            raise HTTPException(409, {"code": "NOT_YET", "message": "the receipt starts once the lot has gone to buyers"})
        return receipt.build(ctx, v)

    @app.get("/api/farmer/cases")
    def farmer_cases(request: Request):
        """A registered farmer (his number proved by a one-time code): his own lots, newest first, each with its lot
        key. A phone he signs in on again, or a new phone, gets his sales back instead of an empty home."""
        fid, _f = ctx.person(request)
        out = []
        for cid, farmer, at in ctx.agent.store.list_cases():
            if farmer != fid:
                continue
            v = ctx.agent.view(cid)
            out.append({"case_id": cid, "created_at": at, "state": v.state.value, "terminal": v.state.value in ("paid", "stopped"),
                        "crop": v.lot.crop if v.lot else None, "quantity_qtl": v.lot.quantity_qtl if v.lot else None,
                        "farmer_key": ctx.keys.issue("farmer", cid)})
        return out

    @app.get("/api/honesty")
    def agent_honesty():
        """Public: how often the forecast range held and how often the recommendation was beaten, every figure with
        its n and its source file. Nothing blended."""
        return honesty.build(ctx.agent, ctx.evidence, ctx.clock.now())

    @app.post("/api/farmer/ask")
    def farmer_ask(body: AskIn, request: Request):
        """A registered farmer: a typed or spoken question. One of a fixed list of intents; the answer from code."""
        fid, f = ctx.person(request)
        if not (body.text and body.text.strip()) and not body.audio_b64:
            raise HTTPException(422, {"code": "INVALID_INPUT", "message": "ask by text or by audio"})
        audio = None
        if body.audio_b64:
            try:
                audio = (base64.b64decode(body.audio_b64, validate=True), body.mime)
            except (binascii.Error, ValueError):
                raise HTTPException(422, {"code": "INVALID_INPUT", "message": "audio_b64 is not base64"})
        views = ctx.agent.views_of(fid)
        from bele.lang import get as get_lang

        lang = body.lang or (views[0].lang if views else None) or f.get("lang") or "kn"  # views: newest first
        try:
            get_lang(lang)
        except ValueError as e:
            raise HTTPException(422, {"code": "INVALID_INPUT", "message": str(e)})
        return ASK.respond(ctx, views, body.text.strip() if body.text else None, audio, lang, ctx.clock.now(),
                           mandi=body.mandi)
