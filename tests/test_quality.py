"""L3 AI quality inspection, maize first (bele/levels/quality). Evidence and a suggestion, never the money (F4).

No key and no network: the live path uses a fake model behind the one AI door; the fallback path runs with no key.
Photos go to a folder under tmp_path (BELE_QUALITY_DIR)."""
from __future__ import annotations

import hashlib
import io
import json
import random
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from test_api import CANARY_DUES, CANARY_NAME, CANARY_PHONE, FLAT
from test_roles import FARMER_CANARY, MY_PRICE, H, Stage, _numbers

from bele import constants as C
from bele.adapters.simulated import PriceBook
from bele.api.app import ROOT, create_app
from bele.levels.quality import params as P
from bele.levels.quality import rules as R
from bele.wiring import DEMO_PRICES

DAVANGERE = (14.47, 75.93)  # a farm a kilometre from the Davangere mandi


class SeqGemini:
    """A fake model that answers each call with the next reply (one door: levels/_ai.py ask_json)."""
    models = ("fake-vision",)
    last_model = None
    on_usage = None

    def __init__(self, *replies):
        self.replies, self.bodies = list(replies), []

    def _call(self, models, body, try_timeout=None):
        self.bodies.append(body)
        self.last_model = models[0]
        r = self.replies.pop(0)
        return {"candidates": [{"content": {"parts": [{"text": json.dumps(r)}]}}],
                "usageMetadata": {"promptTokenCount": 800, "candidatesTokenCount": 40}}


def jpeg(seed: int = 0, size=(2400, 1800), fmt="JPEG") -> bytes:
    im = Image.new("RGB", size, ((seed * 37) % 256, (seed * 91) % 256, 120))
    out = io.BytesIO()
    im.save(out, fmt)
    return out.getvalue()


@pytest.fixture()
def st(tmp_path, monkeypatch):
    monkeypatch.setenv("BELE_QUALITY_DIR", str(tmp_path / "quality"))
    app = create_app(f"sqlite:///{tmp_path / 'q.db'}", price_book=PriceBook(DEMO_PRICES, {"maize": "test"}),
                     ranges=FLAT, voice_enabled=False, demo=True)
    with TestClient(app) as c:
        s = Stage(c)
        s.tmp = tmp_path
        yield s


def start(st, cid, bags_total=40):
    r = st.c.post(f"/api/quality/{cid}/start", json={"bags_total": bags_total}, headers=st.farmer[cid])
    assert r.status_code == 200, r.text
    return r.json()


def shoot(st, cid, kind, nonce, *, seed=1, where=DAVANGERE, acc=12.0, data=None, extra=None):
    form = {"kind": kind, "nonce": nonce, "lat": str(where[0]), "lon": str(where[1]), "accuracy": str(acc),
            **(extra or {})}
    return st.c.post(f"/api/quality/{cid}/photo", data=form, headers=st.farmer[cid],
                     files={"image": ("p.jpg", data if data is not None else jpeg(seed), "image/jpeg")})


def shoot_all(st, cid, s, sealed_sample=True):
    for i, k in enumerate(s["kinds_needed"]):
        if k == "sealed_sample" and not sealed_sample:
            continue
        r = shoot(st, cid, k, s["nonce"], seed=i + 1)
        assert r.status_code == 200, r.text


def ready(st, cid, bags_total=40):
    s = start(st, cid, bags_total)
    shoot_all(st, cid, s)
    return s


def assess(st, cid, typed=None):
    return st.c.post(f"/api/quality/{cid}/assess", json={"meter_reading_pct": typed}, headers=st.farmer[cid])


def live(st, *replies) -> SeqGemini:
    fake = SeqGemini(*replies)
    st.app.state.ai.gemini = fake
    return fake


GOOD_GRADE = {"foreign_matter_pct": 1.8, "admixture_pct": 0.5, "damaged_shrivelled_pct": 6.0, "weevilled_pct": 2.0,
              "fungus_seen": False, "confidence": "medium", "note": "clean grain"}


# ---------------------------------------------------------------- the rules in code

