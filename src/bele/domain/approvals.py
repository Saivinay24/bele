"""Approval policy: nothing involving money, a legal commitment or personal data happens without a yes
that is bound to this case, this exact action and amount, and is still fresh.

Pure: callers pass `now`. The orchestrator asks `check()` before every gated action.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum

from bele import constants as C


class Gate(StrEnum):
    RECORD_DUES = "record_dues"  # personal data: what the farmer owes and to whom
    SHARE_LOT = "share_lot"  # personal data leaves to buyers (crop, qty, area only)
    TELL_TRADER = "tell_trader"  # personal data: the lender learns the farmer is taking bids, and the best price
    ACCEPT_SALE = "accept_sale"  # legal commitment + money
    STORE_AND_PLEDGE = "store_and_pledge"  # warehouse + loan (money, legal)
    RELEASE_PAYOUT = "release_payout"  # money moves to trader / farmer


NEEDS_OPERATOR_COSIGN = {Gate.STORE_AND_PLEDGE}
"""[ours] A loan is a legal commitment the farmer may not fully read. The JanAI Cafe operator signs as a WITNESS
that the terms were read to the farmer in Kannada and that he agreed. It is not a guarantee: the operator
carries no liability for repayment, and he can only sign after the farmer's own yes."""


@dataclass(frozen=True)
class Approval:
    approval_id: str
    case_id: str
    gate: Gate
    amount_paise: int | None  # the exact amount said yes to, if the gate moves money
    by: str  # "farmer" | "operator"
    channel: str  # "voice" | "tap" | "cafe"
    at: datetime
    utterance: str = ""  # what the farmer said, kept for the audit trail


@dataclass(frozen=True)
class Decision:
    ok: bool
    reason: str


def check(
    approvals: list[Approval],
    *,
    case_id: str,
    gate: Gate,
    amount_paise: int | None,
    now: datetime,
    used_ids: set[str],
) -> Decision:
    """Allow the action only with a matching, fresh, unused farmer approval (plus operator co-sign
    where required). `used_ids` makes each approval single-use, so a replay cannot move money twice."""
    ttl = timedelta(minutes=C.APPROVAL_TTL_MINUTES)

    def matches(a: Approval, by: str) -> bool:
        return (
            a.case_id == case_id
            and a.gate == gate
            and a.by == by
            and a.approval_id not in used_ids
            and timedelta(0) <= now - a.at <= ttl
            and (amount_paise is None or a.amount_paise == amount_paise)
        )

    farmer = [a for a in approvals if matches(a, "farmer")]
    if not farmer:
        stale = [a for a in approvals if a.case_id == case_id and a.gate == gate and a.by == "farmer"]
        if any(a.approval_id in used_ids for a in stale):
            return Decision(False, "approval already used")
        if any(now - a.at > ttl for a in stale):
            return Decision(False, "approval expired, ask again")
        if stale:
            return Decision(False, "approval was for a different amount")
        return Decision(False, "no farmer approval for this action")
    if gate in NEEDS_OPERATOR_COSIGN:
        first_yes = min(a.at for a in farmer)
        if not any(matches(a, "operator") and a.at >= first_yes for a in approvals):
            return Decision(False, "loan needs the JanAI Cafe operator to witness it, after the farmer's yes")
    return Decision(True, "approved")
