"""Mandi locations and distances for the Davangere maize cluster used in the replays and the demo.

Coordinates are town centres (public gazetteer values, rounded to 3 decimals). Road distance is
approximated as great-circle distance x ROAD_FACTOR; 1.3 is the usual detour factor for Indian rural
roads [assumed, replace with routed distances when a routing API is wired]."""

from __future__ import annotations

import math

ROAD_FACTOR = 1.3
FARM_TO_LOCAL_MANDI_KM = 15.0
"""[assumed] A farmer typically lives within 10 to 20 km of the mandi he uses."""

MANDIS: dict[str, tuple[float, float]] = {
    "Davangere": (14.464, 75.922),
    "Harihara": (14.513, 75.807),
    "Honnali": (14.240, 75.646),
    "Shimoga": (13.930, 75.568),
    "Shikaripura": (14.267, 75.350),
    "H.B. Halli": (15.033, 76.200),
    "Harappana Halli": (14.788, 75.989),
}


def haversine_km(a: tuple[float, float], b: tuple[float, float]) -> float:
    lat1, lon1, lat2, lon2 = map(math.radians, (*a, *b))
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return 2 * 6371.0 * math.asin(math.sqrt(h))


def road_km(a: str, b: str) -> float:
    if a == b:
        return 0.0
    return haversine_km(MANDIS[a], MANDIS[b]) * ROAD_FACTOR


def farm_to_mandi_km(home_mandi: str, target: str) -> float:
    """A farmer near `home_mandi` hauling to `target`."""
    return FARM_TO_LOCAL_MANDI_KM + road_km(home_mandi, target)
