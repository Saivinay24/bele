"""The deal ledger: double entry, in paise, one sale at a time, read by both sides.

Like the held-payments ledger (levels/escrow/ledger.py, read before writing this), every line moves `amount` from one
account to another, so every line balances by construction and all balances sum to zero. It is a pure function of the
case file and the simulated bank's records (deposit references and load payments), so a restart recomputes the same
lines. It never changes a slip figure: `settle()` is untouched; the slip's payouts only leave the sale account here.

Accounts:
  buyer:<id>            a buyer (outside)
  earnest:<case>:<id>   his earnest deposit, held in the sale's virtual account
  va:<case>             the buyer's pay-in for the loads, held in the sale's virtual account
  farmer:<case>         what the farmer received from a forfeited deposit
  payout:<to>           where the slip's payouts go (farmer, lender, transporter), as the slip says

Release rules (final spec section 19 and the deal contract):
  * a deposit enters when the bid enters the round (a registered buyer's after he paid it; a simulated buyer's at once,
    labelled simulated); a replaced bid tops up or part-releases;
  * the farmer's yes: the chosen buyer's and the standby's (best other offer) stay held, every other is released;
  * the standby's is released when the chosen buyer pays load 1;
  * the chosen buyer's is released when the last load reaches him (the slip is drawn on the weighed total);
  * a chosen buyer who walks away or does not pay (or cancels after paying): his deposit goes to the farmer;
  * the farmer cancels, the offers are asked again, or the case stops: every deposit still held goes back.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Callable

from bele.agent.case import CaseView

FARMER = "farmer"


@dataclass(frozen=True)
class Line:
    entry_id: str
    at: datetime
    src: str
    dst: str
    amount: int
    kind: str  # deposit_in | deposit_back | deposit_forfeit | paid_in | refund | payout
    case_id: str
    buyer_id: str | None
    simulated: bool
    why: str = ""  # for deposit_back: replaced | not_chosen | standby_done | delivered | farmer_cancelled | asked_again | stopped
    ref: str | None = None  # the bank reference (deposit or load) when there is one
    n: int | None = None  # load number for a load payment


@dataclass
class Replay:
    lines: list[Line] = field(default_factory=list)
    hold: dict[str, int] = field(default_factory=dict)  # buyer -> paise held now
    sim: dict[str, bool] = field(default_factory=dict)  # buyer -> his deposit is simulated
    forfeited: dict[str, int] = field(default_factory=dict)
    released: dict[str, str] = field(default_factory=dict)  # buyer -> why his deposit last went back
    winner: str | None = None
    standby: str | None = None
    va: int = 0

    def balances(self) -> dict[str, int]:
        return balances(self.lines)


def earnest_for(price_per_qtl: float, quantity_qtl: float, pct: float, floor: int) -> int:
    return max(int(floor), int(round(price_per_qtl * quantity_qtl * 100 * pct)))


def replay(v: CaseView, deposit_rows: dict[str, dict], payments: list[dict],
           earnest: Callable[[float, float], int]) -> Replay:
    """`deposit_rows`: bid id -> the deposit row of a registered buyer's binding bid. `payments`: load payments.
    `earnest(price, qty)`: the simulated buyers' deposit rule."""
    r = Replay()
    cid = v.case_id
    n_line = [0]

    def move(at: datetime, src: str, dst: str, amount: int, kind: str, buyer: str | None, sim: bool, **kw: Any):
        if amount > 0:
            n_line[0] += 1
            r.lines.append(Line(f"{cid}:{n_line[0]}", at, src, dst, int(amount), kind, cid, buyer, sim, **kw))

    def back(at: datetime, b: str, why: str, amount: int | None = None) -> None:
        amt = r.hold.get(b, 0) if amount is None else amount
        if amt > 0:
            move(at, f"earnest:{cid}:{b}", f"buyer:{b}", amt, "deposit_back", b, r.sim.get(b, False), why=why)
            r.hold[b] -= amt
            r.released[b] = why

    def back_all(at: datetime, why: str, keep: set[str] = frozenset()) -> None:
        for b in sorted(r.hold):
            if b not in keep:
                back(at, b, why)

    by_after: dict[int, list[dict]] = {}
    for p in payments:
        by_after.setdefault(int(p["after_seq"]), []).append(p)
    ranking: list[dict] = []
    chosen: dict | None = None
    fr_seq: int | None = None
    paid_for: set[int] = set()  # funds_requested seqs whose pay-in came through the bank records
    drafted: dict = {}
    for e in v.events:
        t, d, at = e.type, e.data, e.at
        if t == "bid_received":
            b = e.actor.split(":", 1)[1]
            if e.simulated:
                target = earnest(float(d["price_per_qtl"]), float(d["quantity_qtl"]))
                ref = None
            else:
                row = deposit_rows.get(d["bid_id"])
                if row is None:
                    continue  # a bid without a deposit row: not a deal bid
                target, ref = int(row["deposit_paise"]), row["ref"]
            r.sim[b] = bool(e.simulated)
            cur = r.hold.get(b, 0)
            if target > cur:
                move(at, f"buyer:{b}", f"earnest:{cid}:{b}", target - cur, "deposit_in", b, bool(e.simulated), ref=ref)
                r.hold[b] = target
            elif target < cur:
                back(at, b, "replaced", cur - target)
        elif t == "ranked":
            ranking = d["ranking"]
        elif t == "bids_invited" and (d.get("reauction") or d.get("from_storage")):
            back_all(at, "asked_again")
            r.winner = r.standby = None
        elif t == "farmer_chose" and d.get("action") == "sell":
            chosen = next((x for x in ranking if x["bid_id"] == d["bid_id"]), None)
            r.winner = chosen["buyer_id"] if chosen else None
            r.standby = next((x["buyer_id"] for x in ranking if x["bid_id"] != d["bid_id"]
                              and x["buyer_id"] != r.winner and not x.get("is_match")), None)
            back_all(at, "not_chosen", keep={r.winner, r.standby})
        elif t == "funds_requested":
            fr_seq = e.seq
        elif t == "funds_received":
            if chosen is not None and not chosen.get("is_match") and fr_seq not in paid_for:
                b = e.actor.split(":", 1)[1]
                move(at, f"buyer:{b}", f"va:{cid}", int(d["amount_paise"]), "paid_in", b, True)
                r.va += int(d["amount_paise"])
            if r.standby:
                back(at, r.standby, "standby_done")
        elif t == "funds_refunded":
            b = str(d.get("to", "")).split(":", 1)[-1] or (r.winner or "")
            amt = min(r.va, int(d.get("amount_paise") or 0))
            move(at, f"va:{cid}", f"buyer:{b}", amt, "refund", b, True)
            r.va -= amt
        elif t == "deal_forfeited":
            b = d["buyer_id"]
            amt = r.hold.get(b, 0)
            move(at, f"earnest:{cid}:{b}", f"farmer:{cid}", amt, "deposit_forfeit", b, r.sim.get(b, False))
            r.hold[b] = r.hold.get(b, 0) - amt
            r.forfeited[b] = r.forfeited.get(b, 0) + amt
            amt = min(r.va, int(d.get("loads_refunded_paise") or 0))
            move(at, f"va:{cid}", f"buyer:{b}", amt, "refund", b, False)
            r.va -= amt
        elif t == "sale_cancelled":
            if r.winner:
                back(at, r.winner, "farmer_cancelled")
            r.winner = None
        elif t == "back_to_farmer":
            r.winner, chosen = None, None
        elif t == "settlement_drafted":
            drafted = d
            if r.winner:
                back(at, r.winner, "delivered")
        elif t == "paid_out" and r.va > 0:
            for p in d.get("payouts", []):
                to = "farmer" if p["to"] == "farmer" else str(p["to"]).split(":", 1)[0]
                amt = min(r.va, int(p["paise"]))
                move(at, f"va:{cid}", f"payout:{to}", amt, "payout", None, True)
                r.va -= amt
            amt = min(r.va, int(drafted.get("buyer_refund_paise") or 0))
            move(at, f"va:{cid}", f"buyer:{r.winner}", amt, "refund", r.winner, True)
            r.va -= amt
        elif t == "deal_part_paid_out":
            # truck by truck: the loads a buyer took before stopping, paid out on the farmer's yes as their slip says,
            # and the rest of what he paid in for them (a short weight or a moisture cut) back to him
            for p in d.get("payouts", []):
                to = "farmer" if p["to"] == "farmer" else str(p["to"]).split(":", 1)[0]
                amt = min(r.va, int(p["paise"]))
                move(at, f"va:{cid}", f"payout:{to}", amt, "payout", None, True)
                r.va -= amt
            amt = min(r.va, int(d.get("buyer_refund_paise") or 0))
            move(at, f"va:{cid}", f"buyer:{d['buyer_id']}", amt, "refund", d["buyer_id"], True)
            r.va -= amt
        elif t == "stopped":
            back_all(at, "stopped")
        for p in by_after.get(e.seq, []):  # load payments that landed right after this event
            move(datetime.fromisoformat(p["at"]), f"buyer:{p['buyer_id']}", f"va:{cid}", int(p["amount_paise"]),
                 "paid_in", p["buyer_id"], False, ref=p["ref"], n=int(p["n"]))
            r.va += int(p["amount_paise"])
            paid_for.add(int(p["fr_seq"]))
            if r.standby and r.standby != p["buyer_id"]:
                back(datetime.fromisoformat(p["at"]), r.standby, "standby_done")
    return r