def test_bags_follow_the_standard_five_percent_or_one_with_a_cap():
    assert [R.bags_to_sample(n) for n in (1, 7, 20, 21, 40, 100, 120, 121, 400, 2000)] == [1, 1, 1, 2, 2, 5, 6, 6, 6, 6]
    with pytest.raises(ValueError):
        R.bags_to_sample(0)
    b = R.pick_bags(400, random.Random(1))
    assert b == sorted(set(b)) and len(b) == 6 and all(1 <= x <= 400 for x in b)
    assert P.STANDARD["url"].startswith("https://") and P.STANDARD["checked_on"] == "2026-12-16"


def test_the_range_comes_from_the_e_nam_table_and_the_worst_parameter_decides():
    g = R.grade(13.0, {"foreign_matter_pct": 1.0, "admixture_pct": 0.5, "damaged_shrivelled_pct": 6.0,
                       "weevilled_pct": 3.0}, False)
    assert g["range"] == "Range-2" and g["deciding"] == ["moisture_pct"]
    assert R.grade(12.0, {"foreign_matter_pct": 1.5}, False)["range"] == "Range-1"  # the limit itself is inside
    assert R.grade(12.0, {"weevilled_pct": 10.1}, False)["range"] == P.OUTSIDE
    assert R.grade(12.0, {}, True)["range"] == P.OUTSIDE and "fungus_seen" in R.grade(12.0, {}, True)["deciding"]
    assert R.grade(16.0, {"damaged_shrivelled_pct": 15.0}, False)["range"] == "Range-3"
    assert R.grade(12.0, {"price_per_qtl": 0.0}, False)["values"] == {"moisture_pct": 12.0}  # unknown keys dropped


def test_meter_check_and_the_rescan_band():
    assert R.meter_check(13.0, 13.9)["status"] == "agreed" and R.meter_check(13.0, 13.9)["moisture_pct"] == 13.0
    assert R.meter_check(13.0, 14.1)["status"] == "human_review"
    assert R.meter_check(None, 14.0)["source"] == "ai_read" and R.meter_check(14.0, None)["source"] == "typed"
    assert R.compare(14.0, 14.2)["result"] == "match"
    assert R.compare(14.0, 15.0)["result"] == "within_band"
    assert R.compare(14.0, 15.1)["result"] == "dispute"
    assert R.compare(17.5, 18.4)["result"] == "human_review"  # either side of the no-load line, even inside the band
    assert R.compare(18.5, 18.6)["result"] == "match"


def test_the_seal_verifies_and_any_change_breaks_it():
    body = {"v": 1, "lot": "PABC", "sample": "PABC-S1", "moisture": 13.5, "grade": "Range-2", "photos": "ab",
            "at": "2026-12-16T10:00:00"}
    text = R.seal_payload(b"k", body)
    assert R.read_payload(b"k", text)[1] is True
    assert R.read_payload(b"other", text)[1] is False
    d = json.loads(text)
    d["moisture"] = 12.0
    assert R.read_payload(b"k", json.dumps(d))[1] is False
    assert R.read_payload(b"k", "not json") == (None, False)
    assert R.read_payload(b"k", json.dumps({"lot": "x"})) == (None, False)


# ---------------------------------------------------------------- fallback: no key, typed reading, no grade

def test_without_a_key_the_reading_is_typed_and_marked_and_no_grade_is_suggested(st):
    cid = st.list_lot()
    s = ready(st, cid)
    assert s["sample_rule"]["picked_by"] == "server" and len(s["bags"]) == 2 and "section 5" in s["sample_rule"]["source"]
    assert s["say"] and s["say_en"].startswith("Bele picked these bags at random")
    r = assess(st, cid)
    assert r.status_code == 422 and r.json()["error"]["code"] == "TYPE_THE_READING"
    a = assess(st, cid, 13.4).json()
    assert a["moisture_pct"] == 13.4 and a["moisture_source"] == "typed" and a["grade"] is None
    assert a["meter"]["ai"]["mode"] == "fallback" and a["meter"]["ai"]["note"].startswith("prototype fallback")
    assert "no grade suggested" in a["grade_note"] and a["slip_changed"] is False
    sl = st.c.post(f"/api/quality/{cid}/seal", headers=st.farmer[cid]).json()
    assert sl["sealed"] and sl["fields"]["moisture"] == 13.4 and sl["fields"]["grade"] is None
    assert R.read_payload(st.app.state.keys.secret, sl["payload"])[1]
    mine = st.c.get(f"/api/quality/{cid}", headers=st.farmer[cid]).json()
    assert mine["sealed"] and mine["sample_no"] == sl["sample_no"] and len(mine["photos"]) == 4
    usage = st.app.state.ai.meter.summary(cid)
    assert usage["fallback_calls"] == 1 and usage["live_calls"] == 0  # the meter read was tried, no grade call
    assert st.c.post(f"/api/quality/{cid}/seal", headers=st.farmer[cid]).status_code == 409


