"""Proof photos at pickup and at drop: a location and the server's time stamp on each, a size cap, a count cap, and a
SHA-256 of the bytes. Files go under data/proof/ (git-ignored). The photo itself is never shown to a buyer, the Cafe
or anyone else through the API; only whether proof is in, when, and its hash."""

from __future__ import annotations

import hashlib
import importlib
from pathlib import Path

from bele.geo import MANDIS, haversine_km
from bele.levels.escrow import params as P

JPEG, PNG = b"\xff\xd8\xff", b"\x89PNG\r\n\x1a\n"


def image_ext(data: bytes) -> str | None:
    return "jpg" if data.startswith(JPEG) else "png" if data.startswith(PNG) else None


def check_photo(data: bytes) -> str:
    if not data:
        raise ValueError("the photo is empty")
    if len(data) > P.PROOF_MAX_BYTES:
        raise ValueError(f"the photo is larger than {P.PROOF_MAX_BYTES // 1000} kB; send a smaller one")
    ext = image_ext(data)
    if ext is None:
        raise ValueError("a proof photo must be a JPEG or PNG image")
    return ext


def check_place(lat: float, lon: float, mandi: str) -> float:
    """Distance in km from the reference mandi; refused beyond PROOF_RADIUS_KM."""
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        raise ValueError("the location is not a valid latitude and longitude")
    km = haversine_km((lat, lon), MANDIS[mandi])
    if km > P.PROOF_RADIUS_KM:
        raise ValueError(f"the photo's location is {km:.0f} km from {mandi}; it must be within {P.PROOF_RADIUS_KM:g} km")
    return round(km, 1)


def save(root: Path, job_id: str, kind: str, n: int, data: bytes, ext: str) -> tuple[str, str]:
    folder = root / job_id
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{kind}_{n}.{ext}"
    path.write_bytes(data)
    return str(path), hashlib.sha256(data).hexdigest()


def verify_seal(seal: str) -> str:
    """The sample seal from the quality level, if that level is installed and exposes `verify_seal(payload)`.
    Otherwise the seal string is recorded as given and marked "not verified"."""
    try:
        q = importlib.import_module("bele.levels.quality")
    except ImportError:
        return "not verified: the quality level is not installed on this server"
    fn = getattr(q, "verify_seal", None)
    if fn is None:
        return "not verified: the quality level has no seal check this level can call"
    try:
        res = fn(seal)
    except Exception as e:  # noqa: BLE001  a bad seal is recorded as such, it never blocks the pickup proof
        return f"not verified: {str(e)[:80]}"
    ok = res.get("ok") if isinstance(res, dict) else bool(res)
    return "verified" if ok else "seal check failed"
