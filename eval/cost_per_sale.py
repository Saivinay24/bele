"""C-cost: what one full sale uses of the language model, speech, messages and calls, read from the app's own meter.

One sale, end to end, through the HTTP API in process (FastAPI TestClient, its own SQLite file, demo mode, the stage's
sample lot BELE_DEMO_IDS=694: 20 quintal maize, owes Manjunath 15,000, his own trader quoted Rs 1,480), using every
level a real sale uses:

  research   GET /api/research/status and /api/research/prices (the shared store, run once)
  listing    a registered farmer lists the lot; a transporter registered by the Cafe lists a vehicle by sentence
             (the vehicle draft, an AI call) and by the form
  quality    start, the photos the server asks for (bags and meter), assess with his typed meter reading, seal
  seller     share, the sealed round with the seller level's outreach (messages first, calls only if needed), choose
             the best offer, his yes
  escrow     the registered transporter accepts (freight held, deposit taken), pickup proof with the seal, drop proof,
             the buyer's confirm (simulated buyer: recorded for him), payout yes
  after      steps, the Fair Price Receipt, the honesty score, his own question (POST /api/farmer/ask), an advisor
             question (POST /api/advisor/ask), the public gains

Then it reads the table `ai_usage` for that database (levels/_ai.py Meter.summary): per model and purpose, calls,
tokens in and out, speech characters and audio seconds, live versus fallback. Message and call counts come from the
seller level's `outreach_logged` events. Nothing here is estimated: every count is read back from the run.

Live or fallback: the app reads GEMINI_API_KEY and AZURE_SPEECH_KEY from the environment (and from the repo's own
.env, which this script never opens). It prints only "key present: true/false". With no key every model call is a
fallback row with 0 tokens: then the live token cost was NOT measured, and the evidence file says so.

Prompt sizes (always measured): the same sale runs a second time on a fresh database with a recording stand-in for the
model that writes down each request the code would send (characters of text, image count and pixel size, audio
bytes) and then refuses, so the level takes its fallback path. These sizes are the base of the clearly labelled live
cost ESTIMATE; a model call that only follows a live answer (the grade from bag photos follows a live meter reading)
is added from the code's own prompt constant and the stored bag photos, and said so.

Usage: PYTHONPATH=src:tests python eval/cost_per_sale.py [--tmp DIR]
Writes evidence/C-cost_<YYYYMMDD-HHMMSS>.json (never overwrites an older file).
"""
from __future__ import annotations

import argparse
import base64
import io
import json
import os
import sys
import tempfile
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tests"))

from fastapi.testclient import TestClient  # noqa: E402
from PIL import Image  # noqa: E402
from test_api import FLAT  # noqa: E402
from test_roles import H, Stage  # noqa: E402

from bele import constants as C  # noqa: E402
from bele.api.app import create_app  # noqa: E402
from bele.levels.quality import ai as QA  # noqa: E402
from bele.wiring import stage_price_book  # noqa: E402

SAMPLE = {"lot": {"crop": "maize", "quantity_qtl": 20, "home_mandi": "Davangere", "village_cluster": "Mayakonda",
                  "trader_quote_per_qtl": 1480},
          "dues": {"trader_id": "T01", "trader_name": "Manjunath", "principal_rupees": 15000, "rate_pa": 0.24,
                   "days_outstanding": 120}}
FARM = (14.47, 75.93)
DAVANGERE = (14.464, 75.922)
DROP = DAVANGERE  # the simulated buyers' destinations are cluster mandis; the drop radius is 40 km of the destination


def jpeg(seed: int, size=(1600, 1200)) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", size, ((seed * 53) % 256, 80, 140)).save(out, "JPEG")
    return out.getvalue()


class Recorder:
    """Stands in for the Gemini client in the prompt-size pass: writes the request down, then refuses (fallback)."""
    models, last_model, on_usage = ("prompt-capture",), None, None

    def __init__(self) -> None:
        self.requests: list[dict] = []

    def _call(self, models, body, try_timeout=None):
        parts = body["contents"][0]["parts"]
        text_chars = sum(len(p["text"]) for p in parts if "text" in p)
        images, audio_bytes = [], 0
        for p in parts:
            d = p.get("inline_data")
            if not d:
                continue
            raw = base64.b64decode(d["data"])
            if d["mime_type"].startswith("image/"):
                with Image.open(io.BytesIO(raw)) as im:
                    images.append(list(im.size))
            else:
                audio_bytes += len(raw)
        self.requests.append({"text_chars": text_chars, "images": images, "audio_bytes": audio_bytes,
                              "schema_chars": len(json.dumps(body["generationConfig"].get("responseSchema") or {}))})
        raise RuntimeError("prompt capture: request recorded, not sent")