def test_the_farmer_cannot_choose_the_bags(st):
    cid = st.list_lot()
    s1 = start(st, cid, 400)
    s2 = st.c.post(f"/api/quality/{cid}/start", json={"bags_total": 400, "bags": [1, 2, 3]},
                   headers=st.farmer[cid]).json()
    assert s2["bags"] == s1["bags"] and s2["nonce"] != s1["nonce"] and s2["sample_rule"]["capped"] is True
    r = st.c.post(f"/api/quality/{cid}/start", json={"bags_total": 3}, headers=st.farmer[cid])
    assert r.status_code == 409 and r.json()["error"]["code"] == "BAGS_FIXED"
    assert shoot(st, cid, "bag_9999", s2["nonce"]).status_code == 422  # a bag the server did not pick


def test_only_the_lots_farmer_drives_the_inspection(st):
    cid, other = st.list_lot(), st.list_lot(phone="9900011199")
    for who in ({}, st.buyer, st.tr, st.op, st.demo, st.farmer[other]):
        r = st.c.post(f"/api/quality/{cid}/start", json={"bags_total": 10}, headers=who)
        assert r.status_code in (401, 403), (who, r.status_code)
    s = start(st, other)
    r = st.c.post(f"/api/quality/{cid}/photo", headers=st.farmer[cid], files={"image": ("p.jpg", jpeg(), "image/jpeg")},
                  data={"kind": "meter", "nonce": s["nonce"], "lat": "14.4", "lon": "75.9", "accuracy": "10"})
    assert r.status_code == 404  # no inspection on his own lot; another lot's nonce opens nothing


# ---------------------------------------------------------------- the capture rules

def test_photo_rules_nonce_location_size_type_and_cap(st):
    cid = st.list_lot()
    s = start(st, cid)
    n = s["nonce"]
    assert shoot(st, cid, "meter", "wrong-nonce").status_code == 403
    no_loc = st.c.post(f"/api/quality/{cid}/photo", data={"kind": "meter", "nonce": n}, headers=st.farmer[cid],
                       files={"image": ("p.jpg", jpeg(), "image/jpeg")})
    assert no_loc.status_code == 422
    assert shoot(st, cid, "meter", n, acc=900).json()["error"]["code"] == "LOCATION_TOO_ROUGH"
    assert shoot(st, cid, "selfie", n).status_code == 422
    assert shoot(st, cid, "meter", n, data=b"%PDF-1.4 not a photo").json()["error"]["code"] == "NOT_AN_IMAGE"
    big = shoot(st, cid, "meter", n, data=b"\xff\xd8" + b"0" * (P.MAX_UPLOAD_BYTES + 10))
    assert big.status_code == 413
    ok = shoot(st, cid, "meter", n, seed=5).json()
    assert max(ok["width"], ok["height"]) == P.STORE_LONG_SIDE_PX and ok["km_from_home_mandi"] < 5
    stored = list((st.tmp / "quality").rglob("*.jpg"))
    assert len(stored) == 1 and hashlib.sha256(stored[0].read_bytes()).hexdigest() == ok["sha256"]
    assert stored[0].stat().st_size == ok["bytes"] < 400_000
    for i in range(P.MAX_PHOTOS_PER_LOT - 1):  # retakes count towards the cap
        assert shoot(st, cid, "meter", n, seed=10 + i).status_code == 200
    assert shoot(st, cid, "meter", n, seed=99).json()["error"]["code"] == "PHOTO_CAP"
    assert not (ROOT / "data" / "quality").exists()  # tests never write into the project


