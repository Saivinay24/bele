"""Every number the retention level uses that is not derived, with its source and date. [assumed] means a placeholder
a pilot must replace; [ours] a product choice we can defend; [source] read from the named document.

Numbers the level reads from the engine are NOT repeated here: WAREHOUSE_LOAN_TO_VALUE (0.70), WAREHOUSE_LOAN_RATE_PA,
MIN_STORE_GAIN_PER_QTL, ALLOW_SPLIT, SPLIT_MIN_FRACTION, CROPS (storable, rent, shrink), BUYER_FEE_PER_QTL,
LAST_LOOK_BEAT_PER_QTL and the truck model all come from bele.constants, so the two can never disagree.
"""

from __future__ import annotations

# ---------------------------------------------------------------- the agenda (F11): phases and alert ticks

PREHARVEST_DAYS = 14
"""[source] Final spec, L5: daily alerts "in the two weeks before harvest". Before that the crop is `growing`."""

GROWING_TICK_DAYS = 7
"""[source] Final spec, L2 and L5: weekly while growing."""

DAILY_TICK_DAYS = 1
"""[source] Final spec: daily in the two weeks before harvest and daily while stored."""

ALERT_CATCHUP_MAX = 14
"""[ours] When the clock jumps (a server that was off, or the demo clock moved weeks), at most this many missed ticks
per item are written as alerts, the latest ones; the count of older ticks not written is kept on the response. So a
jump of a year does not write 365 rows. Nothing else depends on it."""

ALERTS_SHOWN = 10
"""[ours] The newest alerts per item returned on the agenda."""

HARVEST_HORIZON_MAX_DAYS = 120
"""[ours] A standing crop's expected harvest may be at most 120 days ahead (maize is a 90 to 120 day crop; ragi and
tur longer, but a longer wait is entered later). And at most 30 days in the past: an older harvest is a lot to list."""

HARVEST_PAST_MAX_DAYS = 30

ACRES_MAX = 500.0
"""Same bound as a listing (constants.LOT_ACRES_MAX), repeated as the request limit for a standing crop."""

# ---------------------------------------------------------------- floor guarantee (F7): a calculator and a plan

GUARANTEE_FLOOR_SHARE = 0.90
"""[source] Final spec, L5: 90% of the 30-day average modal price."""

GUARANTEE_WINDOW_DAYS = 30
"""[source] Final spec, L5: the 30-day average modal price."""

GUARANTEE_MIN_DAYS_WITH_PRICE = 8
"""[ours] The 30-day average needs at least 8 market days with a price in the window, else no quote (a mandi that
reported twice in a month has no average worth a floor)."""

GUARANTEE_CAP_QTL = 50.0
"""[assumed] The cap per farmer. 50 quintal is about the maize from a 2 hectare holding (UAS Dharwad package of
practices, 25 to 30 qtl per ha, as cited for constants.LOT_QTL_MIN; Agri Census 2015-16: 86% of holdings are under
2 ha). Not from any scheme: a pilot and its funder set the real cap."""

# ---------------------------------------------------------------- sales record for credit

AGRI_YEAR_START_MONTH = 7
"""[source] The agricultural year July to June, as used by the Ministry of Agriculture and Farmers Welfare in its
crop statistics. A sale is put in the agricultural year its date falls in, and in its first half (July to December,
the kharif marketing half) or its second half (January to June, the rabi and summer half). [assumed] that a sale's
date stands for its season: a crop stored and sold months later is counted when it was sold."""

# ---------------------------------------------------------------- crop advisor (F8)

ADVISOR_MIN_SCORE = 0.34
"""[ours] Below this retrieval score the advisor does not answer: it sends the farmer to the Kisan Call Centre. The
score of a passage is the weight of the question's search terms it contains divided by the weight of all the
question's terms (rarer terms weigh more, see advisor.score). Set so that a question sharing only a common word
("maize", "crop") with a passage does not pass; tests/test_retention.py holds examples on both sides."""

ADVISOR_MIN_TERMS = 2
"""[ours] A passage must also contain at least two distinct search terms of the question."""

ADVISOR_HIGH_SCORE = 0.60
"""[ours] The confidence rule: best score at or above this is "high", at or above ADVISOR_MIN_SCORE "medium", below
it the advisor escalates (no answer). The confidence says how well the passages match the question, never whether
the farmer's crop has that problem: every answer also says it is not a diagnosis."""

ADVISOR_TOP_K = 3
"""[ours] At most three passages per answer."""

ADVISOR_PHOTO_MAX_BYTES = 2_000_000
ADVISOR_AUDIO_MAX_BYTES = 2_000_000
ADVISOR_TEXT_MAX_CHARS = 600
"""[ours] Request limits."""

# ---------------------------------------------------------------- gains (GET /api/gains): planned fees, all [assumed]

CAFE_SHARE_OF_BUYER_FEE = 0.40
"""[assumed] docs/BUSINESS.md, "Cafe operator's share: 40% of the buyer fee". Planned, not charged in the prototype."""

LOAN_SOURCING_FEE = 0.005
"""[assumed] docs/BUSINESS.md: 0.5% of a warehouse loan sourced. No public source; to confirm with a lender."""
