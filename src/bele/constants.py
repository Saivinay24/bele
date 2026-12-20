"""Every tunable number in Bele lives here, with where it came from.

Provenance tags: [brief] = Tech4Bharat PS 6.1 text, [research] = bele-research/research/*.md
(sources linked there), [ours] = a product choice we made and can defend, [assumed] = a
placeholder we expect a field visit to replace. Domain code never hardcodes a number.
"""

from __future__ import annotations

from dataclasses import dataclass

# ---------------------------------------------------------------- money and credit

INFORMAL_RATE_PA = 0.36
"""[research] Modal informal interest rate for small and marginal farmers (RBI study, NSSO 70th round).
Used as the farmer's opportunity cost of waiting for money."""

WAREHOUSE_LOAN_RATE_PA = 0.125
"""[research] Warehouse receipt pledge loan rate, about 12.5% a year (company-sourced, marked as such)."""

WAREHOUSE_LOAN_TO_VALUE = 0.70
"""[assumed] Loan to value on pledged produce. Banks lend 60 to 75% against eNWRs; we take a middle value."""

DEFAULT_TRADER_RATE_PA = 0.24
"""[research] Lower end of the 24 to 36% commission agents charge on input advances. Used only when the
farmer does not state a rate; the farmer always confirms the dues before settlement."""

COMMISSION_PCT_FARMER = 0.0
"""[ours] Karnataka APMC rules put commission on the buyer; bids are quoted net of commission.
Configurable per market because fruit and vegetable yards in the south often deduct it from the farmer."""

TIED_SALE_DISCOUNT = 0.07
"""[assumed, simulation only] How far below the open market the simulated lender quotes a farmer he has tied.
No public dataset measures this per lot (research/01_problem_evidence.md), so it is NOT evidence of anything. It
is used only as the simulated lender's opening quote when the farmer did not say what he was quoted. The real
figure is what `Lot.trader_quote_per_qtl` collects, lot by lot."""

WEIGHMENT_LOSS_PCT = 0.01
"""[assumed] Weighment and handling deduction at pickup (1%). Field visit to confirm."""

# ---------------------------------------------------------------- transport

TRUCK_CAPACITY_QTL = 70.0
"""[assumed] A 7-tonne light commercial truck, the common rural hire."""

TRUCK_COST_PER_KM = 32.0
"""[assumed] Rs per km for a 7 t truck, loaded one way (Karnataka 2026 hire rates are Rs 28 to 38/km)."""

TRUCK_MIN_FARE = 1500.0
"""[assumed] Minimum hire for a short trip."""

KM_PER_TRANSIT_DAY = 300.0
"""[ours] Distance a truck covers in a day on rural roads, for spoilage in transit."""

# ---------------------------------------------------------------- crops


@dataclass(frozen=True)
class CropProfile:
    name: str
    storable: bool
    spoilage_per_day_ambient: float  # fraction of value lost per day without storage
    shrink_per_month_stored: float  # weight loss per month in a warehouse
    storage_cost_per_qtl_month: float  # Rs per quintal per month

    @property
    def kannada(self) -> str:
        """The crop's Kannada name; every language's name is in its table (bele/lang/)."""
        from bele.lang import get

        return get("kn").crops[self.name]

    def local_name(self, lang: str) -> str:
        from bele.lang import get

        return get(lang).crops[self.name]


CROPS: dict[str, CropProfile] = {
    # [research]/[assumed] Onion: storable 3 to 5 months in ventilated storage; 1 to 2%/month shrink is the
    # usual planning figure. Ambient spoilage after harvest is low for a few days.
    "onion": CropProfile("onion", True, 0.005, 0.02, 20.0),
    "potato": CropProfile("potato", True, 0.004, 0.015, 35.0),  # cold storage rate
    "maize": CropProfile("maize", True, 0.0005, 0.005, 10.0),
    "ragi": CropProfile("ragi", True, 0.0003, 0.003, 10.0),
    "tur": CropProfile("tur", True, 0.0003, 0.003, 10.0),
    # Tomato: not storable without cold chain; ambient losses of several percent per day.
    "tomato": CropProfile("tomato", False, 0.06, 1.0, 0.0),
}

