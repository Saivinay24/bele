"""Contract: every response from a simulated outside system says so, in success and in failure, so nothing
simulated can be passed off as real in the case log or the UI."""
import pytest

from bele.adapters.simulated import BuyerNetwork, FailurePlan, Lender, PriceBook, TraderDesk, Transport, Warehouse
from bele.wiring import DEMO_PRICES

PB = PriceBook(DEMO_PRICES, {"maize": "test"})


def calls(failures: FailurePlan):
    net = BuyerNetwork(7, failures, PB)
    inv = net.invite("L1", 1, "maize", 20, "Davangere", 60)
    yield "invite", inv
    bid = next(b for b in inv["bids"]) if inv.get("bids") else None
    if bid:
        yield "confirm", net.confirm("L1", bid["bid_id"], 0)
        yield "pay", net.pay("L1", bid["bid_id"], 100_00, 0)
    yield "last_look", TraderDesk(7).last_look("L1", "T01", 1600.0, 1550.0)
    t = Transport(7, failures)
    b = t.book("L1", "Davangere", 20, 0)
    yield "truck_book", b
    yield "truck_status", t.status("L1", b.get("booking_id", "x"))
    w = Warehouse(7).book("L1", "maize", 20, "Davangere")
    yield "warehouse", w
    yield "loan", Lender(7, failures).pledge_loan("L1", w["ewr_no"], 10_000_00)


@pytest.mark.parametrize("failures", [FailurePlan(), FailurePlan(forced={"buyer_backout", "truck_cancel", "loan_reject",
                                                                          "payment_late"})], ids=["ok", "all-fail"])
def test_every_simulated_response_is_labelled(failures):
    seen = list(calls(failures))
    assert {"invite", "confirm", "pay", "last_look", "truck_book", "warehouse", "loan"} <= {n for n, _ in seen}
    for name, resp in seen:
        assert resp.get("simulated") is True, f"{name} response not labelled simulated: {resp}"
