"""Numbers of the seller agent level (L2). Each one: what it is, its source, its date, and "assumed" where it is.

Nothing here moves a default sale: outreach draws from its own seeded stream (no bid moves), and the counter-ask
runs only on a lot whose farmer set a floor (a minimum price) or said his own trader's quote, and only when the
best offer is below it (final spec F2).
"""

# ---------------------------------------------------------------- outreach (simulated channel)
OUTREACH_ANSWER_BY_MESSAGE = 0.7
"""Share of bidders whose bid came in answer to the message; the rest needed a call first. Assumed (16 Dec 2026):
no data on how often traders answer a WhatsApp or SMS message from an unknown sender. Simulated and labelled."""

OUTREACH_CALL_PICKED_UP = 0.6
"""Share of non-bidders who pick up the follow-up call (and then say they will not bid). Assumed, 16 Dec 2026."""

CALL_MINUTES = (1.0, 3.0)
"""Minutes of one outreach call, uniform in this range, rounded to 0.1. Assumed, 16 Dec 2026. Kept for the cost
model (L6) beside the count of messages."""

MESSAGE_MAX_CHARS = 400
"""A model-worded message longer than this is refused and the template is sent. Rule of thumb, 16 Dec 2026: one
SMS-length screen; assumed."""

# ---------------------------------------------------------------- bargaining (F2)
BARGAIN_TOP_N = 2
"""Final spec F2: one counter-ask to the top two bidders."""

BARGAIN_MAX_RAISE_PCT = 0.05
"""The ask is at most this far above the bidder's own price, rounded up to Rs 5. Assumed (16 Dec 2026): a single ask
a trader can say yes to, well inside the bid band buyers already work under (constants.BID_PRICE_BAND 0.6 to 1.5 of
the reference price)."""

PRICE_STEP = 5
"""Rupees: bids are in Rs 5 steps (the simulated buyers round to Rs 5, adapters/simulated.py)."""

# ---------------------------------------------------------------- honesty (GET /api/honesty)
FORECAST_FILE_OF_RECORD = "R-forecast_maize_20261208-0951.json"
"""evidence/README.md marks this file **of record** for the forecast ranges (80% target, 549 held-out forecasts per
horizon). Checked by a test against the README."""

WHERE_WHEN_FILE_OF_RECORD = "R-where-when_maize_20261210-0923.json"
"""evidence/README.md marks this file **of record** for where and when to sell (10 Dec 2026)."""

FORECAST_TARGET = 0.8
"""The ranges are 80% ranges (alpha 0.2 in the file of record)."""