# ---------------------------------------------------------------- auction and agent

MATCH_WINDOW_MINUTES = 120
"""[research] design/04: the trader who advanced inputs gets a 2 hour last look."""

LAST_LOOK_BEAT_PER_QTL = 10.0
"""[ours] The lender's last look is not a free match. To take the lot he must leave the farmer at least this much
more per quintal than the best open bid does. A straight match lets him see the market for nothing and teaches
outside buyers to stay away; a beat pays the farmer for the look. Rs 10 is one bid increment; to agree with
buyers and lenders before a pilot."""

BUYER_FEE_PER_QTL = 10.0
"""[assumed] What the winning buyer pays Bele per quintal he wins (docs/BUSINESS.md). Shown on every lot before he
bids, so it is priced into the bid and never taken from the farmer. Not charged in the prototype's settlement."""

GATE_TOLERANCE_WEIGHT_PCT = 0.005
GATE_TOLERANCE_MOISTURE_POINTS = 1.0
"""[assumed] How far the buyer's own reading at his gate may differ from the farm-gate reading before it counts as
a dispute: half a percent of weight, one point of moisture. Inside this, the farm-gate reading stands. Outside it,
the sample sealed at loading goes to the yard laboratory through the Cafe; the farm-gate reading is what the slip
pays meanwhile. Placeholders to agree with buyers before a pilot."""

NO_PAYIN_COOLDOWN_DAYS = 30
"""[ours] A buyer who wins a lot and never pays in is not invited to bid for this many days. Winning costs nothing
until he pays, so without this a bid would be a free option on the farmer's crop."""

MIN_BIDS_TO_RANK = 2
"""[ours] With fewer than two firm bids there is no market signal; the agent widens the invite radius."""

INVITE_RADIUS_KM = 60.0
"""[ours] First invite ring: buyers within 60 km. Doubled once if too few bids arrive."""

BID_ROUND_MINUTES = 240
"""[ours] Sealed bid round length (4 hours) so the farmer gets a same-day answer."""

APPROVAL_TTL_MINUTES = 60
"""[ours] A spoken yes is valid for one hour and one exact action and amount. After that the agent asks again."""

MAX_RECOVERY_ATTEMPTS = 3
"""[ours] After 3 failed recoveries (buyers backing out, trucks cancelling) the agent stops and asks the farmer."""

SAME_DAY_PAYIN_HOURS = 4
"""[ours] A registered buyer who bids "pay the same day" has this long from the farmer's yes before his pay-in is due
and the first reminder can go out. Without it the due time was the moment of the yes, so the farmer was told "the
buyer's money has not come" a few seconds after agreeing the sale (found 17 Dec 2026). Simulated buyers are not
touched: they pay at their due time as before."""

PAYMENT_CHASE_HOURS = (2, 24, 48)
"""[ours] The buyer's money must be in the settlement account BEFORE a truck is booked. If it is not there on
the day he promised, the agent reminds him this many hours later (one reminder each). After the last one the
bid is dropped and the farmer hears the remaining offers. His crop never left the farm."""

MOISTURE_BASE_PCT = {"maize": 14.0}
"""[research] Moisture a bid is priced for. 14% is the maximum in the Government of India uniform (FAQ)
specification for maize. Crops with no entry are sold on the declared grade with no moisture table."""

MOISTURE_CUT_PER_POINT = 0.015
"""[assumed] Price cut per percentage point of moisture above the base, read at pickup (1.5% of price per
point). A placeholder to agree with buyers before a pilot; what matters is that the table is fixed and shown to
buyers before they bid, so nobody can invent a deduction at the gate."""

MOISTURE_REJECT_PCT = {"maize": 18.0}
"""[assumed] Above this reading at pickup the lot is not loaded: the sale is cancelled, the buyer is refunded
and the farmer is told to dry the crop and list again."""

WEIGH_TOLERANCE_PCT = 0.02
"""[ours] The buyer funds the declared quantity. If the weighed quantity at pickup is lower, the difference is
refunded to the buyer and the slip is recomputed. More than this far below the declared quantity and the agent
stops and asks the farmer first."""