def test_an_expired_nonce_is_refused(st):
    cid = st.list_lot()
    s = start(st, cid)
    st.advance(P.NONCE_MINUTES + 1)
    assert shoot(st, cid, "meter", s["nonce"]).json()["error"]["code"] == "NONCE_EXPIRED"
    s2 = start(st, cid)
    assert shoot(st, cid, "meter", s2["nonce"]).status_code == 200


def test_a_photo_far_from_the_lot_opens_a_review_and_blocks_the_seal_until_the_cafe_accepts(st):
    cid = st.list_lot()
    s = start(st, cid)
    shoot_all(st, cid, s)
    far = shoot(st, cid, "sealed_sample", s["nonce"], where=(12.97, 77.59), seed=50).json()  # Bengaluru
    assert far["review_opened"] and far["km_from_home_mandi"] > P.MAX_KM_FROM_HOME_MANDI
    assess(st, cid, 13.0)
    assert st.c.post(f"/api/quality/{cid}/seal", headers=st.farmer[cid]).json()["error"]["code"] == "IN_REVIEW"
    row = st.c.get("/api/quality/review", headers=st.op).json()["rows"][0]
    assert row["kind"] == "photo_far" and row["status"] == "open"
    assert st.c.post(f"/api/quality/review/{row['review_id']}/resolve", json={"decision": "use_ai"},
                     headers=st.op).status_code == 422
    assert st.c.post(f"/api/quality/review/{row['review_id']}/resolve", json={"decision": "accept"},
                     headers=st.farmer[cid]).status_code == 403
    st.c.post(f"/api/quality/review/{row['review_id']}/resolve", json={"decision": "accept"},
              headers=st.op).raise_for_status()
    assert st.c.post(f"/api/quality/{cid}/seal", headers=st.farmer[cid]).status_code == 200


def test_only_maize_for_now(st):
    body = {"lot": {"crop": "ragi", "quantity_qtl": 10, "home_mandi": "Davangere", "village_cluster": "Mayakonda"}}
    r = st.c.post("/api/cases", json=body, headers=st.person(CANARY_PHONE))
    if r.status_code != 200:
        pytest.skip("ragi is not a listable crop in this build")
    v = r.json()
    r = st.c.post(f"/api/quality/{v['case_id']}/start", json={"bags_total": 10}, headers=H(v["farmer_key"]))
    assert r.status_code == 422 and r.json()["error"]["code"] == "CROP_NOT_COVERED"


# ---------------------------------------------------------------- live: the model reads, code grades

def test_live_the_model_reads_the_meter_and_code_grades_by_the_table(st):
    cid = st.list_lot()
    ready(st, cid)
    events_before = [e.model_dump(mode="json") for e in st.view(cid).events]
    fake = live(st, {"readable": True, "moisture_pct": 13.6},
                {**GOOD_GRADE, "price_per_qtl": 9999, "grade": "Range-1", "winner": "B10"})
    a = assess(st, cid, 13.9).json()
    assert a["status"] == "assessed" and a["moisture_pct"] == 13.9 and a["moisture_source"] == "typed_and_ai_agree"
    assert a["meter"]["ai"] == {"moisture_pct": 13.6, "label": P.AI_LABEL, "ai": True, "mode": "live",
                                "model": "fake-vision"}
    g = a["grade"]
    # moisture 13.9 and foreign matter 1.8 are Range-2; the model's own "Range-1" and its price are dropped
    assert g["range"] == "Range-2" and g["label"] == P.AI_LABEL and g["mode"] == "live" and g["decided_by"].startswith("code")
    assert "9999" not in json.dumps(a) and "B10" not in json.dumps(a)
    assert a["say_en"].startswith("AI suggested, not yet validated: Range-2")
    parts = fake.bodies[1]["contents"][0]["parts"]
    assert len(parts) == 3 and all(p["inline_data"]["mime_type"] == "image/jpeg" for p in parts[:2])  # two bag photos
    sl = st.c.post(f"/api/quality/{cid}/seal", headers=st.farmer[cid]).json()
    assert sl["fields"]["grade"] == "Range-2" and sl["grade_label"] == P.AI_LABEL
    # F4: nothing on the case file moved (no event, no price, no slip)
    assert [e.model_dump(mode="json") for e in st.view(cid).events] == events_before
    u = st.app.state.ai.meter.summary(cid)
    assert u["live_calls"] == 2 and u["tokens_in"] == 1600


