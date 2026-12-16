"""Numbers and sources of the research level (L1). Every figure has its source and date; "assumed" when it is assumed.

Checked on 16 Dec 2026 from this machine, with no personal or project detail in any request.
"""

from __future__ import annotations

CHECKED_ON = "2026-12-16"

# ---------------------------------------------------------------- gap filling (estimates)

OWN_LAST_DAYS = 7
"""[spec L1] A mandi with no report on a day gets its own last real price if that price is at most 7 days old."""

NEIGHBOUR_RADIUS_KM = 150.0
"""[assumed] Same-day neighbours count only within 150 km of estimated road distance (great circle x geo.ROAD_FACTOR).
Roughly a day's truck haul; not measured."""

NEIGHBOUR_MIN = 2
"""[assumed] A neighbour estimate needs at least two reporting neighbours that day, so one yard's odd day is not copied
across as another yard's price."""

NEIGHBOUR_POWER = 1.0
"""[assumed] Inverse-distance weight 1/km^1. Plain and stated; not fitted."""

SEED_EXTRA_DAYS = 6
"""[ours] The first fill covers MARKET_WINDOW_DAYS + 6 days ending on the snapshot date, so the whole Monday to Sunday
week of every yard's last report in the where-to-sell snapshot is inside the store."""

# ---------------------------------------------------------------- the server cost of one daily run

SERVER_PRICE_INR_PER_HOUR = 4.1623
SERVER_PRICE_SOURCE = {
    "what": "Azure Linux VM Standard_B2s, Central India, pay as you go, INR per hour",
    "url": ("https://prices.azure.com/api/retail/prices?currencyCode=INR&$filter=armRegionName eq 'centralindia' and "
            "armSkuName eq 'Standard_B2s' and priceType eq 'Consumption' and serviceName eq 'Virtual Machines'"),
    "effective_from": "2025-10-01", "checked": CHECKED_ON,
    "note": ("assumed reference size: the size of the VM Bele would run on was not checked; the run's share is its "
             "seconds of that machine's hour"),
}

# ---------------------------------------------------------------- sources

MIRROR_URL = "https://github.com/iancovert/Agmarknet"
"""The public mirror of Agmarknet whose yearly CSVs are on disk under data/raw/<crop> (forecast/data.py)."""

DATA_GOV_IN_RESOURCE = "9ef84268-d588-465a-a308-a864a43d0070"
DATA_GOV_IN_API = f"https://api.data.gov.in/resource/{DATA_GOV_IN_RESOURCE}"
DATA_GOV_IN_PAGE = "https://www.data.gov.in/resource/current-daily-price-various-commodities-various-markets-mandi"
DATA_GOV_IN_FIELDS = ("State", "District", "Market", "Commodity", "Variety", "Grade", "Arrival_Date",
                      "Min_x0020_Price", "Max_x0020_Price", "Modal_x0020_Price")
"""The resource page's documented field list (its field_meta_field), read 16 Dec 2026. The API's JSON records are
commonly lower case (state, market, arrival_date, modal_price ...): that spelling is accepted too but was NOT verified
against a live response (no key on this machine)."""

COMMODITY_NAME = {"maize": "Maize"}
"""Agmarknet commodity names. Only maize is filled in: "Maize" is the name in the Agmarknet mirror's files and in the
Karnataka marketing dashboard's answer (both read 16 Dec 2026). The other crops' names were not verified, so the live
adapter does not ask for them."""

SOURCES_CHECKED = [
    {"source": "data.gov.in daily Agmarknet resource", "url": DATA_GOV_IN_PAGE, "checked": CHECKED_ON,
     "result": ("page answers 200; title 'Current Daily Price of Various Commodities from Various Markets (Mandi)'; "
                "documented fields State, District, Market, Commodity, Variety, Grade, Arrival_Date, Min_x0020_Price, "
                "Max_x0020_Price, Modal_x0020_Price; publisher Directorate of Marketing and Inspection; licence "
                "Government Open Data License India. The API without a key answers 400 'Authorization field "
                "missing'."),
     "adapter": "data_gov_in, runs only with DATA_GOV_IN_KEY in the environment"},
    {"source": "e-NAM trade data", "url": "https://enam.gov.in/web/dashboard/trade-data", "checked": CHECKED_ON,
     "result": ("the page and a POST to https://enam.gov.in/web/Ajax_ctrl/trade_data_list both return the same "
                "31,378 byte HTML site shell, no price data. No public price endpoint found."),
     "adapter": "none (not verified)"},
    {"source": "Karnataka Department of Agricultural Marketing (KRAMA)", "url": "https://krama.karnataka.gov.in/",
     "checked": CHECKED_ON,
     "result": ("price reports are ASP.NET pages driven by form postbacks (Kannada/MarketSel, Kannada/Main_rep), no "
                "documented API. The dashboard's web service "
                "https://krama.karnataka.gov.in/WebService/srvGraph.asmx/GetData answers a POST {name:'Cereals'} with "
                "state-wide min and max per commodity, but no market, no date and no modal price, so it cannot fill a "
                "per-mandi daily observation."),
     "adapter": "none (answers, but not per mandi or per day)"},
]

BOLBHAV = {
    "repo": "https://github.com/Gramhal-Foundation/bolbhav-data",
    "licence": "CC0-1.0 (Creative Commons Zero v1.0 Universal), from the GitHub licence API, read 16 Dec 2026",
    "last_push": "2023-03-24", "data_said_updated": "Jan 2023 (its README)",
    "files_read": ["Agmark Mandis and locations.csv", "District Neighbour Map India.csv"],
    "fit": ("all 7 cluster mandis and all 11 other snapshot yards are in its Agmark mandi list under the exact "
            "Agmarknet names, each with the same district as the price data. Used: mandi to district (extract in "
            "data/research/bolbhav_karnataka.json). Not used for distance: it has no coordinates (district level only) "
            "and its neighbour map spells districts the new way (Davanagere, Shivamogga, Ballari, and Vijayanagara "
            "split from Ballari in 2021), so geo.py town centres stay the distance basis for neighbour estimates."),
}
