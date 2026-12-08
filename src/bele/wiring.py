"""One place that wires the agent to its store, clock, simulated systems and range provider."""

from __future__ import annotations

from bele.adapters.simulated import BuyerNetwork, FailurePlan, Lender, PriceBook, TraderDesk, Transport, Warehouse
from bele.agent.orchestrator import Agent, Clock, Systems
from bele.forecast.service import RangeProvider
from bele.repos.store import CaseStore


def build_agent(db_url: str, seed: int, failures: FailurePlan, price_book: PriceBook, ranges: RangeProvider,
                clock: Clock | None = None, on_event=None, deterministic_ids: bool = False) -> Agent:
    systems = Systems(
        network=BuyerNetwork(seed, failures, price_book),
        trader=TraderDesk(seed),
        transport=Transport(seed, failures),
        warehouse=Warehouse(seed),
        lender=Lender(seed, failures),
        ranges=ranges,
    )
    return Agent(CaseStore(db_url), clock or Clock(), systems, on_event, id_seed=seed if deterministic_ids else None)


DEMO_PRICES = {
    # Agmarknet maize modal prices for the Davangere cluster are loaded from data when present; these are
    # used only when the data folder is missing (fresh clone without the download step), and are labelled.
    "maize": {"Davangere": 1590.0, "Harihara": 1570.0, "Honnali": 1545.0, "Shimoga": 1600.0, "Shikaripura": 1520.0,
              "H.B. Halli": 1610.0, "Harappana Halli": 1580.0},
}
