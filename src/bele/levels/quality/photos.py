"""Photos: decode, downscale, re-encode, hash, store. The stored file is a fresh JPEG (no EXIF, so no phone model or
embedded GPS beyond the location the app sent), at most STORE_LONG_SIDE_PX on the long side.

Where: BELE_QUALITY_DIR when set (tests and the attack script point it at a temporary folder), else data/quality/
under the project (ignored by git). The folder is created on the first photo, never at startup.
"""

from __future__ import annotations

import hashlib
import io
import os
from pathlib import Path

from PIL import Image, ImageOps, UnidentifiedImageError

from bele.levels.quality import params as P

MAX_PIXELS = 50_000_000  # a decompression bomb (a tiny file that decodes to a huge image) is refused before decoding


def folder(data_dir: Path) -> Path:
    env = os.environ.get("BELE_QUALITY_DIR")
    return Path(env) if env else Path(data_dir) / "quality"


def process(raw: bytes) -> tuple[bytes, int, int]:
    """(stored JPEG bytes, width, height). ValueError when it is not an image this server can read."""
    try:
        with Image.open(io.BytesIO(raw)) as im:
            if im.width * im.height > MAX_PIXELS:
                raise ValueError("image too large in pixels")
            im = ImageOps.exif_transpose(im)
            im = im.convert("RGB")
            im.thumbnail((P.STORE_LONG_SIDE_PX, P.STORE_LONG_SIDE_PX))
            out = io.BytesIO()
            im.save(out, "JPEG", quality=P.STORE_JPEG_QUALITY, optimize=True)
            return out.getvalue(), im.width, im.height
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as e:
        raise ValueError("not an image this server can read") from e


def save(data_dir: Path, lot_folder: str, jpeg: bytes) -> tuple[str, str]:
    """(sha256 of the stored bytes, path). Same bytes, same file: a resend never doubles the disk use."""
    sha = hashlib.sha256(jpeg).hexdigest()
    d = folder(data_dir) / lot_folder
    d.mkdir(parents=True, exist_ok=True)
    p = d / f"{sha}.jpg"
    if not p.exists():
        p.write_bytes(jpeg)
    return sha, str(p)
