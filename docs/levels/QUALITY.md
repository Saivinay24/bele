# L3 AI quality inspection (maize first)

Package `src/bele/levels/quality/`. Branch `l3-quality`. Decision F4 of the final spec contract.

## What it does

A farmer and a buyer agree a farm lot's price before the truck comes. The usual fight is about quality: the buyer's
man at the gate says the maize is wet or dirty and takes a cut. This level gives both sides the same evidence first.
It is about agreeing a farm lot's price, not factory defect inspection.

1. **The server picks the bags.** The farmer says how many bags the lot has. Bele draws the bag numbers at random
   (5% of the bags, at least one, at most six) and issues a capture code that lives 30 minutes. He cannot choose the
   bags, and starting again keeps the same bags.
2. **Live photos with location and time.** One photo of the grain from each picked bag, one of the moisture meter
   display, one of the sealed sample bag. Each photo must carry the live capture code and a location of 200 m
   accuracy or better; the server stamps its own time. It is re-encoded to 1024 px (EXIF dropped), stored under
   `data/quality/` with its SHA-256, at most 12 photos a lot, 6 MB per upload.
3. **The model reads, code grades.** The model reads the number on the meter display and estimates what it can see
   in the bag photos (foreign matter, other grains, damaged or shrivelled kernels, weevilled kernels, fungus). Code
   checks every figure and puts the lot in a Range of the published e-NAM maize table, worst parameter deciding.
   Every grade says **"AI suggested, not yet validated"**.
4. **Model against meter.** If a person also typed the meter reading and the model's reading differs from it by more
   than the published tolerance (one point), the result is `human_review`, decided by code. The sample cannot be
   sealed until the JanAI Cafe picks a reading or asks for a retake.
5. **The seal.** A QR payload: public lot id, sample number, moisture, grade, one hash over the photo hashes, time,
   and an HMAC with the server's secret.
6. **The rescan at pickup.** The lot's registered transporter or the buyer the farmer chose scans the seal and types
   his own meter reading. Code checks the HMAC against the seal Bele issued, then compares inside the band.
7. **Disputes by the band, edges to a person.** See the rules table. A dispute sends the sealed sample to the yard
   laboratory through the Cafe; the slip still pays on the farm-gate reading. An edge the band does not cover goes to
   the Cafe's human review queue.
8. **The buyer's summary.** Moisture, the suggested grade with its label, sealed or not, the standard. No photo, no
   location, no name, no village.

Per F4 nothing here changes the settlement slip, a price, a bid or who wins. This level writes no event to the case
file; it keeps its own four tables. `settle()` is not edited.

## AI vs rules

| Step | AI (the model, through `ctx.ai.ask_json`) | Rules (code) |
|---|---|---|
| Which bags | none | 5% or at least one (e-NAM sampling), cap of 6, drawn by the server's random source; same bags on restart |
| Capture | none | nonce live and of this lot, location present and accurate, kind allowed, size and count caps, downscale, SHA-256 |
| Moisture | reads the number on the meter display in the photo | the figure must be readable and from 5 to 40%; typed and model readings compared against the one point tolerance |
| Grade | estimates visible percentages and fungus from the bag photos | every estimate must be a number from 0 to 100; the Range comes from the e-NAM table, worst parameter decides; anything else the model says (a price, a grade name, a buyer) is dropped |
| Seal | none | HMAC over the payload; one seal per lot |
| Rescan | none | HMAC and match with the issued seal; match (0.2 points or less), within_band (1 point or less), dispute (more); either side of the 18% no-load line, or a bad seal: human_review |
| Money | none | nothing: the slip pays on the farm-gate weighbridge and meter (simulated) as before |

With no key (`fallback`): the farmer must type the meter reading, it is stored and marked `typed`, no grade is
suggested, and every response says "prototype fallback". The level still runs end to end: start, photos, typed
reading, seal, rescan, the band, the Cafe queue.

## Endpoints

