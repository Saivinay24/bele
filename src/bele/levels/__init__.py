"""The levels of the final spec (16 Dec 2026), one module or package each, on top of the engine (L0).

A level is a module or package in this folder with a `mount(app, ctx)` function. `mount_levels` imports every one in
name order and calls it, so adding a level never edits api/app.py. `ctx` is the app's own namespace: agent, server
(ServerStore, same engine), keys, clock, lock, need (role check), registered_buyer, buyer_crops, demo_on, operators,
price_book, ranges, person, farmer_id_of, get, run, need_demo, voice, speaker, failures, machines_on, root, data,
evidence, and `ai` (levels/_ai.py: the one door to the language model, with the usage meter and the fallback mode).

Rules every level keeps (docs/FINAL_SPEC_CONTRACT.md in the project folder):
  * the language model never decides money: a rupee figure, a winner, a release or a refusal comes from code;
  * every yes of the farmer still goes through domain/approvals.py;
  * its tables live in its own repo file on the same engine, its numbers in its own params, its sentences in
    bele/lang/more/<level>.py, its tests in tests/test_<level>.py.
"""

from __future__ import annotations

import importlib
import pkgutil
from typing import Any


def level_names() -> list[str]:
    return sorted(m.name for m in pkgutil.iter_modules(__path__) if not m.name.startswith("_"))


ROLES = ("public", "farmer", "buyer", "transporter", "machine", "operator")


def declared_gets() -> dict[str, Any]:
    """What each level says about its own GET endpoints, merged, for the privacy matrix (eval/http_attacks.py):

        GETS         = {"public": {paths}, "farmer": {paths}, "buyer": {...}, "transporter": {...}, "operator": {...}}
                       a path listed for a role must answer that role's key with 200; for every other role it must
                       answer 401, 403 or 404. "public" paths answer everyone.
        GET_QUERY    = {path: {query parameter: value}}; a value may be a fixture name the matrix fills in:
                       "$own_case" (the farmer's own case id), "$won_lot" (a public lot id the demo buyer won),
                       "$lot_for_buyer" (a public lot id in an open round), "$call_id"
        GET_ALSO_OK  = {path: [statuses]} other statuses an allowed role may get (for example 404 when the thing the
                       path names does not exist yet)

    Path placeholders the matrix fills: {cid} and {case_id} (the farmer's own case), {lot_id} and {public_lot_id}
    (a public lot id in an open round), {call_id}. A GET path with any other placeholder must be declared with the
    status it gives in GET_ALSO_OK. Every level module (and levels/_ai.py) may define these three names."""
    gets: dict[str, set[str]] = {r: set() for r in ROLES}
    query: dict[str, dict] = {}
    also: dict[str, list[int]] = {}
    for name in ["_ai", *level_names()]:
        mod = importlib.import_module(f"{__name__}.{name}")
        for role, paths in getattr(mod, "GETS", {}).items():
            gets[role] |= set(paths)
        query.update(getattr(mod, "GET_QUERY", {}))
        also.update(getattr(mod, "GET_ALSO_OK", {}))
    return {"gets": gets, "query": query, "also_ok": also}


def mount_levels(app: Any, ctx: Any) -> list[str]:
    """Mount every level found. Returns the names mounted (also kept on app.state.levels)."""
    from bele.levels._ai import attach

    attach(app, ctx)  # ctx.ai: the one door to the language model, and the usage meter
    mounted = []
    for name in level_names():
        mod = importlib.import_module(f"{__name__}.{name}")
        if hasattr(mod, "mount"):
            mod.mount(app, ctx)
            mounted.append(name)
    app.state.levels = mounted
    return mounted
