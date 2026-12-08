"""One-command setup, any OS (Windows included): fetch the real Agmarknet maize history (public mirror,
hash-pinned so the numbers in evidence/ are reproducible), build the web app, check the tests.

    uv run python scripts/setup.py
    uv run --extra forecast uvicorn bele.api.app:create_app --factory --port 8000   # then open http://localhost:8000
"""
import hashlib
import shutil
import subprocess
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MIRROR = "https://raw.githubusercontent.com/iancovert/Agmarknet/master/Maize/{year}.csv"
SHA256 = {'2008': '53cd97bbcd9a732cb149f51b62daa3a985057fd4584d1a3c699cf405170b78e7', '2009': '22b447ef09775fa337f4fbcc39d3a63e011df3c870488d7fa663e9d8e18de07e', '2010': '7ff3cc7706927e146b06ebcf8ca00fe43d0e3704bdc25fc4fa54d3afe66d7f44', '2011': '5c4df8ce4bf59840f11bdd4088974b44d9d61a9eab2c6c133f450c005828f4a9', '2012': '19124b9f2644801b7c33dc6ade11b576bd2733c9f06e52d837003b83e9af4840', '2013': '25bfcba1f038f855d2b1c6d9aad5229eb0d105ff34c48671eb73c4507de425e3', '2014': 'c2794580ddab0462f4d4b73d3b8ba9c8e0f11105ca8d01a9fcada1418895183b', '2015': 'afd541fd179cee6c5bea49ab2c2d7c4962913b8aa003dc22486f0e7679eabcda', '2016': '806700dc779678e26508576eaf186643a5ec54a988e953066670afb2dd2f5f08', '2017': '47f2309287a8bdf913719a8f270afc12aaafad5e216264a840ebc0852d535970'}


def fetch() -> None:
    out = ROOT / "data" / "raw" / "maize"
    out.mkdir(parents=True, exist_ok=True)
    for year, want in SHA256.items():
        f = out / f"{year}.csv"
        if not f.exists():
            print("downloading", year)
            urllib.request.urlretrieve(MIRROR.format(year=year), f)
        got = hashlib.sha256(f.read_bytes()).hexdigest()
        if got != want:
            sys.exit(f"{f} does not match the pinned hash; the mirror changed, results would not be reproducible")
    print("price data ok:", len(SHA256), "years, hashes match")


def web() -> None:
    npm = shutil.which("npm")
    if not npm:
        print("npm not found: install Node 20+ to build the web app (the API still runs)")
        return
    subprocess.run([npm, "ci"], cwd=ROOT / "web", check=True)
    subprocess.run([npm, "run", "build"], cwd=ROOT / "web", check=True)


def tests() -> None:
    subprocess.run([sys.executable, "-m", "pytest", "-q"], cwd=ROOT, check=True)


if __name__ == "__main__":
    fetch()
    web()
    tests()
    print("\nready. run:  uv run --extra forecast uvicorn bele.api.app:create_app --factory --port 8000")