| Method | Path | Who | Returns | Never returns |
|---|---|---|---|---|
| POST | `/api/quality/{cid}/start` | the lot's farmer | bags picked, sample rule with source, capture nonce, expiry, kinds needed, a sentence in his language | |
| POST | `/api/quality/{cid}/photo` | the lot's farmer | photo id, SHA-256, stored size, server time, distance from his mandi, kinds still needed | |
| POST | `/api/quality/{cid}/assess` | the lot's farmer | typed and model readings with labels, moisture and its source, suggested grade or why none, `human_review` when they disagree | a price |
| POST | `/api/quality/{cid}/seal` | the lot's farmer | the QR payload and its fields, sample number | |
| GET | `/api/quality/{cid}` | the lot's farmer | his inspection: bags, photos (kind, hash, time), readings, grade, seal, review status, rescan results | who rescanned by id |
| POST | `/api/quality/rescan` | the lot's registered transporter, or the buyer the farmer chose | result, difference, tolerance, decision, `slip_changed: false` | price, bids, buyer or farmer name, dues |
| GET | `/api/quality/lot/{public_lot_id}` | a registered buyer, for a lot shared with buyers or chosen for him | moisture and source, suggested grade with label, sealed, standard | photo, hash, location, name, village, phone, case id |
| GET | `/api/quality/review` | the Cafe | review rows: case id, kind, reason, readings, status, decisions allowed | price, bid, debt, slip |
| POST | `/api/quality/review/{rid}/resolve` | the Cafe | the decision recorded | |

Every other key gets 401 or 403; a transporter or buyer who is not on the lot gets 404 on a rescan. The three GET
paths are declared in `GETS` for the privacy matrix (`eval/http_attacks.py`).

## Parameters and sources

All in `src/bele/levels/quality/params.py`.

| Name | Value | Source |
|---|---|---|
| Grade table `RANGES` | moisture 12 / 14 / 16; foreign matter 1.5 / 2 / 3; admixture 1 / 2 / 3; damaged and shrivelled 7 / 10 / 15 (% by weight); weevilled 4 / 6 / 10 (% by count), Range-1 / 2 / 3 maximum | e-NAM tradable parameters for maize, "Criteria for Range designation", document "eNam \| Commodity Quality: Maize" (PDF created 27 Aug 2025), https://wdra.gov.in/documents/d/wdra/maize_enam, checked 16 Dec 2026 |
| Fungus | outside the table | same document, section 1: "Free from obnoxious smell and fungus infestation" |
| Sampling `SAMPLE_SHARE`, `SAMPLE_MIN_BAGS` | 5%, at least 1 | same document, section 5: 5% or at least one container, randomly selected |
| `SAMPLE_MAX_BAGS` | 6 | assumed: photo count on a village phone and on the server disk; below the standard's 5% for lots over 120 bags, said in the response (`capped`) |
| `TOLERANCE_POINTS` | 1.0 moisture point | assumed, already published to buyers as `GATE_TOLERANCE_MOISTURE_POINTS` (README step 8) |
| `MATCH_POINTS` | 0.2 | assumed (meter repeatability, not measured here) |
| `REJECT_PCT` | 18% | assumed, already published as `MOISTURE_REJECT_PCT` |
| `NONCE_MINUTES` | 30 | ours |
| `MAX_PHOTOS_PER_LOT`, `MAX_UPLOAD_BYTES`, stored size | 12, 6 MB, 1024 px at JPEG 70 | ours (the disk filled once on 16 Dec 2026) |
| `MAX_ACCURACY_M` | 200 m | assumed |
| `MAX_KM_FROM_HOME_MANDI` | 60 km, then human review | assumed, same ring as the first bid invite |

The older Government of India uniform specification for maize (Kharif Marketing Season 2020-21; moisture 14.0%
maximum, the basis of `MOISTURE_BASE_PCT`) is a procurement specification with one band, not a grading table; the
e-NAM Range table is used because it grades.

## What is simulated, and what was not measured

- The moisture meter, the sealed bag, the weighbridge and the yard laboratory are simulated. The photos, their checks,
  the hashes, the seal and the band are real code.
- **Nothing was measured on real maize samples.** There is no accuracy figure for the model's meter reading or for its
  grade suggestion, and none is reported. The tests use a fake model; the live model has not been run on a real meter
  photo or real grain photos in this build.
- A grain percentage estimated from a photo is a rough visual estimate. The e-NAM method is a weighed laboratory
  sample. That is why the grade is a suggestion and the slip never uses it.

## Not built

- The QR image itself: the server returns the payload text; the phone app (L7) draws the QR.
- The rescanner's own meter photo: his reading is typed.
- Photo-to-photo consistency checks (all photos from one place, one minute). Only distance from the home mandi is
  checked.
- Comparing the inspection reading with the simulated pickup meter reading on the case file.
- Any crop other than maize.
- Native check of the Kannada, Telugu and Hindi sentences (`src/bele/lang/more/quality.py`, machine drafted).

## Evidence

- `tests/test_quality.py`: 26 tests (rules, fallback, capture, live with a fake model, rescan, privacy canaries).
- `eval/attacks_quality.py`: writes `evidence/H-quality_<stamp>.json`.
