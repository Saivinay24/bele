"""The held-payments ledger (decision F5): double entry, in paise, beside the settlement slip, never changing it.

Every entry moves `amount` from one account to another, so every entry balances by construction and the sum of all
balances is always zero. What is checked (tests/test_escrow.py, including a property test) is the rest:

  * every amount is a positive whole number of paise;
  * a hold account (freight_hold:..., deposit_hold:...) never goes below zero;
  * every hold is released exactly once: all the entries that release it belong to one release and sum to what was
    held, and nothing is released that was not held;
  * the buyer's settlement account closes at zero on a paid lot (what came in = freight + the slip + any refund).

The entries are a pure function of the case files (events) and the level's own records (which jobs a registered
transporter with a listed vehicle accepted, his deposit, the drop proof). `store.sync` writes any entry not written
yet, keyed by a deterministic id, so posting twice is impossible and a restart recomputes the same ledger.

Accounts:
  buyer:<id>                     the buyer (outside; his pay-in comes from here, refunds and compensation go back)
  settlement:<case>              the buyer's pay-in held in settlement for one lot (simulated settlement)
  freight_hold:<booking>:<case>:<n>   the freight carved out of that pay-in at booking (n counts re-splits)
  slip:<case>                    what the slip pays out besides the truck (lender and farmer): one figure, never split
  standby                        the standby simulated transporter
  transporter:<id>               a registered transporter
  wallet:<id>                    his deposit wallet (SIMULATED: no money moves in this prototype)
  deposit_hold:<booking>         his commitment deposit on one job
  farmer:<case>                  compensation to the farmer of that lot (from a forfeited deposit)
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta

from bele.agent.case import CaseView
from bele.api.transport import BUYER_PICKUP, stints
from bele.levels.escrow import params as P

LEAVES = {"truck_released", "pickup_refused", "sale_cancelled", "back_to_farmer", "bids_invited"}


@dataclass(frozen=True)
class Entry:
    entry_id: str
    at: datetime
    src: str
    dst: str
    amount: int
    kind: str
    booking_id: str | None = None
    case_id: str | None = None
    release_of: str | None = None  # the hold account this entry releases (all entries of one release share `group`)
    group: str | None = None


@dataclass
class Job:
    """A job a registered transporter with a listed vehicle accepted: the deposit scheme applies to it."""
    booking_id: str
    transporter_id: str
    vehicle_id: str
    deposit_paise: int
    accepted_at: datetime
    pickup_at: datetime


@dataclass
class Drop:
    """Drop proof on one booking: the transporter's photo, and the buyer's confirm per lot."""
    photo_at: datetime | None = None
    confirmed: dict[str, datetime] = field(default_factory=dict)  # case id -> when its buyer confirmed

    def done(self, case_id: str) -> datetime | None:
        if self.photo_at is None or case_id not in self.confirmed:
            return None
        return max(self.photo_at, self.confirmed[case_id])


def deposit_for(hire_paise: int) -> int:
    return max(P.DEPOSIT_MIN_PAISE, int(round(hire_paise * P.DEPOSIT_PCT_OF_HIRE)))


def buyer_cancel_charge(hold_paise: int, registered: bool) -> int:
    """What the transporter keeps when the buyer cancels after paying in: a stated share of the freight hold, and
    only when a registered transporter had accepted the truck (F5)."""
    return int(round(hold_paise * P.BUYER_CANCEL_KEEP_PCT)) if registered else 0


def forfeit_split(deposit: int, legs: list[tuple[str, float, str | None]]) -> list[tuple[str, int, str | None, int]]:
    """A forfeited deposit to the affected parties: each lot's share by load weight (remainder to the first lot by
    case id), then FORFEIT_TO_FARMER_PCT of it to the farmer and the rest to that lot's buyer. With no buyer known
    the whole share goes to the farmer. Returns (case id, farmer paise, buyer id, buyer paise); sums to `deposit`."""
    legs = sorted(legs, key=lambda x: x[0])
    weights = [q for _c, q, _b in legs]
    if sum(weights) <= 0:
        weights = [1.0] * len(legs)
    shares = [int(deposit * w / sum(weights)) for w in weights]
    shares[0] += deposit - sum(shares)
    out = []
    for (cid, _q, buyer), s in zip(legs, shares):
        f = s if buyer is None else int(round(s * P.FORFEIT_TO_FARMER_PCT))
        out.append((cid, f, buyer, s - f))
    return out


def _move(out: list[Entry], eid: str, at: datetime, src: str, dst: str, amount: int, kind: str, **kw) -> None:
    if amount > 0:
        out.append(Entry(eid, at, src, dst, int(amount), kind, **kw))


def case_entries(v: CaseView, jobs: dict[str, Job], drops: dict[str, Drop]) -> list[Entry]:
    """The freight side of one lot: pay-in, the carve at booking, re-splits, releases, refunds and the slip."""
    cid, out = v.case_id, []
    sett = f"settlement:{cid}"
    buyer: str | None = None
    hold: dict | None = None  # {"acct", "amount", "booking", "tid", "picked"}
    n = 0
    drafted: dict = {}

    def release(eid: str, at: datetime, dests: list[tuple[str, int]], kind: str) -> None:
        nonlocal hold
        left = hold["amount"]
        for i, (dst, amt) in enumerate(dests):
            amt = min(amt, left) if i < len(dests) - 1 else left
            _move(out, f"{eid}:{i}", at, hold["acct"], dst, amt, kind, booking_id=hold["booking"], case_id=cid,
                  release_of=hold["acct"], group=eid)
            left -= amt
        hold = None

    def payee() -> str:
        return f"transporter:{hold['tid']}" if hold["tid"] else "standby"

    for e in v.events:
        t, d, at, key = e.type, e.data, e.at, f"{cid}:{e.seq}"
        if t == "funds_received":
            buyer = e.actor.split(":", 1)[1]
            _move(out, f"{key}:payin", at, f"buyer:{buyer}", sett, int(d["amount_paise"]), "payin", case_id=cid)
        elif t == "truck_booked":
            if hold is not None:
                release(f"{key}:rebooked", at, [(sett, hold["amount"])], "freight_back")
            amt = int(d.get("transport_paise") or 0)
            if d.get("booking_id") != BUYER_PICKUP and amt > 0:
                n += 1
                hold = {"acct": f"freight_hold:{d['booking_id']}:{cid}:{n}", "amount": amt, "booking": d["booking_id"],
                        "tid": d.get("transporter_id"), "picked": None}
                _move(out, f"{key}:carve", at, sett, hold["acct"], amt, "freight_hold", booking_id=hold["booking"],
                      case_id=cid)
        elif hold is None:
            if t == "funds_refunded":
                _move(out, f"{key}:refund", at, sett, f"buyer:{buyer}", int(d["amount_paise"]), "refund", case_id=cid)
            elif t == "settlement_drafted":
                drafted = d
            elif t == "paid_out":
                _paid(out, key, at, cid, sett, buyer, d, drafted)
            continue
        elif t == "truck_shared" and not hold["picked"] and int(d["transport_paise"]) != hold["amount"]:
            b, tid = hold["booking"], hold["tid"]
            release(f"{key}:resplit", at, [(sett, hold["amount"])], "freight_resplit")
            n += 1
            hold = {"acct": f"freight_hold:{b}:{cid}:{n}", "amount": int(d["transport_paise"]), "booking": b,
                    "tid": tid, "picked": None}
            _move(out, f"{key}:carve", at, sett, hold["acct"], hold["amount"], "freight_hold", booking_id=b, case_id=cid)
        elif t == "truck_accepted" and d.get("booking_id") == hold["booking"]:
            hold["tid"] = d["transporter_id"]
        elif t == "truck_cancelled":
            release(f"{key}:cancelled", at, [(sett, hold["amount"])], "freight_back")
        elif t == "buyer_cancelled":
            charge = int(d.get("charge_paise") or 0)
            release(f"{key}:buyer_cancel", at, [(payee(), charge), (sett, hold["amount"] - charge)], "cancel_charge")
        elif t in LEAVES and not hold["picked"]:
            release(f"{key}:left", at, [(sett, hold["amount"])], "freight_back")
        elif t == "stopped":
            if hold["picked"]:
                release(f"{key}:carried", at, [(payee(), hold["amount"])], "hire_released")
            else:
                release(f"{key}:left", at, [(sett, hold["amount"])], "freight_back")
        elif t == "picked_up":
            hold["picked"] = at
        elif t == "settlement_drafted":
            drafted = d
            if hold["picked"] and hold["booking"] not in jobs:
                # the standby simulated transporter, or a registered one with no listed vehicle (no deposit scheme):
                # delivery is simulated, the hire is released when the buyer's gate has the load (the slip is drawn)
                release(f"{key}:delivered", at, [(payee(), hold["amount"])], "hire_released")
        if t == "funds_refunded":
            _move(out, f"{key}:refund", at, sett, f"buyer:{buyer}", int(d["amount_paise"]), "refund", case_id=cid)
        elif t == "paid_out":
            _paid(out, key, at, cid, sett, buyer, d, drafted)
    if hold is not None and hold["picked"] and hold["booking"] in jobs:
        dr = drops.get(hold["booking"])
        when = dr.done(cid) if dr else None
        if when is not None:  # drop photo and the buyer's confirm are both in: the hire is his
            release(f"{cid}:drop:{hold['booking']}", when, [(payee(), hold["amount"])], "hire_released")
    return out


def _paid(out: list[Entry], key: str, at: datetime, cid: str, sett: str, buyer: str | None, d: dict,
          drafted: dict) -> None:
    """The slip is paid: what it pays besides the truck leaves settlement as one figure; the truck line was carved
    out at booking and is released by the freight hold, never twice."""
    slip = sum(int(p["paise"]) for p in d.get("payouts", []) if p["to"] != "transporter")
    _move(out, f"{key}:slip", at, sett, f"slip:{cid}", slip, "slip_paid", case_id=cid)
    _move(out, f"{key}:weigh_refund", at, sett, f"buyer:{buyer}", int(drafted.get("buyer_refund_paise") or 0),
          "refund", case_id=cid)


def booking_outcome(job: Job, legs: list[dict], drops: dict[str, Drop]) -> tuple[str, datetime | None, list[dict]]:
    """What happened to a deposit job: ("open" | "no_show" | "late_cancel" | "early_cancel" | "no_fault" |
    "left" | "delivered", when, the lots it concerns). `legs` are transport.stints of this booking, every lot."""
    mine = [s for s in legs if s["data"].get("pickup_at")]
    ended = [s for s in mine if s["end"] and s["end"]["kind"] == "cancelled"]
    if ended:
        x = ended[0]["end"]
        group = [s for s in ended if s["end"]["at"] == x["at"]]
        if x["actor"] == "system:escrow":
            return "no_show", x["at"], group
        if x["actor"] == f"transporter:{job.transporter_id}":
            late = x["at"] >= job.pickup_at - timedelta(hours=P.TRANSPORTER_LATE_CANCEL_HOURS)
            return ("late_cancel" if late else "early_cancel"), x["at"], group
        return "no_fault", x["at"], group  # the simulated failure plan cancelled the truck: not his doing
    picked = [s for s in mine if s["picked"]]
    if picked:
        dr = drops.get(job.booking_id)
        times = [dr.done(s["case"].case_id) for s in picked] if dr else [None]
        if all(t is not None for t in times):
            return "delivered", max(times), picked
        return "open", None, picked
    if mine and all(s["end"] for s in mine):
        return "left", max(s["end"]["at"] for s in mine), mine
    return "open", None, mine


def _buyer_at(v: CaseView, when: datetime) -> str | None:
    b = None
    for e in v.events:
        if e.at > when:
            break
        if e.type == "funds_received":
            b = e.actor.split(":", 1)[1]
    return b


def booking_entries(job: Job, legs: list[dict], drops: dict[str, Drop]) -> list[Entry]:
    """The deposit side of one job: taken at his accept, then returned or forfeited exactly once."""
    out: list[Entry] = []
    b, acct = job.booking_id, f"deposit_hold:{job.booking_id}"
    _move(out, f"{b}:deposit", job.accepted_at, f"wallet:{job.transporter_id}", acct, job.deposit_paise,
          "deposit_taken", booking_id=b)
    kind, when, group = booking_outcome(job, legs, drops)
    if kind == "open":
        return out
    rid = f"{b}:deposit:{kind}"
    if kind in ("no_show", "late_cancel"):
        parts = forfeit_split(job.deposit_paise, [(s["case"].case_id, float(s["data"].get("load_qtl") or 0),
                                                   _buyer_at(s["case"], when)) for s in group])
        i = 0
        for cid, f, buyer, bp in parts:
            _move(out, f"{rid}:{i}", when, acct, f"farmer:{cid}", f, "deposit_forfeit", booking_id=b, case_id=cid,
                  release_of=acct, group=rid)
            _move(out, f"{rid}:{i + 1}", when, acct, f"buyer:{buyer}", bp, "deposit_forfeit", booking_id=b, case_id=cid,
                  release_of=acct, group=rid)
            i += 2
    else:
        _move(out, f"{rid}:0", when, acct, f"wallet:{job.transporter_id}", job.deposit_paise, "deposit_returned",
              booking_id=b, release_of=acct, group=rid)
    return out


def compute(views: list[CaseView], jobs: dict[str, Job], drops: dict[str, Drop]) -> list[Entry]:
    """The whole ledger from the case files and the level's records."""
    out: list[Entry] = []
    by_booking: dict[str, list[dict]] = {}
    for v in views:
        out += case_entries(v, jobs, drops)
        for s in stints(v):
            by_booking.setdefault(s["booking_id"], []).append(s)
    for b, job in sorted(jobs.items()):
        legs = [s for s in by_booking.get(b, []) if s["transporter_id"] == job.transporter_id]
        out += booking_entries(job, legs, drops)
    return out