def sale(tmp: Path, name: str, recorder: Recorder | None = None) -> dict:
    os.environ["BELE_DEMO_IDS"] = "694"
    os.environ["BELE_QUALITY_DIR"] = str(tmp / "quality")
    app = create_app(f"sqlite:///{tmp / (name + '.db')}", price_book=stage_price_book(),
                     ranges=FLAT, voice_enabled=None, demo=True)
    log: list[dict] = []
    with TestClient(app) as c:
        st = Stage(c)
        app.state.escrow.proof_dir = tmp / "proof"
        purposes: list[str] = []
        if recorder is not None:
            app.state.ai.gemini = recorder
            real = app.state.ai.ask_json

            def ask_json(level, purpose, *a, **k):
                purposes.append(f"{level}/{purpose}")
                return real(level, purpose, *a, **k)
            app.state.ai.ask_json = ask_json

        def step(what: str, r):
            log.append({"step": what, "status": r.status_code})
            if r.status_code >= 400:
                raise RuntimeError(f"{what}: {r.status_code} {r.text[:300]}")
            return r.json()

        # research
        step("research status", c.get("/api/research/status"))
        # transporter registered by the Cafe, a vehicle by sentence (AI draft) and by the form
        t = st.register("Cost Run Carriers")
        tk = H(t["transporter_key"])
        d0 = app.state.clock.now().date()
        step("vehicle by sentence (draft)", c.post("/api/transporter/vehicles/draft", headers=tk,
                                                   json={"text": "LCV 70 quintal at Davangere, 20 rupees a km"}))
        step("vehicle by form", c.post("/api/transporter/vehicles", headers=tk, json={
            "kind": "LCV", "capacity_qtl": 70, "mandi": "Davangere", "rate_per_km_rupees": 20.0,
            "min_fare_rupees": 500.0, "free_from": str(d0 - timedelta(days=1)), "free_to": str(d0 + timedelta(days=30))}))
        # listing
        person = st.person("9900011122", "Basavaraj")
        v = step("list the lot", c.post("/api/cases", json=SAMPLE, headers=person))
        cid = v["case_id"]
        fk = st.farmer[cid] = H(v["farmer_key"])
        step("research prices near him", c.get("/api/research/prices", headers=fk,
                                               params={"crop": "maize", "mandi": "Davangere", "radius_km": 100}))
        # quality: the server picks the bags, he photographs them and the meter, types the reading, seals
        s = step("quality start", c.post(f"/api/quality/{cid}/start", json={"bags_total": 40}, headers=fk))
        for i, kind in enumerate(k for k in s["kinds_needed"] if k != "sealed_sample"):
            step(f"quality photo {kind}", c.post(f"/api/quality/{cid}/photo", headers=fk, data={
                "kind": kind, "nonce": s["nonce"], "lat": str(FARM[0]), "lon": str(FARM[1]), "accuracy": "10"},
                files={"image": ("p.jpg", jpeg(i + 1), "image/jpeg")}))
        step("quality assess", c.post(f"/api/quality/{cid}/assess", json={"meter_reading_pct": 13.5}, headers=fk))
        step("quality photo sealed_sample", c.post(f"/api/quality/{cid}/photo", headers=fk, data={
            "kind": "sealed_sample", "nonce": s["nonce"], "lat": str(FARM[0]), "lon": str(FARM[1]), "accuracy": "10"},
            files={"image": ("p.jpg", jpeg(77), "image/jpeg")}))
        seal = step("quality seal", c.post(f"/api/quality/{cid}/seal", headers=fk))["payload"]
        bag_photos = [p for p in app.state.quality.photos(cid) if p["kind"].startswith("bag_")]
        # the round: share, the outreach, the close, his choice and his yes
        r = st.reply(cid, {"intent": "yes"})
        if r["pending"] and r["pending"]["kind"] == "tell_trader":
            st.reply(cid, {"intent": "no"})
        st.advance(400)
        if st.view(cid).state.value == "bidding":
            st.advance(400)
        opts = st.options(cid)["pending"]["options"]
        st.reply(cid, {"intent": "choose_option", "option": 1})
        st.reply(cid, {"intent": "yes"})
        # escrow: the registered transporter accepts, proof at pickup (with the seal) and at drop, the buyer confirms
        jid = st.jobs(tk)["jobs"][0]["job_id"]
        step("transporter accepts", c.post(f"/api/transporter/jobs/{jid}/accept", headers=tk))
        st.advance(60 * C.PICKUP_LEAD_HOURS - 30)
        step("pickup proof", c.post(f"/api/transporter/jobs/{jid}/proof", headers=tk, data={
            "kind": "pickup", "lat": str(DAVANGERE[0]), "lon": str(DAVANGERE[1]), "weighbridge_slip": "WB-77",
            "seal": seal}, files={"photo": ("p.jpg", jpeg(91, (800, 600)), "image/jpeg")}))
        for _ in range(10):
            if st.view(cid).state.value == "awaiting_payout_ok":
                break
            st.advance(31)
        step("drop proof", c.post(f"/api/transporter/jobs/{jid}/proof", headers=tk, data={
            "kind": "drop", "lat": str(DROP[0]), "lon": str(DROP[1])},
            files={"photo": ("p.jpg", jpeg(92, (800, 600)), "image/jpeg")}))
        winner = next(e.actor for e in st.view(cid).events if e.type == "funds_received").split(":")[1]
        app.state.escrow.store.confirm_drop(st.view(cid).truck["booking_id"], cid, winner, app.state.clock.now())
        st.reply(cid, {"intent": "yes"})
        # after the sale
        step("steps", c.get(f"/api/cases/{cid}/steps", headers=fk))
        step("receipt", c.get(f"/api/cases/{cid}/receipt", headers=fk))
        step("honesty", c.get("/api/honesty"))
        step("his own question", c.post("/api/farmer/ask", headers=person, json={"text": "how much did I get"}))
        adv = step("advisor question", c.post("/api/advisor/ask", headers=person, data={
            "text": "fall armyworm holes in maize leaves, what should I do"}))
        step("gains", c.get("/api/gains"))
        view = st.view(cid)
        es = app.state.escrow.sync()
        outreach = [e.data for e in view.events if e.type == "outreach_logged"]
        usage = app.state.ai.meter.summary()
        usage_case = app.state.ai.meter.summary(cid)
        sett = view.settlement or {}
        lines = {p["to"].split(":")[0]: p["paise"] for p in sett.get("payouts", [])}
        sms = [m for m in app.state.sms.outbox]
        return {"sms_to_farmer": {"count": len(sms), "characters": sum(len(m["text"]) for m in sms),
                                  "simulated": True, "note": "the app's simulated SMS outbox: written copies of each "
                                  "commitment sent to the farmer (one-time codes are handed back separately and not "
                                  "counted here)"},
                "case_id": cid, "final_state": view.state.value, "best_offer_per_qtl": opts[0].get("price_per_qtl"),
                "slip_rupees": {"gross": sett.get("gross_paise", 0) / 100, "lender": lines.get("trader", 0) / 100,
                                "truck": lines.get("transporter", 0) / 100, "farmer": lines.get("farmer", 0) / 100},
                "ledger_entries": len(es), "advisor_outcome": adv.get("outcome"), "steps_http": log,
                "outreach": outreach, "ai_usage": usage, "ai_usage_this_case_id": usage_case,
                "model_calls_attempted": purposes, "bag_photos": [{"kind": p["kind"], "path": p["path"]}
                                                                  for p in bag_photos]}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tmp", default=None, help="reuse this folder (databases, photos) instead of a new temp dir")
    a = ap.parse_args()
    tmp = Path(a.tmp) if a.tmp else Path(tempfile.mkdtemp(prefix="bele-cost-"))
    tmp.mkdir(parents=True, exist_ok=True)
    for old in list(tmp.glob("cost-*.db*")):
        old.replace(tmp / f"previous-{old.name}")

    run = sale(tmp, "cost-sale")  # the run of record: keys as this environment has them
    keys = {"gemini_key_present": bool(os.environ.get("GEMINI_API_KEY")),
            "azure_speech_key_present": bool(os.environ.get("AZURE_SPEECH_KEY"))}
    print(f"key present: gemini {str(keys['gemini_key_present']).lower()}, "
          f"azure speech {str(keys['azure_speech_key_present']).lower()}")

    rec = Recorder()
    cap = sale(tmp, "cost-capture", rec)
    attempted = cap["model_calls_attempted"]
    sizes = [{"call": p, **r} for p, r in zip(attempted, rec.requests)]
    # the grade call follows only a live meter reading: its request is built from the code's own prompt and the
    # bag photos the server stored for that lot (their pixel size read from the files)
    bag_dims = []
    for p in cap["bag_photos"]:
        with Image.open(p["path"]) as im:
            bag_dims.append(list(im.size))
    sizes.append({"call": "quality/suggest_grade", "text_chars": len(QA.GRADE_PROMPT), "images": bag_dims,
                  "audio_bytes": 0, "schema_chars": len(json.dumps(QA.GRADE_SCHEMA)),
                  "note": "not reached in the capture pass (it follows a live meter reading); sized from "
                          "quality/ai.py GRADE_PROMPT and the stored bag photos"})

    counts = {"messages": 0, "answered_by_message": 0, "calls": 0, "call_minutes": 0.0, "bids": 0, "invited": 0}
    for o in run["outreach"]:
        c = o.get("counts", {})
        counts["messages"] += c.get("messages", 0)
        counts["answered_by_message"] += c.get("answered_by_message", 0)
        counts["calls"] += c.get("needed_a_call", c.get("calls", 0))
        counts["call_minutes"] += c.get("call_minutes", 0.0)
        counts["bids"] += c.get("bids", 0)
        counts["invited"] += len(o.get("entries", []))
        msg = (o.get("message") or {}).get("text") or ""
        counts.setdefault("message_chars", []).append(len(msg))
    u = run["ai_usage"]
    res = {"protocol": __doc__.strip(), "at": datetime.now().isoformat(timespec="seconds"), **keys,
           "mode": "live" if u["live_calls"] else "fallback",
           "live_token_cost": ("measured" if u["live_calls"] else
                               "live token cost not measured: no key on this machine"),
           "sale": {k: run[k] for k in ("case_id", "final_state", "best_offer_per_qtl", "slip_rupees",
                                         "ledger_entries", "advisor_outcome")},
           "http_steps": run["steps_http"],
           "ai_usage": u, "ai_usage_rows_with_this_case_id": run["ai_usage_this_case_id"],
           "outreach_counts": {**counts, "call_minutes": round(counts["call_minutes"], 2),
                               "simulated": True, "note": "seller level outreach log: messages, answers, calls and "
                               "call minutes are simulated from its seeded stream (params assumed)"},
           "outreach_log": run["outreach"], "sms_to_farmer": run["sms_to_farmer"],
           "prompt_capture": {"calls_the_code_would_send": sizes,
                              "attempted_in_capture_pass": attempted,
                              "text_chars_total": sum(s["text_chars"] for s in sizes),
                              "images_total": sum(len(s["images"]) for s in sizes),
                              "audio_bytes_total": sum(s["audio_bytes"] for s in sizes),
                              "capture_sale_final_state": cap["final_state"]}}
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    out = ROOT / "evidence" / f"C-cost_{stamp}.json"
    if out.exists():
        sys.exit(f"{out} exists; not overwriting")
    out.write_text(json.dumps(res, indent=2, ensure_ascii=False, default=str))
    print(json.dumps({"mode": res["mode"], "live_token_cost": res["live_token_cost"], "sale": res["sale"],
                      "ai_calls": u["calls"], "live": u["live_calls"], "fallback": u["fallback_calls"],
                      "tokens_in": u["tokens_in"], "tokens_out": u["tokens_out"], "outreach": res["outreach_counts"],
                      "sms_to_farmer": run["sms_to_farmer"],
                      "capture_calls": [(s["call"], s["text_chars"], len(s["images"])) for s in sizes]},
                     indent=1, ensure_ascii=False))
    print("saved", out.relative_to(ROOT))
    assert run["final_state"] == "paid", run["final_state"]


if __name__ == "__main__":
    main()
