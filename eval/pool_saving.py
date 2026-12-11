"""P-pool: what a village load saves on the truck, from the product's own cost model.

A lot that hires a truck alone pays the minimum fare. Lots of the same crop from one village cluster that go to the
same buyer ride together and split the trip by weight (`domain/pooling.py`, tested in `tests/test_agent.py`). This
script reports the saving per quintal for 20 quintal lots at the distances in the Davangere cluster. It is arithmetic
on our truck-cost constants (tagged [assumed] in `constants.py`), not a field measurement, and it makes no claim that
buyers bid more for a bigger load.
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

from bele import constants as C
from bele.domain.pooling import shared_truck_saving_per_qtl
from bele.domain.ranking import transport_per_qtl
from bele.geo import MANDIS, farm_to_mandi_km

LOT = 20.0


def main() -> None:
    rows = []
    for mandi in MANDIS:
        km = round(farm_to_mandi_km("Davangere", mandi), 1)
        solo = transport_per_qtl(km, LOT)
        row = {"buyer_at": mandi, "km": km, "solo_rs_per_qtl": round(solo, 1)}
        for lots in (2, 3):
            s = shared_truck_saving_per_qtl(km, LOT, LOT * lots)
            row[f"saving_{lots}_lots_rs_per_qtl"] = round(s, 1)
            row[f"saving_{lots}_lots_rs_per_lot"] = round(s * LOT)
        rows.append(row)
    res = {"what": __doc__.strip(), "lot_qtl": LOT, "truck_capacity_qtl": C.TRUCK_CAPACITY_QTL,
           "truck_min_fare": C.TRUCK_MIN_FARE, "truck_cost_per_km": C.TRUCK_COST_PER_KM,
           "home_village_near": "Davangere", "rows": rows,
           "headline": {"at_home_mandi_3_lots_rs_per_qtl": rows[0]["saving_3_lots_rs_per_qtl"],
                        "at_home_mandi_3_lots_rs_per_lot": rows[0]["saving_3_lots_rs_per_lot"]}}
    out = Path("evidence") / f"P-pool_{datetime.now().strftime('%Y%m%d-%H%M')}.json"
    out.write_text(json.dumps(res, indent=2))
    print(json.dumps(res["headline"]), [(r["buyer_at"], r["km"], r["solo_rs_per_qtl"], r["saving_3_lots_rs_per_qtl"]) for r in rows])
    print("saved", out)


if __name__ == "__main__":
    main()
