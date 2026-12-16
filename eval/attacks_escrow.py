"""H-escrow: attack the held-payments level (levels/escrow) from every side, and prove the slip did not move.

Every probe runs against a real app (FastAPI TestClient, its own SQLite file, demo mode on, fixed forecast ranges,
voice off, no AI key). A probe is HELD when the server refuses it with the expected status and, where it could move
money, the ledger and the case file are unchanged (entry count and event count read back from the server's own
store). Probes: proof, cancel and confirm by the wrong party; photos that are too big, not images, far away, too many,
too early, or a drop before the pickup; a second release of a hold written straight to the database; an entry of zero
paise; a rate above the hire; a confirm of another transporter's draft; the demo no-show without the demo key; a
model figure that is not in his words; the canaries of the transporter's ledger.

Then the invariance proof (decision F5): the stage's sample lot (BELE_DEMO_IDS=694, the Manjunath dues) is sold twice
on fresh databases, once as before (standby truck) and once with a registered transporter with a listed vehicle who
accepts, posts pickup proof, drop proof and gets the buyer's confirm. The slip (gross, lender, truck, farmer) must be
the same figure for figure, and the ledger must balance with every hold released once.

Usage: uv run python eval/attacks_escrow.py     (writes evidence/H-escrow_<stamp>.json, prints held/total)
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tests"))

from fastapi.testclient import TestClient
from test_api import FLAT
from test_roles import H, Stage

from bele import constants as C
from bele.adapters.simulated import PriceBook
from bele.api.app import create_app
from bele.levels._ai import AI, Meter
from bele.levels.escrow import ledger as L
from bele.levels.escrow import params as P
from bele.wiring import DEMO_PRICES

JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 600
DAVANGERE = (14.464, 75.922)


def app_at(tmp: str, name: str):
    app = create_app(f"sqlite:///{tmp}/{name}.db", price_book=PriceBook(DEMO_PRICES, {"maize": "test"}), ranges=FLAT,
                     voice_enabled=False, demo=True)
    return app


def fleet(st, name, rate=20.0, fare=500.0):
    t = st.register(name)
    k = H(t["transporter_key"])
    d0 = st.app.state.clock.now().date()
    st.c.post("/api/transporter/vehicles", headers=k, json={
        "kind": "LCV", "capacity_qtl": 70, "mandi": "Davangere", "rate_per_km_rupees": rate, "min_fare_rupees": fare,
        "free_from": str(d0 - timedelta(days=1)), "free_to": str(d0 + timedelta(days=30))}).raise_for_status()
    return {**t, "key": k}


def proof(st, f, jid, kind, where=DAVANGERE, photo=JPEG, **extra):
    data = {"kind": kind, "lat": str(where[0]), "lon": str(where[1]), **extra}
    if kind == "pickup":
        data.setdefault("weighbridge_slip", "WB-77")
    return st.c.post(f"/api/transporter/jobs/{jid}/proof", headers=f["key"], data=data,
                     files={"photo": ("p.jpg", photo, "image/jpeg")})


def probes(tmp: str) -> list[dict]:
    out: list[dict] = []
    app = app_at(tmp, "attacks")
    with TestClient(app) as c:
        st = Stage(c)
        app.state.escrow.proof_dir = Path(tmp) / "proof"
        esc = app.state.escrow
        f = fleet(st, "Probe Fleet")
        g = fleet(st, "Rival Fleet")
        cid = st.list_lot()
        st.sell(cid)
        jid = st.jobs(f["key"])["jobs"][0]["job_id"]
        st.c.post(f"/api/transporter/jobs/{jid}/accept", headers=f["key"]).raise_for_status()
        other = st.list_lot(phone="9800000055", cluster="Anagodu")
        lot, other_lot = app.state.keys.public_lot_id(cid), app.state.keys.public_lot_id(other)

        def state():
            return (len(esc.sync()), len(st.view(cid).events), len(st.view(other).events))

        def probe(name, fn, expect):
            before = state()
            r = fn()
            code = r.status_code if hasattr(r, "status_code") else r
            after = state()
            out.append({"probe": name, "status": code, "expected": expect, "unchanged": before == after,
                        "held": code in expect and before == after})

        probe("proof by the legacy demo transporter (no vehicle, not his job)", lambda: proof(st, {"key": st.tr}, jid,
                                                                                            "pickup"), [404])
        probe("proof by a rival transporter", lambda: proof(st, g, jid, "pickup"), [404])
        probe("cancel by a rival transporter", lambda: st.c.post(f"/api/transporter/jobs/{jid}/cancel", headers=g["key"]),
              [404])
        probe("buyer cancel with a farmer key", lambda: st.c.post(f"/api/escrow/buyer/{lot}/cancel",
                                                                  headers=st.farmer[cid]), [403])
        probe("buyer cancel with a transporter key", lambda: st.c.post(f"/api/escrow/buyer/{lot}/cancel",
                                                                       headers=f["key"]), [403])
        probe("buyer cancel of a lot he did not win", lambda: st.c.post(f"/api/escrow/buyer/{other_lot}/cancel",
                                                                        headers=st.buyer), [404])
        probe("buyer cancel with a case id as the lot id", lambda: st.c.post(f"/api/escrow/buyer/{cid}/cancel",
                                                                             headers=st.buyer), [404])
        probe("buyer confirms the drop before loading", lambda: st.c.post(f"/api/escrow/buyer/{lot}/delivered",
                                                                          headers=st.buyer), [409])
        probe("drop proof before the crop is loaded", lambda: proof(st, f, jid, "drop"), [409])
        probe("pickup proof six hours early", lambda: proof(st, f, jid, "pickup"), [409])
        st.advance(60 * (C.PICKUP_LEAD_HOURS - P.PROOF_EARLY_HOURS) + 1)
        probe("pickup proof that is not an image", lambda: proof(st, f, jid, "pickup", photo=b"GIF89a....."), [400])
        probe("pickup proof over the size cap", lambda: proof(st, f, jid, "pickup",
                                                              photo=JPEG + b"\x00" * P.PROOF_MAX_BYTES), [400])
        probe("pickup proof from Delhi", lambda: proof(st, f, jid, "pickup", where=(28.61, 77.21)), [400])
        probe("pickup proof with no weighbridge slip", lambda: proof(st, f, jid, "pickup", weighbridge_slip=""), [400])
        probe("pickup proof with a path in the slip number",
              lambda: proof(st, f, jid, "pickup", weighbridge_slip="../../etc"), [400])
        probe("proof of an unknown kind", lambda: proof(st, f, jid, "payout"), [400])
        probe("proof on a guessed job id", lambda: proof(st, f, "J0000000000", "pickup"), [404])
        probe("the demo no-show with a transporter key",
              lambda: st.c.post("/api/demo/escrow/no-show", json={"job_id": jid}, headers=f["key"]), [403])
        probe("the demo no-show with the Cafe key",
              lambda: st.c.post("/api/demo/escrow/no-show", json={"job_id": jid}, headers=st.op), [403])
        for i in range(P.PROOF_MAX_PER_KIND):
            proof(st, f, jid, "pickup").raise_for_status()
        probe("one pickup photo more than the cap", lambda: proof(st, f, jid, "pickup"), [409])

        # the database itself: a second, different release of a hold, and an entry of zero paise
        hold = next(e for e in esc.sync() if e.kind == "deposit_taken")
        evil = L.Entry("evil-release", hold.at, hold.dst, f"wallet:{g['transporter_id']}", hold.amount,
                       "deposit_returned", booking_id=hold.booking_id, release_of=hold.dst, group="forged")

        def second_release():
            # the real release has not happened yet, so first write a release the way sync would, then a forged one
            r1 = esc.store.post([L.Entry("probe-release", hold.at, hold.dst, f"wallet:{f['transporter_id']}",
                                         hold.amount, "deposit_returned", booking_id=hold.booking_id,
                                         release_of=hold.dst, group="probe")], esc.clock.now())
            r2 = esc.store.post([evil], esc.clock.now())
            return 200 if (r1["posted"], r2["posted"], r2["conflicts"]) == (1, 0, 1) else 500

        before = len(esc.store.entries())
        code = second_release()
        out.append({"probe": "a second, different release of one deposit written to the database", "status": code,
                    "expected": [200], "unchanged": len(esc.store.entries()) == before + 1,
                    "held": code == 200 and len(esc.store.entries()) == before + 1,
                    "note": "200 means the database refused the second release (conflict counted, nothing written)"})
        try:
            esc.store.post([L.Entry("zero", hold.at, "a", "b", 0, "x")], esc.clock.now())
            zero = "written"
        except Exception:  # noqa: BLE001  the CHECK constraint
            zero = "refused"
        out.append({"probe": "an entry of zero paise", "status": zero, "expected": ["refused"], "unchanged": True,
                    "held": zero == "refused"})

        # F6: a rate above the job's hire cannot take it; a rival's draft cannot be confirmed
        dear = fleet(st, "Dear Fleet", rate=180.0, fare=90_000.0)
        st.sell(other)
        j2 = st.jobs()["jobs"][0]["job_id"]
        probe("accept with a posted rate above the hire", lambda: st.c.post(f"/api/transporter/jobs/{j2}/accept",
                                                                            headers=dear["key"]), [409])
        d = st.c.post("/api/transporter/vehicles/draft", headers=f["key"], json={"text": "LCV 70 quintal at Davangere"}).json()
        probe("confirm another transporter's draft", lambda: st.c.post(
            f"/api/transporter/vehicles/draft/{d['draft_id']}/confirm", headers=g["key"], json={}), [404])
        # a model figure that is not in his words is dropped, never kept
        class Fake:
            models, last_model, on_usage = ("fake",), None, None

            def _call(self, models, body, try_timeout=None):
                self.last_model = "fake"
                return {"candidates": [{"content": {"parts": [{"text": json.dumps({
                    "transcript": "LCV 70 quintal Davangere 25 per km", "kind": "LCV", "capacity_qtl": 70,
                    "mandi": "Davangere", "rate_per_km_rupees": 9, "min_fare_rupees": 99999})}]}}]}
        real = esc.ctx.ai
        esc.ctx.ai = AI(Meter(st.agent.store.engine), Fake())
        r = st.c.post("/api/transporter/vehicles/draft", headers=f["key"],
                      json={"text": "LCV 70 quintal Davangere 25 per km"}).json()
        esc.ctx.ai = real
        ok = r["draft"]["rate_per_km_rupees"] is None and r["draft"]["min_fare_rupees"] is None
        out.append({"probe": "a model figure not in his words (rate 9, fare 99,999)", "status": r["not_in_your_words"],
                    "expected": "both dropped", "unchanged": True, "held": ok})
        # the transporter's ledger: his hire and deposit only
        text = st.c.get("/api/transporter/ledger", headers=f["key"]).text
        v = st.view(cid)
        leaks = [w for w in [cid, other, v.farmer_id, "Shiva Agro", "settlement:", "slip:", "farmer:", "buyer:"]
                 if w in text]
        out.append({"probe": "canaries in the transporter's ledger", "status": leaks, "expected": [], "unchanged": True,
                    "held": leaks == []})
    return out


SAMPLE = {"lot": {"crop": "maize", "quantity_qtl": 20, "home_mandi": "Davangere", "village_cluster": "Mayakonda",
                  "trader_quote_per_qtl": 1480},
          "dues": {"trader_id": "T01", "trader_name": "Manjunath", "principal_rupees": 15000, "rate_pa": 0.24,
                   "days_outstanding": 120}}


def sample_lot(tmp: str, name: str, with_fleet: bool) -> dict:
    os.environ["BELE_DEMO_IDS"] = "694"
    try:
        app = app_at(tmp, name)
        with TestClient(app) as c:
            st = Stage(c)
            app.state.escrow.proof_dir = Path(tmp) / "proof"
            f = fleet(st, "Sample Fleet") if with_fleet else None
            r = c.post("/api/cases", json=SAMPLE, headers=st.person("9900011122", "Basavaraj"))
            r.raise_for_status()
            cid = r.json()["case_id"]
            st.farmer[cid] = H(r.json()["farmer_key"])
            v = st.reply(cid, {"intent": "yes"})
            if v["pending"] and v["pending"]["kind"] == "tell_trader":
                st.reply(cid, {"intent": "no"})
            st.advance(400)
            if st.view(cid).state.value == "bidding":
                st.advance(400)
            opts = st.options(cid)["pending"]["options"]
            best = opts[0]
            st.reply(cid, {"intent": "choose_option", "option": 1})
            st.reply(cid, {"intent": "yes"})
            if f is not None:
                jid = st.jobs(f["key"])["jobs"][0]["job_id"]
                st.c.post(f"/api/transporter/jobs/{jid}/accept", headers=f["key"]).raise_for_status()
                st.advance(60 * C.PICKUP_LEAD_HOURS - 30)
                proof(st, f, jid, "pickup").raise_for_status()
            for _ in range(10):
                if st.view(cid).state.value == "awaiting_payout_ok":
                    break
                st.advance(720 if f is None else 31)
            if f is not None:
                proof(st, f, jid, "drop").raise_for_status()
                # the winner is a simulated buyer with no key of his own: his confirm is recorded for him (simulated)
                winner = next(e.actor for e in st.view(cid).events if e.type == "funds_received").split(":")[1]
                app.state.escrow.store.confirm_drop(st.view(cid).truck["booking_id"], cid, winner,
                                                    app.state.clock.now())  # simulated buyer: confirm recorded
            st.reply(cid, {"intent": "yes"})
            v = st.view(cid)
            s = v.settlement
            es = app.state.escrow.sync()
            lines = {p["to"].split(":")[0]: p["paise"] for p in s["payouts"]}
            return {"case_id": cid, "state": v.state.value, "best_bid": best.get("price_per_qtl"),
                    "gross_rupees": s["gross_paise"] / 100, "lender_rupees": lines.get("trader", 0) / 100,
                    "truck_rupees": lines.get("transporter", 0) / 100, "farmer_rupees": lines.get("farmer", 0) / 100,
                    "truck_held_by": "registered (deposit job)" if f else "standby simulated",
                    "ledger_problems": L.check(es), "settlement_balance": L.balances(es).get(f"settlement:{cid}", 0),
                    "deposit_back_to_wallet": (L.balances(es).get(f"wallet:{f['transporter_id']}") == 0) if f else None}
    finally:
        os.environ.pop("BELE_DEMO_IDS", None)


def main() -> None:
    tmp = tempfile.mkdtemp(prefix="escrow-attacks-")
    rows = probes(tmp)
    held = sum(r["held"] for r in rows)
    plain = sample_lot(tmp, "sample-plain", False)
    deposit = sample_lot(tmp, "sample-deposit", True)
    keys = ("best_bid", "gross_rupees", "lender_rupees", "truck_rupees", "farmer_rupees")
    same = all(plain[k] == deposit[k] for k in keys)
    res = {"protocol": __doc__.strip(), "at": datetime.now().isoformat(timespec="seconds"), "probes": len(rows),
           "held": held, "detail": rows,
           "sample_lot": {"plain": plain, "with_registered_deposit_job": deposit, "slip_identical": same,
                          "ledger_ok": not plain["ledger_problems"] and not deposit["ledger_problems"]
                          and plain["settlement_balance"] == 0 and deposit["settlement_balance"] == 0}}
    ev = ROOT / "evidence" / f"H-escrow_{datetime.now().strftime('%Y%m%d-%H%M%S')}.json"
    ev.write_text(json.dumps(res, indent=2, default=str))
    for r in rows:
        print(("HELD  " if r["held"] else "BROKEN") + f"  {r['probe']}  ({r['status']})")
    print(f"sample lot, plain:   {plain['gross_rupees']:,.0f} = {plain['lender_rupees']:,.0f} + "
          f"{plain['truck_rupees']:,.0f} + {plain['farmer_rupees']:,.0f} (best bid {plain['best_bid']})")
    print(f"sample lot, deposit: {deposit['gross_rupees']:,.0f} = {deposit['lender_rupees']:,.0f} + "
          f"{deposit['truck_rupees']:,.0f} + {deposit['farmer_rupees']:,.0f} (best bid {deposit['best_bid']})")
    print(f"slip identical: {same}; ledger ok: {res['sample_lot']['ledger_ok']}")
    print(f"escrow attacks held {held}/{len(rows)}")
    print(f"saved {ev.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
