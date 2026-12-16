"""One identity per buyer: phone, bank account and licence number, checked for FORMAT only (no KYC provider is
connected) and kept as a salted hash plus the last four characters.

Why one server-wide salt and not one per row: a duplicate can only be found by comparing hashes, so every value of a
field must be hashed the same way. The salt is a random 32 bytes made once per database and kept in its settings
table under its own name (not the key-signing secret), so the hashes are useless without that database. The raw
value is never stored, logged or returned: the response carries the last four characters only.
"""

from __future__ import annotations

import hashlib
import hmac
import re
import secrets

from bele.levels.buyers import params as P

SALT_SETTING = "buyers_identity_salt"


def normalise(field: str, value: str) -> str:
    """The canonical form that is hashed, so "1234 5678 901" and "12345678901" are the same account."""
    v = (value or "").strip()
    if field == "phone":
        v = re.sub(r"[\s-]", "", v)
        if v.startswith("+91"):
            v = v[3:]
    elif field == "bank_account":
        v = re.sub(r"[\s-]", "", v)
    elif field == "licence":
        v = re.sub(r"\s", "", v).upper()
    else:
        raise ValueError(f"unknown identity field {field!r}")
    return v


PATTERNS = {"phone": P.PHONE_PATTERN, "bank_account": P.BANK_ACCOUNT_PATTERN, "licence": P.LICENCE_PATTERN}
HINTS = {"phone": "a 10 digit Indian mobile number starting 6 to 9",
         "bank_account": "9 to 18 digits", "licence": "6 to 20 letters, digits, / or -, with at least one digit"}


def check(field: str, value: str) -> str:
    """The normalised value, or ValueError naming the field and the format (never echoing the value)."""
    v = normalise(field, value)
    if not re.fullmatch(PATTERNS[field], v):
        raise ValueError(f"{field}: {HINTS[field]} (format check only; no KYC provider is connected)")
    return v


class Hasher:
    def __init__(self, server) -> None:
        salt = server.get(SALT_SETTING)
        if not salt:
            salt = secrets.token_hex(32)
            server.put(SALT_SETTING, salt)
        self._salt = bytes.fromhex(salt)

    def __call__(self, field: str, normalised: str) -> str:
        return hmac.new(self._salt, f"{field}:{normalised}".encode(), hashlib.sha256).hexdigest()

    def row(self, field: str, normalised: str) -> tuple[str, str]:
        return self(field, normalised), normalised[-P.LAST_CHARS:]
