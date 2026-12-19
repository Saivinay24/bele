"""Create or update Bele's Lyzr agents (one per level), idempotent, by name.

    PYTHONPATH=src .venv/bin/python scripts/lyzr_agents.py                    # list what exists
    PYTHONPATH=src .venv/bin/python scripts/lyzr_agents.py --apply openai gpt-4o
    PYTHONPATH=src .venv/bin/python scripts/lyzr_agents.py --delete           # remove all bele-<level> agents

Reads LYZR_API_KEY from the environment or .env; never prints it.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

from bele.levels._lyzr import AGENT_PREFIX, DESCRIBE, LEVELS, MANAGERS, ROLE, Lyzr, agent_spec


def _key() -> str:
    if os.environ.get("LYZR_API_KEY"):
        return os.environ["LYZR_API_KEY"]
    env = Path(__file__).resolve().parents[1] / ".env"
    for line in env.read_text().splitlines():
        if line.startswith("LYZR_API_KEY="):
            return line.split("=", 1)[1].strip().strip("'\"")
    sys.exit("LYZR_API_KEY is not set")


def main(argv: list[str]) -> None:
    lz = Lyzr(_key())
    have = lz.agents()
    if "--delete" in argv:
        for level, a in have.items():
            lz._transport("DELETE", f"/v3/agents/{a['id']}")
            print("deleted", AGENT_PREFIX + level)
        return
    if "--apply" in argv:
        i = argv.index("--apply")
        provider, model = argv[i + 1], argv[i + 2]
        for level in LEVELS:
            spec = agent_spec(level, provider, model)
            if level in have:
                lz._transport("PUT", f"/v3/agents/{have[level]['id']}", spec)
                print("updated", spec["name"], f"{provider}/{model}")
            else:
                out = lz._transport("POST", "/v3/agents/", spec)
                print("created", spec["name"], f"{provider}/{model}", out.get("agent_id"))
        lz._agents = None
        have = lz.agents()
        for name, (desc, team) in MANAGERS.items():  # the teams, as Studio draws them
            spec = {**agent_spec(name, provider, model), "description": desc,
                    "agent_goal": "Route each Bele task to the one specialist agent that does it; never decide money.",
                    "managed_agents": [{"id": have[t]["id"], "name": AGENT_PREFIX + t,
                                        "usage_description": DESCRIBE.get(t, f"Bele {t} level")}
                                       for t in team if t in have]}
            spec.pop("response_format", None)
            if name in have:
                lz._transport("PUT", f"/v3/agents/{have[name]['id']}", spec)
                print("updated manager", spec["name"], len(spec["managed_agents"]), "agents")
            else:
                out = lz._transport("POST", "/v3/agents/", spec)
                print("created manager", spec["name"], len(spec["managed_agents"]), "agents", out.get("agent_id"))
        lz._agents = None
        have = lz.agents()
    for level, a in sorted(have.items()):
        print(f"{AGENT_PREFIX}{level:10} {a['model']:32} {a['id']}")


if __name__ == "__main__":
    main(sys.argv[1:])