def balances(entries: list[Entry]) -> dict[str, int]:
    bal: dict[str, int] = {}
    for e in entries:
        bal[e.src] = bal.get(e.src, 0) - e.amount
        bal[e.dst] = bal.get(e.dst, 0) + e.amount
    return bal


def check(entries: list[Entry]) -> list[str]:
    """Every rule the ledger must keep, as a list of what is broken (empty when it holds)."""
    bad: list[str] = []
    ids = [e.entry_id for e in entries]
    if len(ids) != len(set(ids)):
        bad.append("an entry id is repeated")
    run: dict[str, int] = {}
    held: dict[str, int] = {}
    groups: dict[str, set[str]] = {}
    released: dict[str, int] = {}
    for e in entries:
        if not isinstance(e.amount, int) or e.amount <= 0:
            bad.append(f"{e.entry_id}: amount {e.amount!r} is not a positive whole number of paise")
        if e.src == e.dst:
            bad.append(f"{e.entry_id}: moves money to the same account")
        if _is_hold(e.dst):
            if e.dst in held:
                bad.append(f"{e.entry_id}: hold {e.dst} opened twice")
            held[e.dst] = held.get(e.dst, 0) + e.amount
        if _is_hold(e.src):
            if e.release_of != e.src:
                bad.append(f"{e.entry_id}: takes from hold {e.src} without saying it releases it")
            groups.setdefault(e.src, set()).add(e.group or "")
            released[e.src] = released.get(e.src, 0) + e.amount
        for a, delta in ((e.src, -e.amount), (e.dst, e.amount)):
            run[a] = run.get(a, 0) + delta
            if _is_hold(a) and run[a] < 0:
                bad.append(f"{e.entry_id}: hold {a} below zero")
    for h, gs in groups.items():
        if len(gs) != 1:
            bad.append(f"hold {h} released more than once ({len(gs)} releases)")
        if h not in held:
            bad.append(f"hold {h} released but never held")
        elif released[h] != held[h]:
            bad.append(f"hold {h}: released {released[h]} of {held[h]}")
    if sum(balances(entries).values()) != 0:
        bad.append("the balances do not sum to zero")
    return bad


def _is_hold(acct: str) -> bool:
    return acct.startswith(("freight_hold:", "deposit_hold:"))
