"""t6: bad input gets a clean 4xx (never 5xx, never silently accepted when absurd), one error shape."""
from common import *

base_lot = {"crop": "maize", "quantity_qtl": 20, "home_mandi": "Davangere", "village_cluster": "Mayakonda"}


def lot(**kw):
    d = dict(base_lot); d.update(kw); return {"farmer_id": "t6", "lot": d}


def dues(**kw):
    d = {"trader_id": "T01", "trader_name": "Manjunath", "principal_rupees": 1000, "days_outstanding": 10}
    d.update(kw)
    b = lot(); b["dues"] = d; return b


cases = [
    ("non-json body", dict(content=b"{not json", headers={"content-type": "application/json"}), "reject"),
    ("empty body", dict(json={}), "reject"),
    ("unknown crop", dict(json=lot(crop="banana")), "reject"),
    ("crop with injection", dict(json=lot(crop="maize'; drop table cases;--")), "reject"),
    ("unknown home mandi", dict(json=lot(home_mandi="Mumbai APMC")), "reject"),
    ("quantity 0", dict(json=lot(quantity_qtl=0)), "reject"),
    ("quantity negative", dict(json=lot(quantity_qtl=-5)), "reject"),
    ("quantity 0.001 qtl (100 g)", dict(json=lot(quantity_qtl=0.001)), "reject"),
    ("quantity 1500 (README says 2 to 500)", dict(json=lot(quantity_qtl=1500)), "reject"),
    ("quantity NaN string", dict(json=lot(quantity_qtl="NaN")), "reject"),
    ("quantity 1e309", dict(content=b'{"farmer_id":"t6","lot":{"crop":"maize","quantity_qtl":1e309,"home_mandi":"Davangere","village_cluster":"Mayakonda"}}', headers={"content-type": "application/json"}), "reject"),
    ("reserve negative", dict(json=lot(reserve_price_per_qtl=-100)), "reject"),
    ("reserve absurd 10 lakh/qtl", dict(json=lot(reserve_price_per_qtl=1e6)), "reject"),
    ("ready_date garbage", dict(json=lot(ready_date="yesterday-ish ###")), "reject"),
    ("village empty", dict(json=lot(village_cluster="")), "reject"),
    ("farmer_id 41 chars", dict(json={"farmer_id": "x" * 41, "lot": base_lot}), "reject"),
    ("dues principal 1e12", dict(json=dues(principal_rupees=1e12)), "reject"),
    ("dues rate 120% pa (max allowed)", dict(json=dues(rate_pa=1.2)), "reject"),
    ("dues unknown trader id", dict(json=dues(trader_id="T999")), "reject"),
    ("dues empty trader name", dict(json=dues(trader_name="")), "reject"),
]
for name, kw, want in cases:
    r = c.post("/api/cases", **kw)
    ok = 400 <= r.status_code < 500
    check(f"listing: {name} -> 4xx", ok, f"{r.status_code} {r.text[:140]}")

# error shape consistency
r1 = c.get("/api/cases/NOPE")
r2 = c.post("/api/cases", json={})
check("unknown case id -> 404", r1.status_code == 404, f"{r1.status_code}")
shape1 = sorted(r1.json().keys()); shape2 = sorted(r2.json().keys())
check("404 and 422 share one error shape", shape1 == shape2, f"{shape1} vs {shape2}")

# reply on unknown case, bad intent
check("reply unknown case 404", reply("NOPE", "yes").status_code == 404)
cid = new_case("t6-r").json()["case_id"]
for intent in ["", "YES!!", "a" * 5000, "store", "choose"]:
    r = reply(cid, intent)
    check(f"reply intent={intent[:12]!r} at consent -> 4xx", 400 <= r.status_code < 500, f"{r.status_code} {r.text[:120]}")
check("consent still pending after bad intents", get(cid)["state"] == "draft")

