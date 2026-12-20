"""On-demand questions (POST /api/farmer/ask): a typed or spoken question picks one of a fixed list of intents, and
code builds the answer from his own data. The model (when live) only picks the intent; in fallback the words in the
language tables (`seller_kw_*`) pick it. A question that matches no intent, or two equally, is answered "I did not
understand", never guessed.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from bele.agent import messages as MSG
from bele.agent.case import CaseView, State
from bele.lang import LANGUAGES, en_messages, get
from bele.levels.seller.wording import fmt_time
from bele.geo import MANDIS
from bele.market import load_snapshot

# questions about his own sale: code builds the answer from his records
OWN = ("best_offer", "status", "price_today", "forecast", "dues", "payment", "demand")
# questions about how Bele works (19 Dec): the model only picks which one; the answer is a fixed, reviewed sentence in
# his language (seller_faq_*), with no figure in it. Free model text in Kannada or Telugu was measured unsafe
# (docs/LYZR_FIT_2026-12-19.md section 8), so it never reaches a farmer.
FAQ = ("faq_modal", "faq_how_sale", "faq_deposit", "faq_in_hand", "faq_sealed", "faq_cafe", "faq_store", "faq_outside")
INTENTS = OWN + FAQ
KW = {"best_offer": "seller_kw_best", "status": "seller_kw_status", "price_today": "seller_kw_price",
      "forecast": "seller_kw_forecast", "dues": "seller_kw_dues", "payment": "seller_kw_paid",
      "demand": "seller_kw_demand"}  # the keyword fallback knows only his own-sale questions
DESCRIBE = {"best_offer": "the best offer or bid on his lot", "status": "where his sale stands now",
            "price_today": "the market price figure at his mandi today",
            "forecast": "where the price may go in the coming weeks, or whether to sell now or wait",
            "dues": "what he owes his lender", "payment": "whether he has been paid", "demand": "who needs his crop",
            "faq_modal": "what a market price or modal price MEANS, or whether it is what he will get (not the figure)",
            "faq_how_sale": "how selling on Bele works, the steps of a sale",
            "faq_deposit": "the buyer's deposit, or what happens if a buyer does not pay",
            "faq_in_hand": "why offers are shown as money in hand, or truck cost and freight",
            "faq_sealed": "what a sealed bid round is, or whether buyers can see or fix each other's bids",
            "faq_cafe": "what the JanAI Cafe or its operator can do for him",
            "faq_store": "storing his crop in a warehouse, or a loan against stored crop, or not being forced to sell",
            "faq_outside": "anything Bele does not handle: crop disease, pesticide, weather, other loans, schemes, other"}


def by_keywords(question: str) -> str:
    q = question.lower()
    tables = [L.messages for L in LANGUAGES.values()] + [en_messages()]
    score = {i: sum(1 for t in tables for w in t[KW[i]].split() if w and w.lower() in q) for i in KW}
    best = max(score.values())
    winners = [i for i, s in score.items() if s == best]
    return winners[0] if best > 0 and len(winners) == 1 else "unknown"


def pick_intent(ai: Any, question: str | None, audio: tuple[bytes, str] | None, lang: str,
                case_id: str | None) -> tuple[str, dict]:
    schema = {"type": "OBJECT", "properties": {"intent": {"type": "STRING", "enum": [*INTENTS, "unknown"]}},
              "required": ["intent"]}
    prompt = (f"A farmer asks a question in {get(lang).name_en} (he may mix languages). Pick the one intent it is "
              f"about, or unknown: " + "; ".join(f"{i} = {d}" for i, d in DESCRIBE.items()) +
              (f". The question: {question!r}" if question else ". The question is in the audio."))
    res = ai.ask_json("seller", "farmer_ask_intent", prompt, schema, audio=audio, case_id=case_id)
    if res.live:
        got = (res.data or {}).get("intent")
        return (got if got in INTENTS else "unknown"), res.label()
    label = res.label()
    if question:
        return by_keywords(question), {**label, "picked_by": "keywords from the language tables"}
    return "no_audio_fallback", label


def market_answer(ctx: Any, intent: str, crop: str, mandi: str, lang: str) -> tuple[str, dict, dict] | None:
    """Today's price and the price range ahead need no lot: his lot's crop and mandi, else maize at his home mandi.
    The price is the same figure his Home card shows (the research store's latest day, else the weekly snapshot)."""
    from bele.levels.retention import prices as RP

    L = get(lang)
    mandi_said = L.messages.get("ret_mandi_" + mandi.lower().replace(".", "").replace(" ", "_"), mandi)
    crop_said = L.crops.get(crop, crop)
    if intent == "price_today":
        store = getattr(getattr(ctx, "agent", None), "store", None)
        res = RP._research_rows(store.engine, crop, mandi) if store is not None else []
        if res:
            day = str(res[-1]["day"])[:10]
            said_day = f"{day[8:10]}/{day[5:7]}/{day[:4]}"  # 20/12/2026: read the same way in all four languages
            # an estimate (the mandi did not report that day; filled from reporting neighbours) is said to be one
            key = "seller_ans_price_est" if res[-1]["estimate"] else "seller_ans_price_day"
            return (key, {"mandi": mandi_said, "crop": crop_said, "price": MSG.rs(res[-1]["modal"]), "day": said_day},
                    {"market": mandi, "crop": crop, "modal_price_per_qtl": res[-1]["modal"], "day": day,
                     "source": f"research store ({res[-1]['source']})", "estimate": bool(res[-1]["estimate"])})
        snap = load_snapshot(crop)
        row = next((m for m in (snap or {}).get("markets", []) if m["market"] == mandi), None)
        if not row:
            return "seller_ans_no_price", {}, {}
        return ("seller_ans_price", {"mandi": mandi_said, "crop": crop_said,
                                     "price": MSG.rs(row["modal_price_per_qtl"]), "week": row["price_week_of"]},
                {"market": row["market"], "crop": crop, "modal_price_per_qtl": row["modal_price_per_qtl"],
                 "week_of": row["price_week_of"], "source": snap["source"], "estimate": False, "snapshot": True})
    if intent == "forecast":
        fr = ctx.ranges.ranges(crop, mandi) if getattr(ctx, "ranges", None) is not None else None
        rngs = sorted(fr[0], key=lambda r: r.horizon_days) if fr else []
        r = next((x for x in rngs if x.horizon_days // 7 == 4), rngs[0] if rngs else None)
        if r is None:
            return "seller_ans_no_forecast", {}, {}
        held = round((r.measured_coverage or 0) * 100)
        return ("seller_ans_forecast", {"weeks": r.horizon_days // 7, "low": MSG.rs(r.low), "high": MSG.rs(r.high),
                                        "held": held},
                {"crop": crop, "market": mandi, "horizon_days": r.horizon_days, "low": r.low, "high": r.high,
                 "measured_coverage": r.measured_coverage})
    return None


def answer(ctx: Any, v: CaseView | None, intent: str, lang: str, mandi: str | None = None) -> tuple[str, dict, dict]:
    """(key, fill, data) for the answer, built by code."""
    if intent == "no_audio_fallback":
        return "seller_ans_hear_fallback", {}, {}
    if intent == "unknown":
        return "seller_ans_unknown", {}, {}
    if intent in FAQ:  # how Bele works: the same reviewed sentence for everyone, no lot needed, no figure in it
        return "seller_" + intent, {}, {"explains": intent[4:]}
    if v is None and intent in ("price_today", "forecast"):
        return market_answer(ctx, intent, "maize", mandi if mandi in MANDIS else "Davangere", lang)
    if v is None:
        return "seller_ans_no_lot", {}, {}
    if intent == "status":
        return "seller_ans_status", {"last": v.last_message or ""}, {"state": v.state.value}
    if intent == "best_offer":
        if v.state is State.BIDDING:
            return ("seller_ans_sealed", {"closes": fmt_time(v.bid_round_closes_at)},
                    {"sealed": True, "closes_at": v.bid_round_closes_at.isoformat()})
        if not v.ranking:
            return "seller_ans_no_offer", {}, {}
        r = v.ranking[0]
        return ("seller_ans_best", {"buyer": r["buyer_name"], "price": MSG.rs(r["price_per_qtl"]),
                                    "in_hand": MSG.rs(r["in_hand_paise"] / 100)},
                {"buyer": r["buyer_name"], "price_per_qtl": r["price_per_qtl"], "in_hand_paise": r["in_hand_paise"]})
    if intent == "price_today":
        return market_answer(ctx, intent, v.lot.crop, v.lot.home_mandi, lang)
    if intent == "forecast":
        rngs = (v.recommendation or {}).get("ranges") or []
        if not rngs:
            return market_answer(ctx, intent, v.lot.crop, v.lot.home_mandi, lang)
        r = rngs[0]
        held = round((r.get("measured_coverage") or 0) * 100)
        return ("seller_ans_forecast", {"weeks": r["horizon_days"] // 7, "low": MSG.rs(r["low"]), "high": MSG.rs(r["high"]),
                                        "held": held},
                {**r, "measured_coverage": r.get("measured_coverage")})
    if intent == "dues":
        if not v.dues:
            return "seller_ans_no_dues", {}, {}
        from bele.agent.orchestrator import Agent

        total = Agent._trader_dues(v.dues).total_paise / 100
        return ("seller_ans_dues", {"lender": v.dues.trader_name, "total": MSG.rs(total)},
                {"lender": v.dues.trader_name, "total_rupees": total})
    if intent == "payment":
        s = v.settlement or {}
        if s.get("paid_out"):
            return "seller_ans_paid", {"amount": MSG.rs(s["farmer_paise"] / 100)}, {"farmer_paise": s["farmer_paise"]}
        return "seller_ans_not_paid", {}, {"paid": False}
    if intent == "demand":
        need = ctx.agent.demand(v.lot.crop, v.lot.home_mandi)
        return ("seller_ans_demand", {"n": need["buyers"], "crop": get(lang).crops.get(v.lot.crop, v.lot.crop)},
                {"buyers": need["buyers"], "by_kind": need.get("by_kind"),
                 "includes_simulated": need.get("includes_simulated")})
    return "seller_ans_unknown", {}, {}


def respond(ctx: Any, views: list[CaseView], question: str | None, audio: tuple[bytes, str] | None, lang: str,
            now: datetime, mandi: str | None = None) -> dict[str, Any]:
    # views come newest first; the sale he is asking about is his newest one still going, else his newest
    v = next((x for x in views if x.state.value not in ("paid", "stopped")), views[0] if views else None)
    intent, label = pick_intent(ctx.ai, question, audio, lang, v.case_id if v else None)
    key, fill, data = answer(ctx, v, intent, lang, mandi)
    en_fill = {**fill}
    if key == "seller_ans_status" and v is not None:
        en_fill["last"] = v.last_message_en or ""
    if "crop" in fill:
        en_fill["crop"] = data.get("crop") or (v.lot.crop if v is not None else fill["crop"])
    if key in ("seller_ans_price", "seller_ans_price_day", "seller_ans_price_est"):
        en_fill["mandi"] = data["market"]
    return {"intent": intent, "answer": MSG.names(get(lang).messages[key].format(**fill), lang),
            "answer_en": en_messages()[key].format(**en_fill), "lang": lang, "case_id": v.case_id if v else None,
            "data": data, "understood_by": label, "figures_from": "code", "at": now.isoformat()}
