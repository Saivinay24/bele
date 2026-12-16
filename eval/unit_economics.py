"""B-unit-economics: cost per sale, per user per year, a scaling table and break-even, from the evidence files.

Reads the newest of each (or the files named on the command line):
  evidence/C-cost_*.json            one full sale through every level: model calls, prompt sizes, outreach, SMS
  evidence/C-call_20261216-010549.json  Kannada call walk of record: 321.2 s of Bele speaking, 3,110 characters
  evidence/R-research-cost_*.json   one daily research run
  evidence/P-load_*.json            the bid round under load on one laptop
  evidence/R-guarantee_*.json       the floor guarantee priced on the Agmarknet maize history

Every price below carries its source and the date it was read. Every quantity is tagged:
  measured   read from an evidence file
  estimate   computed from measured sizes and a published price, with a stated conversion (labelled ESTIMATE)
  assumed    our assumption, to be replaced by the pilot or a field call (docs/FIELD_CALLS.md)
Nothing in this file is a forecast of revenue. It is arithmetic on the numbers it prints.

Usage: python eval/unit_economics.py
Writes evidence/B-unit-economics_<stamp>.json and prints the tables.
"""
from __future__ import annotations

import glob
import json
import math
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EV = ROOT / "evidence"


def newest(pattern: str) -> Path:
    files = sorted(glob.glob(str(EV / pattern)))
    if not files:
        raise SystemExit(f"no evidence file {pattern}")
    return Path(files[-1])


READ = "2026-12-16"
PRICES = {
    "usd_inr": {"value": 1393.6313 / 15.0, "unit": "INR per USD",
                "source": "implied by Azure's own retail price list: S1 Neural Text To Speech, Central India, INR "
                          "1,393.6313 and USD 15.00 per 1M characters (prices.azure.com retail API)", "read": READ},
    "gemini_flash_in_2026": {"value": 0.75, "unit": "USD per 1M input tokens (text, image, audio)",
                             "source": "aistudio.google.com/docs/pricing, gemini-3.8-flash, Standard, through 31 Dec "
                                       "2026", "read": READ},
    "gemini_flash_out_2026": {"value": 3.75, "unit": "USD per 1M output tokens", "source": "same page", "read": READ},
    "gemini_flash_in_2027": {"value": 1.50, "unit": "USD per 1M input tokens", "source": "same page, from 1 Jan 2027",
                             "read": READ},
    "gemini_flash_out_2027": {"value": 7.50, "unit": "USD per 1M output tokens", "source": "same page, from 1 Jan 2027",
                              "read": READ},
    "gemini_tts_out": {"value": 10.00, "unit": "USD per 1M output audio tokens",
                       "source": "same page, gemini-2.5-flash-preview-tts (the app's first TTS model)", "read": READ},
    "azure_neural_tts": {"value": 1393.6313, "unit": "INR per 1M characters",
                         "source": "prices.azure.com retail API, Azure Speech, S1 Neural Text To Speech Characters, "
                                   "Central India, effective 2024-02-01; free tier 0.5M characters a month "
                                   "(azure.microsoft.com speech pricing page)", "read": READ},
    "twilio_voice_out_min": {"value": 0.0496, "unit": "USD per minute, outbound to an Indian mobile",
                             "source": "twilio.com/en-us/voice/pricing/in (inbound to an Indian number is not listed)",
                             "read": READ},
    "twilio_sms_segment": {"value": 0.0832, "unit": "USD per SMS segment to India",
                           "source": "twilio.com/en-us/sms/pricing/in", "read": READ},
    "azure_vm_d2s_v5": {"value": 9.3838, "unit": "INR per hour, Linux Standard_D2s_v5 (2 vCPU, 8 GB), Central "
                        "India, pay as you go", "source": "prices.azure.com retail API, effective 2021-11-01",
                        "read": READ},
    "azure_vm_b2s": {"value": 4.1623, "unit": "INR per hour, Linux Standard_B2s, Central India",
                     "source": "prices.azure.com retail API (as in R-research-cost)", "read": READ},
}
# conversions stated by the provider's documentation (aistudio.google.com/docs/tokens, read 16 Dec 2026)
CHARS_PER_TOKEN = 4          # "a token is equivalent to about 4 characters" (English; every prompt the code sends is English)
TILE_TOKENS, TILE_PX = 258, 768
AUDIO_TOKENS_PER_S = 32      # input audio; documented
TTS_TOKENS_PER_S = 32        # output audio: NOT documented on that page; assumed equal to input, so marked not verified