# bids
reply(cid, "yes")
bad_bids = [
    ("bid price 0", {"price_per_qtl": 0}),
    ("bid price 99999 (100x market)", {"price_per_qtl": 99999}),
    ("bid quantity > lot", {"quantity_qtl": 5000}),
    ("bid unknown mandi", {"mandi": "Atlantis"}),
    ("bid buyer_kind bogus", {"buyer_kind": "bank"}),
    ("bid buyer_name html", {"buyer_name": "<img src=x onerror=alert(1)>"}),
    ("bid payment delay 61", {"payment_delay_days": 61}),
]
for name, over in bad_bids:
    b = {"buyer_name": "Judge Co", "mandi": "Davangere", "price_per_qtl": 1600, "quantity_qtl": 20, "payment_delay_days": 0}
    b.update(over)
    r = c.post(f"/api/buyer/lots/{cid}/bids", json=b)
    check(f"{name} -> 4xx", 400 <= r.status_code < 500, f"{r.status_code} {r.text[:140]}")
# duplicate bids by same buyer
for p in (1600, 1610, 1620):
    c.post(f"/api/buyer/lots/{cid}/bids", json={"buyer_name": "Repeat Bidder", "mandi": "Davangere", "price_per_qtl": p, "quantity_qtl": 20, "payment_delay_days": 0})
advance(300)
st = get(cid)
reps = [b for b in st["bids"] if b.get("buyer_name") == "Repeat Bidder"]
check("same buyer cannot stack several live bids on one lot", len(reps) <= 1 or len(st["withdrawn_bid_ids"]) >= len(reps) - 1, f"{len(reps)} live bids from one buyer")
html = [b for b in st["bids"] if "onerror" in str(b.get("buyer_name"))]
check("html buyer name not stored raw", not html, str(html)[:120])
r = c.post(f"/api/buyer/lots/{cid}/bids", json={"buyer_name": "Late Co", "mandi": "Davangere", "price_per_qtl": 1600, "quantity_qtl": 20, "payment_delay_days": 0})
check("bid after round closed -> 4xx", 400 <= r.status_code < 500, f"{r.status_code}")
r = c.post("/api/buyer/lots/NOPE/bids", json={"buyer_name": "X Co", "mandi": "Davangere", "price_per_qtl": 1600, "quantity_qtl": 20, "payment_delay_days": 0})
check("bid on unknown lot -> 404", r.status_code == 404, f"{r.status_code}")

# demo / tts / voice
for name, path, body in [("advance negative", "/api/demo/advance", {"minutes": -5}), ("advance huge", "/api/demo/advance", {"minutes": 1e9}),
                         ("fail-next unknown", "/api/demo/fail-next", {"kind": "meteor"}), ("tts empty", "/api/tts", {"text": ""})]:
    r = c.post(path, json=body)
    check(f"{name} -> 4xx", 400 <= r.status_code < 500, f"{r.status_code} {r.text[:120]}")
r = c.post("/api/voice/listing", files={"audio": ("x.wav", b"not audio at all", "audio/wav")})
check("voice listing with garbage audio -> 4xx/503 not 500", r.status_code != 500 and r.status_code >= 400, f"{r.status_code} {r.text[:120]}")
r = c.post("/api/voice/listing", files={"audio": ("x.wav", b"0" * (30 * 1024 * 1024), "audio/wav")})
check("voice listing 30 MB upload refused (size cap)", r.status_code in (413, 400, 422, 503), f"{r.status_code} {r.text[:120]}")
r = c.get("/api/../../etc/passwd")
check("path traversal on SPA catch-all", "root:" not in r.text, str(r.status_code))
r = c.get("/..%2f..%2f..%2fpyproject.toml")
check("encoded traversal on SPA catch-all", "[project]" not in r.text, str(r.status_code))
r = c.get("/.env")
check(".env not served", "GEMINI" not in r.text, str(r.status_code))

sys.exit(dump("t6_bad_input"))