def test_live_with_no_typed_reading_the_model_reading_is_used_and_labelled(st):
    cid = st.list_lot()
    ready(st, cid)
    live(st, {"readable": True, "moisture_pct": 15.2}, GOOD_GRADE)
    a = assess(st, cid).json()
    assert a["moisture_pct"] == 15.2 and a["moisture_source"] == "ai_read" and a["grade"]["range"] == "Range-3"


def test_model_and_meter_beyond_the_tolerance_go_to_human_review_decided_by_code(st):
    cid = st.list_lot()
    ready(st, cid)
    live(st, {"readable": True, "moisture_pct": 16.5})
    a = assess(st, cid, 13.0).json()
    assert a["status"] == "human_review" and a["grade"] is None and a["moisture_pct"] is None
    assert a["meter"]["difference_points"] == 3.5 and a["decided_by"] == "code"
    assert st.c.post(f"/api/quality/{cid}/seal", headers=st.farmer[cid]).json()["error"]["code"] == "NOT_ASSESSED"
    rows = st.c.get("/api/quality/review?status=open", headers=st.op).json()["rows"]
    assert [r["kind"] for r in rows] == ["meter_disagreement"]
    assert rows[0]["readings"] == {"typed_pct": 13.0, "ai_pct": 16.5}
    st.c.post(f"/api/quality/review/{rows[0]['review_id']}/resolve", json={"decision": "use_typed", "note": "meter ok"},
              headers=st.op).raise_for_status()
    sl = st.c.post(f"/api/quality/{cid}/seal", headers=st.farmer[cid]).json()
    assert sl["fields"]["moisture"] == 13.0 and sl["moisture_source"] == "typed_cafe_resolved"
    assert st.c.post(f"/api/quality/review/{rows[0]['review_id']}/resolve", json={"decision": "use_ai"},
                     headers=st.op).status_code == 409


def test_a_model_answer_that_fails_the_checks_gives_no_grade(st):
    cid = st.list_lot()
    ready(st, cid)
    live(st, {"readable": True, "moisture_pct": 99.0})  # not a grain meter reading
    r = assess(st, cid)
    assert r.status_code == 422 and r.json()["error"]["code"] == "TYPE_THE_READING"
    live(st, {"readable": True, "moisture_pct": 13.0}, {**GOOD_GRADE, "foreign_matter_pct": 150})
    a = assess(st, cid).json()
    assert a["grade"] is None and "failed the checks" in a["grade_note"]
    live(st, {"readable": False, "moisture_pct": None})
    a = assess(st, cid, 14.0).json()
    assert a["moisture_source"] == "typed" and a["meter"]["ai"]["rejected_by_code"] is True


def test_assess_needs_the_meter_and_every_picked_bag(st):
    cid = st.list_lot()
    s = start(st, cid)
    shoot(st, cid, "meter", s["nonce"])
    r = assess(st, cid, 13.0)
    assert r.status_code == 409 and r.json()["error"]["missing"] == [f"bag_{b}" for b in s["bags"]]


# ---------------------------------------------------------------- rescan at pickup

def sold_and_sealed(st, typed=13.5, **kw):
    cid = st.list_lot(**kw)
    st.sell(cid)
    ready(st, cid)
    assess(st, cid, typed)
    sl = st.c.post(f"/api/quality/{cid}/seal", headers=st.farmer[cid]).json()
    return cid, sl["payload"]


def take_job(st, who=None):
    jid = st.jobs(who)["jobs"][0]["job_id"]
    st.c.post(f"/api/transporter/jobs/{jid}/accept", headers=who or st.tr).raise_for_status()


def rescan(st, who, payload, pct):
    return st.c.post("/api/quality/rescan", json={"payload": payload, "moisture_pct": pct}, headers=who)