HARVEST_ARRIVE_HOURS = 24
"""[ours] Weigh first: after the farmer's yes the buyer has this long to be at the field, himself or a man he sends,
for the harvest. The farmer does not cut until the buyer has tapped "here". Not there in time: his earnest deposit
goes to the farmer (deal lock) and the farmer hears the next offers. His crop is still standing, so nothing is lost.
Shorter than BID_VALID_HOURS (48) on purpose: when a buyer does not come, the next offer must still be standing."""

WEIGHT_MATCH_QTL = 0.01
"""[ours] Weigh first: the two net weights typed from the weighbridge slip must agree to the kilogram (0.01 quintal)
before the sale total is fixed. Anything else and both type it again; the paper slip settles it."""

OTP_TTL_MINUTES = 10
"""[ours] A one-time code sent to the farmer's number is valid for 10 minutes and 5 tries."""

OTP_MAX_TRIES = 5

BID_VALID_HOURS = 48
"""[ours] A sealed bid holds for 2 days after the round closes. After that the agent asks buyers again
instead of committing the farmer to a stale price."""

PICKUP_LEAD_HOURS = 6
"""[ours] The truck collects at the next loading slot, not the minute it is booked, so neighbours who
choose the same mandi before then share it and the cost is split again by weight."""

TRANSPORT_JOB_BLOCK_HOURS = 4
"""[assumed] A registered transporter's accepted job blocks his truck for a fixed 4 hours from its loading slot
(half-open: [pickup_at, pickup_at + 4 h)). It is one fixed block per job, not a travel-time estimate: no route, road
or distance goes into it. Accepting a job whose block overlaps one he already holds is refused. Overlap check only,
nothing is optimised."""

HARVEST_DAY_START_HOUR = 7
"""[assumed] A harvest machine booked for a day starts work at 07:00 on that day. Only the start of the machine's
fixed block (see HARVEST_JOB_BLOCK_HOURS); no field size, crop or travel goes into it."""

HARVEST_JOB_BLOCK_HOURS = 10
"""[assumed] An accepted harvest booking blocks the machine for a fixed 10 hours from HARVEST_DAY_START_HOUR
(half-open: [07:00, 17:00) on the booked day), one block per booking day. It is not a work-time estimate. The same
overlap check as the transporter's (domain/schedule.py): the owner cannot accept a booking that overlaps one he has
already accepted. Nothing is optimised."""

BID_PRICE_BAND = (0.6, 1.5)
"""[ours] A bid outside 0.6x to 1.5x the reference price for that crop and mandi is refused as a likely
typo or a griefing bid; the buyer is asked to call the Cafe."""

BUYER_KINDS = ("trader", "fpo", "processor", "bulk", "retailer")
"""[ours] Buyer types the Cafe can register. A buyer is onboarded once (licence checked offline) and then
bids with his own key; one live bid per buyer per lot. A retailer is a store that buys vegetables for its shelves."""

RETAILER_CROPS = ("tomato", "onion", "potato")
"""[ours] What a store buys. A retailer registered at the Cafe may name fewer of these, never a grain."""

DEMAND_WEEKS_AHEAD = 8
"""[ours] How far ahead a buyer may post what he needs: this week and the next eight. A need is a count the farmer
hears before he lists, never a price and never an order."""

MAX_DUES_RUPEES = 1_000_000
"""[ours] Dues above Rs 10 lakh are outside a smallholder's input credit; the Cafe handles them by hand."""

MAX_TRADER_RATE_PA = 0.60
"""[research] Informal rates reach 36% and occasionally 60% a year; anything higher is a mishearing."""

# ---------------------------------------------------------------- forecast

SPLIT_MIN_FRACTION = 0.25
"""[ours] A split recommendation never stores less than a quarter of the lot (smaller lots are not worth a warehouse trip)."""

MIN_STORE_GAIN_PER_QTL = 50.0
"""[ours] Storing must beat selling now by this much per quintal, even at the low end of the range and after the
same selling costs. Not tuned: in eval/replay_where_when.py every margin from 0 to 200 ties on the 2012-2014
calibration period (with like-for-like costs the rule never advises a wait there), so this is a product choice,
a cushion for the costs a farmer meets that the model does not see."""

