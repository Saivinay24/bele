"""Sentences added by the levels of the final spec, one file per level, so two levels never edit the same table.

A file here holds four dicts with the same keys: KN, TE, HI (what the farmer, buyer or transporter is told in his
language) and EN (the operator and jury mirror). `collect(code)` merges that language's dict from every file, in file
name order; kn.py, te.py, hi.py and en.py add the result to their MESSAGES, so every existing check still holds: a key
missing in one language fails the build, placeholders must agree, each table must be in its own script, and the review
sheet lists every string. The Kannada golden snapshot covers the original sentences only and is not touched by this.

A key defined twice (in two files, or in a file and in a base table) is an error, never a silent overwrite.
"""

from __future__ import annotations

import importlib
import pkgutil


def collect(code: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for m in sorted(pkgutil.iter_modules(__path__), key=lambda m: m.name):
        if m.name.startswith("_"):
            continue
        table = getattr(importlib.import_module(f"{__name__}.{m.name}"), code.upper())
        clash = set(out) & set(table)
        if clash:
            raise ValueError(f"lang/more/{m.name}.py repeats keys already defined: {sorted(clash)}")
        out.update(table)
    return out


def add_to(messages: dict[str, str], code: str) -> None:
    extra = collect(code)
    clash = set(messages) & set(extra)
    if clash:
        raise ValueError(f"lang/more repeats keys of the {code} base table: {sorted(clash)}")
    messages.update(extra)