def test_the_lots_transporter_rescans_and_the_band_decides(st):
    cid, payload = sold_and_sealed(st)
    other = H(st.register("Other Lines")["transporter_key"])
    assert rescan(st, st.tr, payload, 13.5).status_code == 404  # the standby truck holds it, not him yet
    take_job(st)
    assert rescan(st, other, payload, 13.5).status_code == 404  # a transporter who does not hold this lot
    for who in (st.farmer[cid], st.op, st.demo, {}):
        assert rescan(st, who, payload, 13.5).status_code in (401, 403)
    got = [rescan(st, st.tr, payload, x).json() for x in (13.6, 14.4, 15.0)]
    assert [g["result"] for g in got] == ["match", "within_band", "dispute"]
    assert all(g["seal_verified"] and g["slip_changed"] is False and g["decided_by"] == "code" for g in got)
    rows = st.c.get("/api/quality/review", headers=st.op).json()["rows"]
    assert [r["kind"] for r in rows] == ["lab_sample"]
    mine = st.c.get(f"/api/quality/{cid}", headers=st.farmer[cid]).json()
    assert [x["result"] for x in mine["rescans"]] == ["match", "within_band", "dispute"]
    assert mine["say_en"].startswith("The moisture read at loading differs beyond the tolerance")


def test_a_tampered_or_forged_seal_goes_to_human_review(st):
    _cid, payload = sold_and_sealed(st)
    take_job(st)
    d = json.loads(payload)
    d["moisture"] = 11.0  # the farmer would like a drier sample on the seal
    t = rescan(st, st.tr, json.dumps(d), 11.0).json()
    assert t["result"] == "human_review" and t["seal_verified"] is False and t["sealed_moisture_pct"] is None
    assert rescan(st, st.tr, "garbage", 13.0).status_code == 400
    d2 = json.loads(payload)
    d2["lot"] = "PNOSUCHLOT0"
    assert rescan(st, st.tr, json.dumps(d2), 13.0).status_code == 404
    assert [r["kind"] for r in st.c.get("/api/quality/review", headers=st.op).json()["rows"]] == ["seal_invalid"]


def test_readings_either_side_of_the_no_load_line_are_a_human_edge(st):
    _cid, payload = sold_and_sealed(st, typed=17.6)
    take_job(st)
    r = rescan(st, st.tr, payload, 18.3).json()
    assert r["result"] == "human_review" and r["seal_verified"] is True
    assert st.c.get("/api/quality/review", headers=st.op).json()["rows"][0]["kind"] == "rescan_edge"


def test_the_chosen_buyer_may_rescan_and_no_other_buyer(st):
    rival = st.c.post("/api/operator/buyers", json={"name": "Rival Traders", "mandi": "Davangere"}, headers=st.op).json()
    _cid, payload = sold_and_sealed(st)
    assert rescan(st, st.buyer, payload, 13.5).json()["result"] == "match"
    assert rescan(st, H(rival["buyer_key"]), payload, 13.5).status_code == 404
    assert rescan(st, H(st.app.state.keys.issue("buyer", "WNOBODY")), payload, 13.5).status_code == 404


# ---------------------------------------------------------------- the buyer's summary and privacy

def test_the_buyers_summary_has_no_photo_location_name_or_village(st):
    cid = st.list_lot()
    st.open_round(cid)
    ready(st, cid)
    live(st, {"readable": True, "moisture_pct": 13.6}, GOOD_GRADE)
    assess(st, cid, 13.9)
    st.c.post(f"/api/quality/{cid}/seal", headers=st.farmer[cid]).raise_for_status()
    pid = st.app.state.keys.public_lot_id(cid)
    r = st.c.get(f"/api/quality/lot/{pid}", headers=st.buyer)
    assert r.status_code == 200, r.text
    s = r.json()
    assert s["moisture_pct"] == 13.9 and s["suggested_grade"]["range"] == "Range-2" and s["sealed"] is True
    assert s["label"] == P.AI_LABEL and s["suggested_grade"]["label"] == P.AI_LABEL and s["standard"]["url"]
    text = r.text
    v = st.view(cid)
    shas = [p["sha256"] for p in st.app.state.quality.photos(cid)]
    for w in [FARMER_CANARY, CANARY_PHONE, CANARY_NAME, str(CANARY_DUES), "Mayakonda", cid, v.farmer_id, "lat",
              "lon", "14.47", "75.93", "photo", ".jpg", *shas]:
        assert w not in text, w
    for who in ({}, st.farmer[cid], st.tr, st.op, st.demo):
        assert st.c.get(f"/api/quality/lot/{pid}", headers=who).status_code in (401, 403)
    assert st.c.get("/api/quality/lot/PNOSUCH0000", headers=st.buyer).status_code == 404