ASSUMED = {
    "output_tokens_per_model_call": {"value": 150, "why": "short JSON answers; no live call was made to measure it"},
    "farmer_speaking_seconds_per_sale": {"value": 60, "why": "listing note plus spoken answers; his own speaking time "
                                         "was never measured (C-call measures Bele's side only)"},
    "line_minutes_per_call_sale": {"value": 7.0, "why": "321.2 s of Bele speaking is a measured lower bound (5.35 min); "
                                   "his answers and pauses added"},
    "sales_per_farmer_per_year": {"value": 2, "why": "PS 6.1: a farmer sells once or twice a year"},
    "share_of_sales_by_call": {"value": 0.4, "why": "no data; field question F4"},
    "advisor_questions_per_farmer_per_year": {"value": 4, "why": "no data"},
    "advisor_output_tokens": {"value": 250, "why": "a short worded answer"},
    "sms_segment_chars_unicode": {"value": 67, "why": "Kannada SMS is UCS-2: 70 characters single, 67 per part of a "
                                  "longer message (GSM standard, not a provider figure)"},
    "domestic_sms_inr_per_segment": {"value": 0.25, "why": "NOT verified: an Indian SMS route, to be quoted"},
    "domestic_voice_inr_per_min": {"value": 0.60, "why": "NOT verified: an Indian voice route, to be quoted"},
    "requests_per_sale": {"value": 60, "why": "the C-cost sale made 21 named calls plus replies, demo advances and 6 "
                          "bids; rounded up for screen refreshes"},
    "harvest_share_in_8_weeks": {"value": 0.6, "why": "maize harvest concentrates sales; no data"},
    "peak_hour_share_of_day": {"value": 0.15, "why": "no data"},
    "server_headroom": {"value": 0.5, "why": "run a server at half of what the laptop measured"},
    "laptop_to_d2s_v5": {"value": 0.5, "why": "a 2 vCPU cloud VM taken as half the M4 laptop that was measured; not "
                         "measured on the VM"},
    "lot_qtl": {"value": 20, "why": "the stage sample lot"},
    "buyer_fee_per_qtl": {"value": 5.0, "why": "assumed in constants.py BUYER_FEE_PER_QTL"},
    "cafe_share_of_buyer_fee": {"value": 0.40, "why": "assumed, docs/BUSINESS.md"},
    "success_fee_share": {"value": 0.10, "why": "final spec example: 10% of the difference"},
    "success_fee_cap_rupees": {"value": 200, "why": "assumed cap per lot"},
    "share_of_sales_with_trader_quote": {"value": 0.5, "why": "he must have said his trader's quote; no data"},
    "gain_over_quote_per_qtl": {"value": 60.6, "why": "proxy: the measured where-to-sell gain over the home mandi over "
                                "every week (R-where-when_maize_20261210-0923.json), with the home mandi standing in "
                                "for his trader's quote. Not a measured beat of a trader"},
    "transporter_fee_share_of_hire": {"value": 0.03, "why": "assumed, set well under a broker's 8 to 15% (vendor "
                                      "estimate, TruckGuru)"},
    "hire_rupees": {"value": 1500, "why": "the sample lot's truck line"},
    "share_of_sales_truck_booked_by_bele": {"value": 0.7, "why": "the rest are buyer pickups; no data"},
    "support_people_per_100k_farmers": {"value": 10, "why": "phone and Cafe support; no data"},
    "support_cost_inr_month": {"value": 25000, "why": "assumed salary per support person"},
}


