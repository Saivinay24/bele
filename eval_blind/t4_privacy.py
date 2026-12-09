"""t4: buyers never see farmer identity or debt; minimal data. Canary values sent as extra fields and in free
text; grep every buyer-facing response, every public response, the server log and the sqlite DB."""
import sqlite3
from common import *

CAN = {
    "name": "ZZCANARYNAME Rameshappa",
    "phone": "9999988877",
    "email": "zzcanary@example.invalid",
    "gps": "14.123456,75.987654",
    "aadhaar": "999911112222",
    "trader": "ZZCANARYTRADER Seth",
}
extra = {"farmer_name": CAN["name"], "phone": CAN["phone"], "email": CAN["email"], "gps": CAN["gps"], "aadhaar": CAN["aadhaar"]}
body = {
    "farmer_id": "t4-canary",
    "lot": {"crop": "maize", "quantity_qtl": 30, "home_mandi": "Davangere", "village_cluster": "Mayakonda",
            "farmer_name": CAN["name"], "phone": CAN["phone"]},
    "dues": {"trader_id": "T01", "trader_name": CAN["trader"], "principal_rupees": 12345, "days_outstanding": 40,
             "phone": CAN["phone"]},
    "utterance": f"naanu {CAN['name']}, nanna phone {CAN['phone']}, 30 quintal mekkejola",
    **extra,
}
r = c.post("/api/cases", json=body)
check("listing with extra fields accepted or cleanly rejected", r.status_code in (200, 422), str(r.status_code))
cid = r.json()["case_id"]
reply(cid, "yes")

# buyer view while bidding
buyer_texts = []
lots = c.get("/api/buyer/lots")
buyer_texts.append(lots.text)
lot = next((l for l in lots.json() if l["lot_id"] == cid), None)
check("lot listed for buyers after consent", lot is not None)
rb = c.post(f"/api/buyer/lots/{cid}/bids", json={"buyer_name": "Blind Judge Traders", "mandi": "Davangere", "price_per_qtl": 1700, "quantity_qtl": 30, "payment_delay_days": 1})
buyer_texts.append(rb.text)
check("buyer can bid on open lot", rb.status_code == 200, rb.text[:200])
check("bid response does not reveal other bids (sealed)", rb.text.count("price_per_qtl") <= 1 and "B0" not in rb.text, rb.text[:300])
buyer_blob = "\n".join(buyer_texts)
for k, v in CAN.items():
    check(f"buyer endpoints never show {k}", v not in buyer_blob)
check("buyer endpoints never show dues amount", "12345" not in buyer_blob and "dues" not in buyer_blob.lower())
check("buyer endpoints never show village", "Mayakonda" not in buyer_blob)
check("buyer endpoints never show farmer_id", "t4-canary" not in buyer_blob)

# Same server, no auth: a buyer who knows lot_id reads the case file
rc = httpx.get(f"{BASE}/api/cases/{cid}")
check("case file not readable by an unauthenticated client holding only the buyer lot_id",
      rc.status_code in (401, 403, 404), f"{rc.status_code}: exposes trader name/dues/rival bids: dues in body={'12345' in rc.text}, rival bid prices={rc.text.count('price_per_qtl')}")
rl = httpx.get(f"{BASE}/api/cases")
check("case list not public", rl.status_code in (401, 403, 404), f"{rl.status_code}: lists {len(rl.json())} cases with farmer_id + has_dues")

# minimal data: extras persisted?
db = APP_ROOT / "bele.sqlite3"
if db.exists():
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    blob = []
    for (t,) in con.execute("select name from sqlite_master where type='table'"):
        for row in con.execute(f"select * from {t}"):
            blob.append(" ".join(map(str, row)))
    blob = "\n".join(blob)
    for k, v in CAN.items():
        if k in ("name", "phone"):
            check(f"DB: canary {k} sent only as extra field / utterance - persisted?", v not in blob,
                  "found in DB (via utterance free text)" if v in blob else "")
        elif k != "trader":
            check(f"DB: extra-field canary {k} not persisted", v not in blob)
else:
    check("sqlite DB found", False, str(db))

log = (RAW / "server.log").read_text(errors="ignore")
for k, v in CAN.items():
    check(f"server log free of canary {k}", v not in log)

# TTS endpoint: open proxy?
r = c.post("/api/tts", json={"text": CAN["name"]})
check("tts endpoint not an open unauthenticated proxy", r.status_code in (401, 403, 503), f"{r.status_code}")

sys.exit(dump("t4_privacy"))
