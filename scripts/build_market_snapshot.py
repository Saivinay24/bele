"""Rebuild data/market_snapshot_maize.json from the Agmarknet files already on disk (data/raw/maize). No network.

    PYTHONPATH=src python scripts/build_market_snapshot.py          # write it
    PYTHONPATH=src python scripts/build_market_snapshot.py --check  # exit 1 if the committed file differs
"""

from __future__ import annotations

import sys

from bele.forecast.data import load
from bele.market import ROOT, build_snapshot, dumps, snapshot_path


def main(argv: list[str]) -> int:
    folder = ROOT / "data" / "raw" / "maize"
    text = dumps(build_snapshot(load(folder, "maize"), "maize"))
    out = snapshot_path("maize")
    if "--check" in argv:
        same = out.is_file() and out.read_text() == text
        print("snapshot matches data/raw" if same else "snapshot differs from data/raw")
        return 0 if same else 1
    out.write_text(text)
    print(f"wrote {out.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
