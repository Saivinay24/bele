"""Every number of the quality level, with its source and the date it was checked. "assumed" means a placeholder to
agree with buyers and the Cafe before a pilot; "ours" means a design choice of Bele with its reason.

Nothing here was measured on real maize samples. No accuracy figure exists for the model's meter reading or its
grade suggestion, so none is reported anywhere: every grade says AI_LABEL.
"""

from __future__ import annotations

from bele import constants as C

AI_LABEL = "AI suggested, not yet validated"
"""[ours] On every grade and every model-read moisture figure (final spec L3: label it unless measured on real samples)."""

CROPS = ("maize",)
"""[ours] Maize first (final spec L3). Another crop is refused until its standard is added below."""

# ------------------------------------------------------------------ the grade standard

STANDARD = {
    "name": "e-NAM tradable parameters for maize (Criteria for Range designation)",
    "publisher": "National Agriculture Market (e-NAM), Government of India; copy hosted by the Warehousing "
                 "Development and Regulatory Authority (WDRA)",
    "document": "eNam | Commodity Quality: Maize (PDF, created 27 Aug 2025)",
    "url": "https://wdra.gov.in/documents/d/wdra/maize_enam",
    "checked_on": "2026-12-16",
    "note": "Range-1 is the best. A lot is in the best Range whose every limit it meets; a lot above every Range-3 "
            "limit is outside the table. The standard also says maize shall be free from fungus infestation.",
}
"""[research] The official grade table the suggestion is graded against. Read on 2026-12-16 from the URL above."""

# parameter -> (Range-1, Range-2, Range-3) maximum, as printed in STANDARD (% by weight; weevilled % by count)
RANGES: dict[str, tuple[float, float, float]] = {
    "moisture_pct": (12.0, 14.0, 16.0),
    "foreign_matter_pct": (1.5, 2.0, 3.0),
    "admixture_pct": (1.0, 2.0, 3.0),
    "damaged_shrivelled_pct": (7.0, 10.0, 15.0),
    "weevilled_pct": (4.0, 6.0, 10.0),
}
"""[research] STANDARD section 4 A (essential parameters), every value copied as printed."""

RANGE_NAMES = ("Range-1", "Range-2", "Range-3")
OUTSIDE = "outside Range-3"

# ------------------------------------------------------------------ which bags are photographed

SAMPLE_SHARE = 0.05
SAMPLE_MIN_BAGS = 1
"""[research] STANDARD section 5 (Sampling): "5 % or minimum one container shall be randomly selected for sampling".
A bag is the container here. The server draws the bag numbers with the operating system's random source; the
farmer cannot choose them, and a second start on the same lot keeps the same bags."""

SAMPLE_MAX_BAGS = 6
"""[assumed] Cap on bags photographed per lot so a large lot does not mean dozens of photos on a village phone and
on the server's disk (5% of 400 bags would be 20). Below the standard's 5% for lots over 120 bags: said on screen."""

BAGS_MAX = 2000
"""[ours] Largest bag count accepted (a lot is at most 500 quintal; a bag is rarely under 25 kg)."""

# ------------------------------------------------------------------ capture rules

NONCE_MINUTES = 30
"""[ours] A capture nonce lives this long. Photos must be taken in the app inside this window, not picked from a
gallery days later."""

MAX_PHOTOS_PER_LOT = 12
"""[ours] Hard cap on photos stored for one lot, retakes included (the server disk filled once on 16 Dec 2026)."""

MAX_UPLOAD_BYTES = 6 * 1024 * 1024
"""[ours] Largest upload read. A phone JPEG is usually 2 to 5 MB."""

STORE_LONG_SIDE_PX = 1024
STORE_JPEG_QUALITY = 70
"""[ours] Stored photos are re-encoded to at most 1024 px on the long side at JPEG quality 70 (about 100 to 250 KB):
enough to read a meter display and see grains, small on disk. Re-encoding also drops the phone's EXIF data."""

MAX_ACCURACY_M = 200.0
"""[assumed] A photo whose reported location accuracy is worse than this is refused: the location is part of the
evidence. Phone GPS outdoors is usually 5 to 30 m."""

MAX_KM_FROM_HOME_MANDI = 60.0
"""[assumed] A photo taken farther than this from the lot's home mandi is stored but opens a human review row
(same ring as the first bid invite, C.INVITE_RADIUS_KM)."""

# ------------------------------------------------------------------ the band and the dispute rule

TOLERANCE_POINTS = C.GATE_TOLERANCE_MOISTURE_POINTS
"""[assumed, published] One point of moisture: the gate tolerance buyers already see before they bid (constants.py,
README step 8). Used twice: (1) the model's reading of the meter photo against the reading a person typed from the
same meter, and (2) the sealed reading against the rescan at pickup."""

MATCH_POINTS = 0.2
"""[assumed] Two readings this close are a "match" (common grain meters show one decimal and repeat within about
0.1 to 0.2 points on the same sample; not measured here)."""

REJECT_PCT = C.MOISTURE_REJECT_PCT
"""[assumed, published] Above this reading at pickup the lot is not loaded (constants.py). Two readings on either
side of this line is an edge the band does not decide: human review."""

METER_MIN_PCT, METER_MAX_PCT = 5.0, 40.0
"""[ours] A meter reading outside this range is not a grain moisture reading (same bounds as the lot's moisture)."""
