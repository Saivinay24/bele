"""Start and stop a real Bele server process for the measured-quality scripts (load, restart, observability).

The server is the product as it is run (`uvicorn bele.api.app:create_app --factory`, one process, one worker), on a
SQLite file of its own, with BELE_DEMO=1 so the stage keys and the demo clock exist. Its log goes to a file next to
the database. A process is stopped by its own PID: terminate (or SIGKILL for a crash), never by name.
"""
from __future__ import annotations

import os
import signal
import subprocess
import sys
import time
from pathlib import Path

import httpx

SRC = Path(__file__).resolve().parents[1] / "src"


def start(db: Path, port: int, *, log: Path | None = None, extra_env: dict | None = None,
          timeout: float = 180.0) -> subprocess.Popen:
    env = {**os.environ, "PYTHONPATH": str(SRC), "BELE_DB": f"sqlite:///{db}", "BELE_DEMO": "1",
           # the harvest machine role is off by default; the restart and load runs book one, so they switch it on
           "BELE_HARVEST_MACHINES": os.environ.get("BELE_HARVEST_MACHINES", "1"),
           **(extra_env or {})}
    log = log or db.with_suffix(".log")
    with open(log, "ab") as out:  # the child keeps its own copy of the file handle
        p = subprocess.Popen([sys.executable, "-m", "uvicorn", "bele.api.app:create_app", "--factory", "--host",
                              "127.0.0.1", "--port", str(port), "--log-level", "info"], env=env, stdout=out,
                             stderr=subprocess.STDOUT)
    t0 = time.time()
    while time.time() - t0 < timeout:
        if p.poll() is not None:
            raise RuntimeError(f"server exited with {p.returncode}; see {log}")
        try:
            if httpx.get(f"http://127.0.0.1:{port}/api/health", timeout=2).status_code == 200:
                return p
        except httpx.HTTPError:
            pass
        time.sleep(0.3)
    p.kill()
    raise RuntimeError(f"server did not answer /api/health within {timeout} s")


def stop(p: subprocess.Popen) -> None:
    """A clean stop of a server this script started."""
    if p.poll() is None:
        p.terminate()
        try:
            p.wait(20)
        except subprocess.TimeoutExpired:
            p.kill()
            p.wait(10)


def crash(p: subprocess.Popen) -> int:
    """SIGKILL by PID: no shutdown handler runs, as in a power cut or an out-of-memory kill."""
    os.kill(p.pid, signal.SIGKILL)
    return p.wait(10)