def balances(lines: list[Line]) -> dict[str, int]:
    bal: dict[str, int] = {}
    for x in lines:
        bal[x.src] = bal.get(x.src, 0) - x.amount
        bal[x.dst] = bal.get(x.dst, 0) + x.amount
    return bal


def check(lines: list[Line], finished: bool = False) -> list[str]:
    """What is broken (empty when it holds): positive whole paise, unique ids, no account moving to itself, no held
    account (earnest:, va:) below zero at any point, balances summing to zero, and, on a finished sale, every held
    account back at zero."""
    bad: list[str] = []
    if len({x.entry_id for x in lines}) != len(lines):
        bad.append("an entry id is repeated")
    run: dict[str, int] = {}
    for x in lines:
        if not isinstance(x.amount, int) or x.amount <= 0:
            bad.append(f"{x.entry_id}: amount {x.amount!r} is not a positive whole number of paise")
        if x.src == x.dst:
            bad.append(f"{x.entry_id}: moves money to the same account")
        for a, delta in ((x.src, -x.amount), (x.dst, x.amount)):
            run[a] = run.get(a, 0) + delta
            if a.startswith(("earnest:", "va:")) and run[a] < 0:
                bad.append(f"{x.entry_id}: {a} below zero")
    if sum(run.values()) != 0:
        bad.append("the balances do not sum to zero")
    if finished:
        for a, b in run.items():
            if a.startswith(("earnest:", "va:")) and b != 0:
                bad.append(f"{a} ends at {b}, not zero")
    return bad