ALLOW_SPLIT = False
"""[harness] Whether a "split" (store part, sell part) is offered when only the middle of the range beats
today. Off: on the 2012-2014 calibration period every split policy lost money against selling now."""


# ---- voice plausibility (asked back to the farmer, never auto-rejected)
# Lower bound: below ~2 qtl a farmer sells at the village shop, not through a mandi buyer; a 1 acre maize plot in
# Davangere yields ~10-12 qtl (UAS Dharwad package of practices, 25-30 qtl/ha). Upper bound: 500 qtl is ~7 full
# trucks, far beyond a smallholder (<2 ha, Agri Census 2015-16: 86% of holdings). Voice: outside the band is asked
# back, not blocked. The form asks back once too ("that is about N truck loads... is N quintal right?") and takes his
# yes: a farmers' company pools thousands of quintals into one lot, and refusing it looked like a broken form
# (found on the live site, 17 Dec 2026). The API refuses only what a slip of the finger produces (the HARD bounds).
LOT_QTL_MIN = 2.0
LOT_QTL_MAX = 500.0
LOT_QTL_HARD_MIN = 0.5
"""[ours] Half a quintal (one 50 kg bag): under it the number is a typing slip. Between this and LOT_QTL_MIN the form
asks back."""
LOT_QTL_HARD_MAX = 10_000.0
"""[ours] 10,000 quintal is about 143 truck loads of 70 quintal, a large pooled lot of a farmers' company. Above it
the number is a typing slip. Between LOT_QTL_MAX and this the form asks back once."""

# --- call channel (P1-B): a farmer with no smartphone calls Bele. The telephone line is simulated in this prototype.
# A call key (role "call") opens one call only, and only for this long; a server restart keeps the call (its state is
# in the database), a lapsed key needs a new call, which resumes the open lot at the question that is pending.
CALL_KEY_TTL_MINUTES = 15
# The call PIN he sets once with his person key (after the one-time code to his own number). Wrong PINs are counted
# per number across calls; this many locks it until he sets a new one with a fresh one-time code.
CALL_PIN_DIGITS = 4
CALL_PIN_MAX_TRIES = 3
# Unclear speech or a wrong key repeats the question; this many in a row on one question ends the call, nothing committed.
CALL_MAX_TRIES = 3
# Listing by voice: a lot with any field the grounding check could not confirm is not listed. He is asked to say it
# again this many times in all, then sent to the JanAI Cafe.
CALL_LISTING_TRIES = 2
# A phone call has no form to pick the yard and village from. The call lists at the farmer's last lot's place, or
# this default when he has none (a real deployment takes it from his registration at the Cafe).
CALL_DEFAULT_MANDI = "Davangere"
CALL_DEFAULT_CLUSTER = "Mayakonda"

# --- where he can sell (P2-A): a snapshot of real Agmarknet modal prices, never a live feed, never an invented price
LOT_ACRES_MAX = 500.0
"""[ours] Acres on a listing (typed, never heard from the voice note) must be above 0 and at most 500. A smallholder
farms under 5 acres (Agri Census 2015-16: 86% of holdings under 2 ha); 500 leaves room for an FPO's pooled lot."""

MARKET_WINDOW_DAYS = 28
"""[ours] A yard is in the where-to-sell snapshot only if it reported a maize price within the last four weeks of the
price data. An older price is not a price for this week."""

MARKET_BIG_YARDS_TOP = 5
"""[ours] Besides the cluster yards and the named district and city yards, the snapshot takes the five Karnataka maize
yards outside the cluster with the most arrivals in the last 52 weeks of the data (computed, not picked by hand)."""

MARKET_ARRIVALS_DAYS = 364
"""[ours] Arrivals are summed over the last 52 weeks of the data, for the big-yard rule and the top-five pick."""

MARKET_BIG_MIN_ARRIVALS_T = 20000.0
"""[ours] A yard is marked "big" when it received at least 20,000 tonnes of maize (about 2,860 loads of a 7 t truck)
in the last 52 weeks of the data. Read from Agmarknet arrivals, not from a yard's reputation."""
