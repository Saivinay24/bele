"""Every number of the buyer level (L4), with its source and date, and "assumed" where it is assumed.

Read 16 Dec 2026. Nothing here moves a default sale: the harness registers no buyer identity, sets no private ceiling
and never runs the ring detector.
"""

from __future__ import annotations

# ------------------------------------------------------------------ accounts and identity (decision F9)

KYC_NOTE = ("No KYC provider is connected. Bele checks the format of the phone, bank account and licence numbers only; "
            "it has not verified that they are real or that they are yours.")

PHONE_PATTERN = r"^[6-9]\d{9}$"
"""An Indian mobile number, 10 digits starting 6 to 9. The same rule the farmer route uses (api/app.py OtpIn)."""

BANK_ACCOUNT_PATTERN = r"^\d{9,18}$"
"""[assumed] Indian bank account numbers are 9 to 18 digits. Banks set their own length and no single published
standard was found to cite (16 Dec 2026); spaces and hyphens are removed before the check."""

LICENCE_PATTERN = r"^(?=.*\d)[A-Z0-9/-]{6,20}$"
"""[assumed] A trade or APMC licence number: 6 to 20 letters, digits, slash or hyphen, with at least one digit.
Formats differ by state and by licensing body, and none was found published to check against (16 Dec 2026)."""

LAST_CHARS = 4
"""How many trailing characters of each identity value are kept in clear (the rest only as a salted hash)."""

IDENTITY_FIELDS = ("phone", "bank_account", "licence")

SELF_ROLES = ("buyer", "transporter")
"""Roles that may self-register by phone and one-time code (F9). Never farmer (his own route), never operator."""

DEMO_REGISTERED_BY = "self-registered (demo mode)"

# ------------------------------------------------------------------ needs by voice

NEED_DRAFT_TTL_MINUTES = 30
"""[assumed] A draft need he has not confirmed within 30 minutes is no longer offered for his yes."""

QUINTAL_WORDS_LATIN = ("quintal", "quintals", "qtl", "qtls", "q")
"""Latin spellings of quintal the typed fallback reads (the farmer-language words are in lang/more/buyers.py)."""

# ------------------------------------------------------------------ the buyer agent

NEED_HARVEST_WINDOW_DAYS = 14
"""[assumed] A lot matches a need when its harvest date is unknown, or within 14 days either side of the need's week."""

RANK_RULE = ("open for bids first; then the harvest date nearest the start of your need's week (lots with no date "
             "last); then the nearest by distance from your base mandi; then the larger quantity; then the lot id")

PROPOSAL_STEP_RUPEES = 5
"""The proposed price is rounded DOWN to a multiple of 5 rupees a quintal, the step the simulated buyers bid in
(adapters/simulated.py BuyerNetwork.invite rounds to 5). Rounding down keeps it at or under his ceiling."""

PROPOSAL_RULE = ("Your bid with your own vehicle (pickup at the farm gate), so the truck from the farm to your mandi is "
                 "yours: ceiling = your private max landed price minus that freight (Bele's truck cost model). "
                 "Proposed price = the lower of the ceiling and the market price at your mandi minus the same freight "
                 "(what the farmer would net from a market-rate bid delivered at your mandi), rounded down to 5 rupees. "
                 "No proposal when that falls outside the price band the bid route accepts. Bele never bids by itself: "
                 "you place it with one tap, through the ordinary bid route.")

# ------------------------------------------------------------------ ring-pattern flags (for a human, never a block)

RING_UNDER_PCT = 1.0
"""[assumed] A bid counts as "under the research price" when it is at least 1.0% below the research modal price at
the bid's own delivery mandi."""

RING_BAND_PCT = 0.5
"""[assumed] A "tight band": the members' gaps under the research price differ by at most 0.5 percentage points on
that lot (each bid measured at its own mandi, so a ring that shades every yard's rate by the same amount is caught)."""

RING_MIN_GROUP = 3
"""[assumed] At least 3 buyers bidding together in the band."""

RING_MIN_LOTS = 3
"""[assumed] The same group in the band on at least 3 closed rounds."""

STEP_MIN_WINS = 3
"""[assumed] A buyer who topped at least 3 closed rounds."""

STEP_TOLERANCE_RUPEES = 1.0
"""[assumed] "A fixed step": on every round he topped, his price beat the next highest price by the same amount,
within 1 rupee a quintal, and the step is more than zero."""

SHARED_LAST_FIELDS = ("bank_account", "licence")
"""Shared identity: two buyer identities whose bank account AND licence both end in the same last 4 characters while
the full values differ (an exact repeat is refused at registration), and every registration refused as a duplicate."""

RING_RULES = {
    "tight_band_under_research": (
        f"at least {RING_MIN_GROUP} buyers, on at least {RING_MIN_LOTS} closed rounds, each bid at least "
        f"{RING_UNDER_PCT}% under the research price at its own mandi, their gaps within {RING_BAND_PCT} percentage "
        "points of each other (assumed thresholds)"),
    "fixed_step_winner": (
        f"a buyer who topped at least {STEP_MIN_WINS} closed rounds, each time beating the next highest price by the "
        f"same step (within {STEP_TOLERANCE_RUPEES:g} rupee a quintal, step above zero) (assumed thresholds)"),
    "shared_identity": (
        "a registration refused because a phone, bank account or licence was already on another buyer; or two buyers "
        "whose bank account and licence both end in the same 4 characters (assumed rule)"),
}

REVIEW_OUTCOMES = ("no_ring", "watch", "referred")
"""What the Cafe may write on a flag after looking. None of them blocks a bid or touches a buyer's account."""

RESEARCH_SOURCE_SNAPSHOT = "committed Agmarknet snapshot (bele/market.py)"
RESEARCH_SOURCE_LEVEL = "research level price store (price_obs)"
