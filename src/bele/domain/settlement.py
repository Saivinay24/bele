"""Match or release: the trader who advanced inputs is paid first, but he no longer sets the price.

All money is integer paise so the books balance exactly. The function either returns a settlement
where every paisa of the gross is accounted for, or refuses (the agent then stops and asks the farmer).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum


class Path(StrEnum):
    MATCH = "match"  # the trader matched the best bid and buys the lot himself
    RELEASE = "release"  # another buyer wins; the trader is repaid from the sale


@dataclass(frozen=True)
class Dues:
    """What the farmer owes the trader who advanced inputs, as the farmer confirmed it."""

    trader_id: str
    principal_paise: int
    rate_pa: float  # agreed annual rate, as stated by the farmer
    days_outstanding: int

    @property
    def interest_paise(self) -> int:
        # simple interest, rounded down to a whole rupee in the farmer's favour, so every amount on the
        # slip is in whole rupees and the lines the farmer hears add up exactly
        exact = int(self.principal_paise * self.rate_pa * self.days_outstanding // 365)
        return exact // 100 * 100

    @property
    def total_paise(self) -> int:
        return self.principal_paise + self.interest_paise


@dataclass(frozen=True)
class Payout:
    to: str  # "trader:<id>" | "transporter" | "farmer"
    paise: int
    reason: str


@dataclass(frozen=True)
class Settlement:
    path: Path
    buyer_id: str
    gross_paise: int
    payouts: tuple[Payout, ...] = field(default_factory=tuple)
    dues_carried_forward_paise: int = 0  # dues the sale could not cover; still owed, shown on the slip

    @property
    def farmer_paise(self) -> int:
        return sum(p.paise for p in self.payouts if p.to == "farmer")

    def balanced(self) -> bool:
        return sum(p.paise for p in self.payouts) == self.gross_paise and all(p.paise >= 0 for p in self.payouts)


class SettlementRefused(Exception):
    """The sale cannot clear the dues and the transport. The agent must stop and ask the farmer."""


def settle(
    *,
    path: Path,
    buyer_id: str,
    price_per_qtl_paise: int,
    quantity_qtl: float,
    transport_paise: int,
    dues: Dues | None,
    allow_partial_dues: bool = False,
) -> Settlement:
    """Split the gross sale value between trader dues, transport and the farmer, in that order.

    MATCH: the trader is the buyer. He pays the market price and nets his dues off transparently,
    so the farmer's slip shows both numbers. RELEASE: the winning buyer pays into settlement and
    the trader's dues come off the top, the same day.

    If the sale cannot cover all the dues, the default is to refuse. With `allow_partial_dues` (the farmer
    was told up front and said yes), the trader gets everything after transport and the rest is carried
    forward as still owed. Transport is never left unpaid.
    """
    if quantity_qtl <= 0 or price_per_qtl_paise <= 0:
        raise ValueError("price and quantity must be positive")
    if transport_paise < 0:
        raise ValueError("transport cannot be negative")
    gross = int(round(price_per_qtl_paise * quantity_qtl))
    payouts: list[Payout] = []
    remaining = gross
    carried = 0
    if transport_paise > gross:
        raise SettlementRefused("sale value does not cover transport")
    if dues is not None and dues.total_paise > 0:
        if path is Path.MATCH and buyer_id != dues.trader_id:
            raise ValueError("a match must be made by the trader who holds the dues")
        owed = dues.total_paise
        if owed + transport_paise > gross:
            if not allow_partial_dues:
                raise SettlementRefused(
                    f"sale value {gross} paise does not cover dues {owed} plus transport {transport_paise}"
                )
            carried = owed - (gross - transport_paise)
            owed = gross - transport_paise
        reason = "dues netted off by the matching trader" if path is Path.MATCH else "dues repaid first from the sale"
        if carried:
            reason += f"; {carried} paise still owed"
        payouts.append(Payout(f"trader:{dues.trader_id}", owed, reason))
        remaining -= owed
    if transport_paise:
        if transport_paise > remaining:
            raise SettlementRefused("sale value does not cover transport")
        payouts.append(Payout("transporter", transport_paise, "shared truck"))
        remaining -= transport_paise
    payouts.append(Payout("farmer", remaining, "balance to the farmer"))
    s = Settlement(path, buyer_id, gross, tuple(payouts), carried)
    assert s.balanced()
    return s


def hidden_discount_per_qtl(trader_opening_quote: float, best_competing_take_home: float) -> float:
    """Per-lot measure of what the credit tie was costing: best open-market take-home minus the
    trader's opening quote. Positive means the farmer would have lost this much per quintal."""
    return best_competing_take_home - trader_opening_quote
