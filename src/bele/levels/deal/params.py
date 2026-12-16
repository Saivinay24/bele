"""Every number of the deal lock (levels/deal), with where it comes from.

Payment-rail figures are copied from the project's payments note (`docs/PAYMENTS.md` in the project folder, prepared
16 Dec 2026, every row with its source and whether it was read on the primary source). They are named params so a
corrected figure is a one-line change here. Money is in paise unless the name says otherwise.
"""

from __future__ import annotations

# ---------------------------------------------------------------- the binding bid
EARNEST_PCT = 0.05
"""[assumed] The earnest deposit a registered buyer pays into the sale's virtual account with his binding bid: 5% of
the bid value (price x quantity). Chosen for the prototype; to be set with buyers and the escrow partner."""

EARNEST_MIN_PAISE = 1_000_00
"""[assumed] Floor of the deposit, so a small lot still carries a stake: Rs 1,000."""

# ---------------------------------------------------------------- payment rails (simulated bank)
RTGS_MIN_PAISE = 2_00_000_00
"""RTGS minimum Rs 2,00,000, no upper ceiling. Source: RBI RTGS FAQ, https://www.rbi.org.in/Scripts/FAQView.aspx?Id=65
(updated 14 Oct 2026). docs/PAYMENTS.md row 2c, verified 16 Dec 2026."""

IMPS_MAX_PAISE = 5_00_000_00
"""IMPS maximum Rs 5,00,000 per transaction. Source: RBI Statement on Developmental and Regulatory Policies, 8 Oct
2021, https://www.rbi.org.in/Scripts/BS_PressReleaseDisplay.aspx?prid=52368. docs/PAYMENTS.md row 2a, verified on the
RBI announcement 16 Dec 2026 (the current NPCI page was not fetched; a bank may set a lower limit)."""

CASH_BAN_PAISE = 2_00_000_00
"""Cash of Rs 2,00,000 or more is refused: section 269ST of the Income-tax Act 1961, re-enacted as section 186 of the
Income-tax Act 2025 (in force 1 Apr 2026); no exemption for agricultural produce (CBDT Circular 27/2017).
docs/PAYMENTS.md rows 3a, 3b, 3d, verified on secondary copies of the circular and the statute text, 16 Dec 2026."""

CASH_BRANCH_MAX_PAISE = 50_000_00
"""Cash paid in at a bank branch by a walk-in into another person's account: Rs 50,000 per transaction. Source: RBI
(Domestic Money Transfer) Directions 2026, RBI/DPSS/2026-27/476, para 8, 11 Nov 2026. docs/PAYMENTS.md row 4d, verified
16 Dec 2026. Applied here to the sale's virtual account because it is not the buyer's own account."""

CASH_BC_MAX_PAISE = 5_000_00
"""Cash paid in at a banking correspondent (Bank Mitra) into another person's account: Rs 5,000 per transaction (and
Rs 25,000 a month per remitter, not enforced here). Same RBI Directions, docs/PAYMENTS.md row 4d, verified 16 Dec 2026.
Whether the sale's virtual account counts as "another person's account" for a BC is our reading, not a ruling."""

UPI_P2P_MAX_PAISE = 1_00_000_00
"""UPI person to person: Rs 1,00,000 per transaction. Source: RBI statement of 9 Apr 2025,
https://www.rbi.org.in/Scripts/BS_PressReleaseDisplay.aspx?prid=60178. docs/PAYMENTS.md row 1a, verified 16 Dec 2026.
UPI is listed as not available: most lots are above it, and the prototype has no UPI collect flow."""

METHODS = ("neft", "rtgs", "imps", "cash_branch", "cash_bc")
LABELS = {"neft": "NEFT bank transfer", "rtgs": "RTGS bank transfer", "imps": "IMPS bank transfer",
          "cash_branch": "Cash at a bank branch", "cash_bc": "Cash at a banking correspondent (Bank Mitra)",
          "upi": "UPI"}

# ---------------------------------------------------------------- the simulated bank
BANK = {"simulated": True, "partner": "licensed escrow partner bank (simulated)"}
VA_IFSC = "SIMU0BELE01"
"""[ours] A visibly made-up IFSC for the simulated virtual account; no real bank branch has it."""

# ---------------------------------------------------------------- truck by truck (levels/deal/cycle.py)
LOAD_TRANSIT_HOURS = 6
"""[assumed] Hours from loading a load at the farm gate to its delivery at the buyer, for a load before the last. The
delivery is simulated; the next load falls due from then, plus the payment delay the buyer bid with."""

NEXT_LOAD_MIN_HOURS = 2
"""[assumed] A load after the first falls due no sooner than this many hours after the one before it reached the
buyer, even when he bid to pay at once (payment delay 0): time to make the transfer before the first reminder."""
