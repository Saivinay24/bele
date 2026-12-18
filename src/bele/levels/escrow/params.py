"""Every number of the held-payments level, with where it comes from.

None of these could be cited to a published source on 16 Dec 2026, so each is marked "assumed": a value chosen for
the prototype, to be replaced by what transporters and buyers in the Davangere cluster actually agree to (field calls,
docs/FIELD_CALLS.md). Money is in paise unless the name says otherwise. Nothing here changes a slip figure: these
numbers move only the ledger beside the slip (decision F5).
"""

from __future__ import annotations

# ---------------------------------------------------------------- the transporter's commitment deposit
DEPOSIT_PCT_OF_HIRE = 0.10
"""[assumed] The deposit a registered transporter with a listed vehicle puts up when he accepts a job: 10% of the
job's hire. Taken from his deposit wallet, which is SIMULATED (no money moves in this prototype)."""

DEPOSIT_MIN_PAISE = 200_00
"""[assumed] Floor of the deposit, so a short trip still carries a stake: Rs 200."""

# ---------------------------------------------------------------- no-show and late cancellation by the transporter
NO_SHOW_GRACE_MIN = 60
"""[assumed] Minutes after the loading slot starts within which his pickup proof must arrive. No proof by then is a
no-show: his deposit is forfeited and the truck is rebooked through the existing rebook path."""

TRANSPORTER_LATE_CANCEL_HOURS = 2
"""[assumed] A cancel by him within 2 hours of the loading slot is treated as a no-show (deposit forfeited). Earlier
than that, his deposit is returned in full."""

FORFEIT_TO_FARMER_PCT = 0.50
"""[assumed] How a forfeited deposit is split between the affected parties: half to the farmer whose crop waited,
half to the buyer whose money waited. On a shared truck each lot's part is its share of the load by weight."""

# ---------------------------------------------------------------- late cancellation by the buyer
BUYER_CANCEL_KEEP_PCT = 0.25
"""[assumed] A buyer who cancels after paying in and after a registered transporter accepted the truck: the
transporter keeps 25% of the freight hold (the advance for his job); the buyer gets his pay-in back less that charge.
With no registered transporter on the truck the charge is zero."""

# ---------------------------------------------------------------- reliability score
SCORE_START = 100
"""[assumed] A new transporter starts at 100."""
SCORE_NO_SHOW = -25
"""[assumed] Each no-show (including a late cancel) takes 25 points."""
SCORE_EARLY_CANCEL = -5
"""[assumed] A cancel before the late cut-off takes 5 points: allowed, but not free."""
SCORE_DELIVERED = 5
"""[assumed] Each delivery confirmed by drop proof adds 5 points, never above SCORE_START."""
SCORE_MIN_TO_ACCEPT = 50
"""[assumed] Below 50 he can still see the board but cannot accept a job until the Cafe reviews him."""

# ---------------------------------------------------------------- proof photos
PROOF_MAX_BYTES = 1_500_000
"""[ours] One proof photo is at most 1.5 MB (the disk filled once on this machine: keep it small)."""
PROOF_MAX_PER_KIND = 3
"""[ours] At most 3 photos per job for pickup and 3 for drop."""
PROOF_RADIUS_KM = 40.0
"""[assumed] A pickup photo's location must be within 40 km of the lot's mandi, a drop photo's within 40 km of the
destination mandi (straight line). Village coordinates are not stored, so the mandi is the reference point."""
PROOF_EARLY_HOURS = 2
"""[assumed] Pickup proof is accepted from 2 hours before the loading slot."""

# ---------------------------------------------------------------- vehicles
VEHICLE_KINDS = ("LCV", "truck", "tractor trolley", "pickup", "tempo")
"""[ours] The vehicle types the form offers. Free text is refused so the read-back is clear."""
VEHICLE_MAX_CAPACITY_QTL = 400.0
"""[ours] A 40 tonne cap: anything above is a typing error in this market."""
RATE_PER_KM_MAX_RUPEES = 200.0
MIN_FARE_MAX_RUPEES = 100_000.0
"""[ours] Sanity cap on a posted rate. Bele's own truck model is Rs 32 a km (constants.TRUCK_COST_PER_KM, assumed)."""
