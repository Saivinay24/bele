"""Thresholds of the flows level. Each one is an assumption for the prototype, said so here."""

STALE_FARMER_HOURS = 6  # assumed: a lot waiting on the farmer's answer this long is worth a call from the Cafe
STALE_FUNDS_HOURS = 24  # assumed: the buyer's money not in settlement after this long is a sale to look at
STALE_TRUCK_HOURS = 48  # assumed: money in, no pickup after this long
TREND_PCT = 2.0  # assumed: today's price this many percent off its 30-day average counts as up or down
TIMELINE_EVENTS = 12  # how many of the latest case events the recovery flow reads (type and age only)
RUNS_KEPT = 50  # flow runs kept for the Cafe to look back on
PRICE_ROWS = 6  # most price rows one analyst step writes; measured: gpt-4o skipped one of 15
