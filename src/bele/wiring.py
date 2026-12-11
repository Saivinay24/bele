"""One place that wires the agent to its store, clock, simulated systems and range provider."""

from __future__ import annotations

from bele.adapters.simulated import BuyerNetwork, FailurePlan, Lender, PriceBook, TraderDesk, Transport, Warehouse
from bele.agent.orchestrator import Agent, Clock, Systems
from bele.forecast.service import RangeProvider
from bele.repos.store import CaseStore


def build_agent(db_url: str, seed: int, failures: FailurePlan, price_book: PriceBook, ranges: RangeProvider,
                clock: Clock | None = None, on_event=None, deterministic_ids: bool = False,
                id_seed: int | None = None) -> Agent:
    """`id_seed` makes lot ids repeatable without touching the simulation seed (the stage demo: BELE_DEMO_IDS)."""
    systems = Systems(
        network=BuyerNetwork(seed, failures, price_book),
        trader=TraderDesk(seed, failures),
        transport=Transport(seed, failures),
        warehouse=Warehouse(seed),
        lender=Lender(seed, failures),
        ranges=ranges,
    )
    return Agent(CaseStore(db_url), clock or Clock(), systems, on_event, id_seed=id_seed if id_seed is not None else (seed if deterministic_ids else None))


DEMO_PRICES = {
    # Agmarknet maize modal prices for the Davangere cluster are loaded from data when present; these are
    # used only when the data folder is missing (fresh clone without the download step), and are labelled.
    "maize": {"Davangere": 1590.0, "Harihara": 1570.0, "Honnali": 1545.0, "Shimoga": 1600.0, "Shikaripura": 1520.0,
              "H.B. Halli": 1610.0, "Harappana Halli": 1580.0},
}

# Only maize has downloaded market data. The other crops Bele lists get ILLUSTRATIVE reference prices so the
# simulated buyers can bid and the whole flow (onion, tomato sold fast, ...) runs; they are labelled as such on
# every screen that shows a source. Levels are set near 2017, the last year of the maize data: ragi and tur at
# the 2017-18 MSP (Rs 1,900 and Rs 5,450, CACP), onion, potato and tomato at typical Karnataka modal levels.
# Mandi spread copies the maize spread (each mandi's maize price relative to Davangere).
_ILLUSTRATIVE_BASE = {"onion": 1200.0, "potato": 1500.0, "ragi": 1900.0, "tur": 5450.0, "tomato": 800.0}
ILLUSTRATIVE_PRICES = {crop: {m: round(base * p / DEMO_PRICES["maize"]["Davangere"] / 5) * 5
                              for m, p in DEMO_PRICES["maize"].items()}
                       for crop, base in _ILLUSTRATIVE_BASE.items()}
ILLUSTRATIVE_SOURCE = "illustrative price, not market data (no data downloaded for this crop)"
DEMO_PRICES.update(ILLUSTRATIVE_PRICES)


def demo_price_book(maize_source: str) -> PriceBook:
    return PriceBook(DEMO_PRICES, {"maize": maize_source, **{c: ILLUSTRATIVE_SOURCE for c in ILLUSTRATIVE_PRICES}})


def illustrative_price_book() -> PriceBook:
    return PriceBook(ILLUSTRATIVE_PRICES, {c: ILLUSTRATIVE_SOURCE for c in ILLUSTRATIVE_PRICES})