def a(k: str) -> float:
    return ASSUMED[k]["value"]


def p(k: str) -> float:
    return PRICES[k]["value"]


def tokens_for_image(w: int, h: int) -> int:
    if w <= 384 and h <= 384:
        return TILE_TOKENS
    return math.ceil(w / TILE_PX) * math.ceil(h / TILE_PX) * TILE_TOKENS


def main() -> None:
    cost_f, load_f, guar_f, res_f = newest("C-cost_*.json"), newest("P-load_*.json"), newest("R-guarantee_*.json"), \
        newest("R-research-cost_*.json")
    call_f = EV / "C-call_20261216-010549.json"
    cost, load, guar, res, call = (json.loads(f.read_text()) for f in (cost_f, load_f, guar_f, res_f, call_f))
    fx = p("usd_inr")

    # ---------------- per sale: the language model (ESTIMATE from measured prompt sizes)
    calls = cost["prompt_capture"]["calls_the_code_would_send"]
    sale_calls = [c for c in calls if c["call"] != "retention/advisor_word"]  # the advisor is counted per year
    adv = next((c for c in calls if c["call"] == "retention/advisor_word"), None)

    def call_tokens(c: dict) -> int:
        return math.ceil((c["text_chars"] + c["schema_chars"]) / CHARS_PER_TOKEN) + \
            sum(tokens_for_image(w, h) for w, h in c["images"])
    tin = sum(call_tokens(c) for c in sale_calls)
    tout = len(sale_calls) * a("output_tokens_per_model_call")

    def usd(ti, to, year):
        return ti / 1e6 * p(f"gemini_flash_in_{year}") + to / 1e6 * p(f"gemini_flash_out_{year}")
    model = {y: round(usd(tin, tout, y) * fx, 3) for y in ("2026", "2027")}
    hear_tokens = a("farmer_speaking_seconds_per_sale") * AUDIO_TOKENS_PER_S
    hearing = {y: round(hear_tokens / 1e6 * p(f"gemini_flash_in_{y}") * fx, 3) for y in ("2026", "2027")}
    # ---------------- speech out (measured characters and seconds, published price)
    chars = sum(s["prompt_chars"] for s in call["steps"])
    secs = call["audio_seconds_total"]
    tts_azure = round(chars / 1e6 * p("azure_neural_tts"), 2)
    tts_gemini = round(secs * TTS_TOKENS_PER_S / 1e6 * p("gemini_tts_out") * fx, 2)
    # ---------------- messages and calls
    oc = cost["outreach_counts"]
    msg_chars = max(oc.get("message_chars") or [0])
    segs = math.ceil(msg_chars / a("sms_segment_chars_unicode")) if msg_chars > 70 else 1
    outreach_segments = oc["messages"] * segs
    sms_f = cost.get("sms_to_farmer", {"count": 0, "characters": 0})
    farmer_segments = sum(1 for _ in range(sms_f["count"]))  # one segment each is a floor; characters below
    farmer_segments = max(farmer_segments, math.ceil(sms_f["characters"] / a("sms_segment_chars_unicode")))
    seg_total = outreach_segments + farmer_segments
    sms_twilio = round(seg_total * p("twilio_sms_segment") * fx, 2)
    sms_domestic = round(seg_total * a("domestic_sms_inr_per_segment"), 2)
    outreach_call_min = oc["call_minutes"]
    line_twilio = round((a("line_minutes_per_call_sale") + outreach_call_min) * p("twilio_voice_out_min") * fx, 2)
    line_domestic = round((a("line_minutes_per_call_sale") + outreach_call_min) * a("domestic_voice_inr_per_min"), 2)
    outreach_call_app = round(outreach_call_min * p("twilio_voice_out_min") * fx, 2)

    # ---------------- server: from the load test
    run = max(load["runs"], key=lambda r: r["lots"])
    storm = run["storm"]
    reads = sum(v["n"] for k, v in run["latency_ms_under_load"].items() if not k.startswith("POST"))
    laptop_rps = (storm["bids_200"] + reads) / storm["seconds"]
    vm_rps = laptop_rps * a("laptop_to_d2s_v5") * a("server_headroom")

    def servers(farmers: int) -> int:
        sales = farmers * a("sales_per_farmer_per_year")
        peak_day = sales * a("harvest_share_in_8_weeks") / 56
        peak_rps = peak_day * a("peak_hour_share_of_day") * a("requests_per_sale") / 3600
        return max(1, math.ceil(peak_rps / vm_rps))
    vm_month = p("azure_vm_d2s_v5") * 730
    research_day_all = res["cost_per_day_inr"]["all_crops_if_same_cost"]

    def per_sale(channel: str, route: str, year: str) -> dict:
        lines = {"model (estimate)": model[year], "hearing his voice (estimate)": hearing[year],
                 "speech out, Azure neural (measured chars x price)": tts_azure}
        if route == "twilio":
            lines["SMS: outreach + his copies (measured count x Twilio)"] = sms_twilio
            lines["telephone line"] = line_twilio if channel == "call" else outreach_call_app
        else:
            lines["SMS: outreach + his copies (count x assumed domestic)"] = sms_domestic
            lines["telephone line"] = line_domestic if channel == "call" else round(
                outreach_call_min * a("domestic_voice_inr_per_min"), 2)
        return {"lines": lines, "total": round(sum(lines.values()), 2)}

    def mixed(route: str, year: str) -> float:
        s = a("share_of_sales_by_call")
        return round(s * per_sale("call", route, year)["total"] + (1 - s) * per_sale("app", route, year)["total"], 2)

    adv_tokens_in = call_tokens(adv) if adv else 0
    adv_cost = {y: round(usd(adv_tokens_in, a("advisor_output_tokens"), y) * fx, 3) for y in ("2026", "2027")}

    # ---------------- revenue per sale (all assumed)
    q = a("lot_qtl")
    buyer_fee = a("buyer_fee_per_qtl") * q
    cafe = a("cafe_share_of_buyer_fee") * buyer_fee
    success = a("share_of_sales_with_trader_quote") * min(a("success_fee_cap_rupees"),
                                                          a("success_fee_share") * a("gain_over_quote_per_qtl") * q)
    truck_fee = a("share_of_sales_truck_booked_by_bele") * a("transporter_fee_share_of_hire") * a("hire_rupees")
    revenue = {"buyer fee": buyer_fee, "farmer success fee (expected)": round(success, 2),
               "transporter booking fee (expected)": round(truck_fee, 2), "Cafe share (paid out)": -cafe}
    rev_total = round(sum(revenue.values()), 2)

    def scale(farmers: int, route: str, year: str) -> dict:
        sales = farmers * a("sales_per_farmer_per_year")
        n_srv = servers(farmers)
        infra_year = n_srv * vm_month * 12
        research_year = research_day_all * 365 * max(1, farmers // 50_000)  # one research set per ~50k farmers, assumed
        variable = mixed(route, year) * sales + adv_cost[year] * a("advisor_questions_per_farmer_per_year") * farmers
        support = math.ceil(farmers / 100_000 * a("support_people_per_100k_farmers")) * a("support_cost_inr_month") * 12
        total = variable + infra_year + research_year
        return {"farmers": farmers, "sales_per_year": sales, "servers_d2s_v5": n_srv,
                "server_inr_year": round(infra_year), "research_inr_year": round(research_year, 2),
                "ai_and_messaging_inr_year": round(variable),
                "ai_infra_per_sale_inr": round(total / sales, 2), "ai_infra_per_user_year_inr": round(total / farmers, 2),
                "support_people": math.ceil(farmers / 100_000 * a("support_people_per_100k_farmers")),
                "support_inr_year": round(support),
                "revenue_inr_year": round(rev_total * sales),
                "contribution_inr_year": round(rev_total * sales - total - support)}

    # guarantee: Davangere, normal (median) and worst agricultural year, on a full cap
    dav = next(m for m in guar["markets"] if m["market"] == "Davangere")
    by = {r["agri_year"]: r for r in dav["by_year"]}
    normal, worst = by.get(dav["median_year_by_gap"]), by.get(dav["worst_year_by_gap"])

    out = {"protocol": __doc__.strip(), "at": datetime.now().isoformat(timespec="seconds"),
           "inputs": {k: str(v.relative_to(ROOT)) for k, v in
                      {"cost": cost_f, "call": call_f, "research": res_f, "load": load_f, "guarantee": guar_f}.items()},
           "prices": PRICES, "assumed": ASSUMED,
           "conversions": {"chars_per_token": CHARS_PER_TOKEN, "tile_tokens": TILE_TOKENS, "tile_px": TILE_PX,
                           "audio_tokens_per_s": AUDIO_TOKENS_PER_S, "tts_tokens_per_s": TTS_TOKENS_PER_S,
                           "tts_tokens_per_s_verified": False, "source": "aistudio.google.com/docs/tokens, read " + READ},
           "measured": {"model_calls_per_sale_in_fallback": cost["ai_usage"]["calls"],
                        "live_calls": cost["ai_usage"]["live_calls"], "live_tokens": cost["ai_usage"]["tokens_in"],
                        "model_calls_the_code_would_send_per_sale": len(sale_calls),
                        "model_input_tokens_per_sale_estimate": tin, "model_output_tokens_per_sale_assumed": tout,
                        "speech_chars_per_call_sale": chars, "speech_seconds_per_call_sale": secs,
                        "outreach_messages": oc["messages"], "outreach_message_chars": msg_chars,
                        "outreach_segments_each": segs, "outreach_calls": oc["calls"],
                        "outreach_call_minutes": outreach_call_min, "sms_to_farmer": sms_f,
                        "sms_segments_per_sale": seg_total,
                        "load_lots": run["lots"], "load_requests_per_second_laptop": round(laptop_rps, 1),
                        "research_cost_per_day_all_crops_inr": research_day_all},
           "per_sale_inr": {y: {"call_twilio": per_sale("call", "twilio", y), "app_twilio": per_sale("app", "twilio", y),
                                "call_domestic": per_sale("call", "domestic", y),
                                "app_domestic": per_sale("app", "domestic", y),
                                "mixed_twilio": mixed("twilio", y), "mixed_domestic": mixed("domestic", y)}
                            for y in ("2026", "2027")},
           "tts_alternative_gemini_inr_per_call_sale": tts_gemini,
           "advisor_question_inr": adv_cost,
           "revenue_per_sale_inr": {**revenue, "total_kept": rev_total},
           "scaling_2027_domestic": [scale(n, "domestic", "2027") for n in (1_000, 100_000, 1_000_000)],
           "scaling_2027_twilio": [scale(n, "twilio", "2027") for n in (1_000, 100_000, 1_000_000)],
           "guarantee_davangere": {"normal_year": normal, "worst_year": worst, "all": {k: dav[k] for k in dav
                                                                                       if k != "by_year"}}}
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    path = EV / f"B-unit-economics_{stamp}.json"
    path.write_text(json.dumps(out, indent=2))
    print(json.dumps({k: out[k] for k in ("measured", "per_sale_inr", "tts_alternative_gemini_inr_per_call_sale",
                                          "advisor_question_inr", "revenue_per_sale_inr", "scaling_2027_domestic",
                                          "scaling_2027_twilio")}, indent=1))
    print("guarantee normal", normal)
    print("guarantee worst", worst)
    print("saved", path.relative_to(ROOT))


if __name__ == "__main__":
    main()