def test_a_lot_not_shared_with_buyers_has_no_summary(st):
    cid = st.list_lot()  # never shared: the farmer has not said yes
    ready(st, cid)
    assess(st, cid, 13.0)
    pid = st.app.state.keys.public_lot_id(cid)
    assert st.c.get(f"/api/quality/lot/{pid}", headers=st.buyer).status_code == 404


def test_privacy_canary_the_cafe_row_and_the_transporter_rescan_carry_no_price_debt_or_name(st):
    cid, payload = sold_and_sealed(st, typed=13.5)
    take_job(st)
    seen_tr = [rescan(st, st.tr, payload, x).text for x in (15.2, 13.5)]
    rows = st.c.get("/api/quality/review", headers=st.op)
    assert rows.status_code == 200 and rows.json()["rows"]
    v = st.view(cid)
    words = [CANARY_NAME, str(CANARY_DUES), f"{CANARY_DUES:,}", FARMER_CANARY, CANARY_PHONE, v.farmer_id, "Shiva Agro",
             "T01", "Mayakonda"] + [b["buyer_name"] for b in v.bids]
    forbidden = {float(CANARY_DUES), float(CANARY_DUES * 100), float(MY_PRICE)}
    forbidden |= {float(b["price_per_qtl"]) for b in v.bids} | {float(r.get("in_hand_paise") or -1) for r in v.ranking}
    if v.funds:
        forbidden |= {float(x) for x in v.funds.values() if isinstance(x, (int, float)) and not isinstance(x, bool)}
    forbidden -= {0.0, -1.0}
    for t in [*seen_tr, rows.text]:
        clean = re.sub(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2}(\.\d+)?)?", "<time>", t)
        for w in words:
            assert not re.search(r"(?<![A-Za-z0-9])" + re.escape(str(w)) + r"(?![A-Za-z0-9])", clean), w
        assert not (forbidden & set(_numbers(json.loads(t))))
    names = set(_keys([json.loads(t) for t in [*seen_tr, rows.text]]))
    for k in ("price", "bid", "dues", "paise", "lender", "name", "village", "phone"):  # slip_changed is a false flag
        assert not any(k in n for n in names), (k, names)


def _keys(x):
    if isinstance(x, dict):
        for k, v in x.items():
            yield k
            yield from _keys(v)
    elif isinstance(x, list):
        for v in x:
            yield from _keys(v)


def test_every_quality_get_refuses_the_wrong_roles(st):
    cid = st.list_lot()
    gets = {f"/api/quality/{cid}": "farmer", "/api/quality/review": "operator",
            f"/api/quality/lot/{st.app.state.keys.public_lot_id(cid)}": "buyer"}
    keys = {"farmer": st.farmer[cid], "buyer": st.buyer, "transporter": st.tr, "operator": st.op, "demo": st.demo}
    for url, role in gets.items():
        assert st.c.get(url).status_code == 401
        for r, k in keys.items():
            code = st.c.get(url, headers=k).status_code
            assert (code in (200, 404)) if r == role else code == 403, (url, r, code)


def test_the_level_is_declared_for_the_privacy_matrix():
    from bele.levels import declared_gets

    d = declared_gets()
    assert "/api/quality/{cid}" in d["gets"]["farmer"] and "/api/quality/review" in d["gets"]["operator"]
    assert "/api/quality/lot/{public_lot_id}" in d["gets"]["buyer"]


def test_data_quality_is_ignored_by_git():
    assert "data/quality/" in (ROOT / ".gitignore").read_text().splitlines()
    assert Path(P.__file__).name == "params.py" and C.GATE_TOLERANCE_MOISTURE_POINTS == P.TOLERANCE_POINTS
