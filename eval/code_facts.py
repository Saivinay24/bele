"""M-code: maintainability and testability facts, counted from the tree (never typed by hand).

  1. source lines per package under src/bele (all lines, and non-blank non-comment lines)
  2. interfaces and adapters: typing.Protocol classes and who implements them; the simulated adapters in
     adapters/simulated.py and where they are wired (wiring.py); what swapping one means
  3. the test suite: tests collected, passed, failed, skipped, xfailed, and wall time of one full run
  4. constants.py: every UPPER_CASE number or tuple of numbers, and whether its docstring carries a provenance tag
     ([brief], [research], [ours], [assumed], [demo] or a source) or carries none
  5. lint: ruff (a dev dependency in pyproject.toml) run over src, eval and tests; the count is reported, nothing fixed
Usage: python eval/code_facts.py
"""
from __future__ import annotations

import ast
import json
import re
import subprocess
import sys
import time
from collections import Counter
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src" / "bele"
TAG = re.compile(r"\[(brief|research|ours|assumed|demo|source|S|A|R)[^\]]*\]", re.IGNORECASE)


def lines(p: Path) -> tuple[int, int]:
    raw = p.read_text().splitlines()
    code = [ln for ln in raw if ln.strip() and not ln.strip().startswith("#")]
    return len(raw), len(code)


def packages() -> dict:
    out: dict[str, dict] = {}
    for p in sorted(SRC.rglob("*.py")):
        rel = p.relative_to(SRC)
        pkg = rel.parts[0] if len(rel.parts) > 1 else f"{rel.stem}.py (top level)"
        a, b = lines(p)
        d = out.setdefault(pkg, {"files": 0, "lines": 0, "code_lines": 0})
        d["files"] += 1
        d["lines"] += a
        d["code_lines"] += b
    return out


def interfaces() -> dict:
    protos, impls, sim = {}, {}, []
    for p in SRC.rglob("*.py"):
        tree = ast.parse(p.read_text())
        for n in ast.walk(tree):
            if isinstance(n, ast.ClassDef):
                bases = [getattr(b, "id", getattr(b, "attr", "")) for b in n.bases]
                if "Protocol" in bases:
                    protos[n.name] = {"file": str(p.relative_to(ROOT)),
                                      "methods": [f.name for f in n.body if isinstance(f, ast.FunctionDef)]}
    for name, d in protos.items():
        meths = set(d["methods"])
        for p in SRC.rglob("*.py"):
            for n in ast.walk(ast.parse(p.read_text())):
                if isinstance(n, ast.ClassDef) and n.name != name and meths <= {f.name for f in n.body if isinstance(f, ast.FunctionDef)}:
                    impls.setdefault(name, []).append(f"{n.name} ({p.relative_to(ROOT)})")
    simfile = SRC / "adapters" / "simulated.py"
    wiring = (SRC / "wiring.py").read_text()
    for n in ast.parse(simfile.read_text()).body:
        if isinstance(n, ast.ClassDef):
            sim.append({"class": n.name, "public_methods": [f.name for f in n.body if isinstance(f, ast.FunctionDef)
                                                            and not f.name.startswith("_")],
                        "named_in_wiring.py": bool(re.search(rf"\b{n.name}\b", wiring))})
    return {"protocols": protos, "implementations": impls, "simulated_adapters": sim,
            "swap": ("A simulated adapter has no Protocol class: the agent calls its methods by name. Swapping one for a "
                     "real integration means a new class with the same public methods, constructed in wiring.py "
                     "build_agent instead of the simulated one; the agent and the API do not change. The range "
                     "provider is the one formal interface (typing.Protocol RangeProvider).")}


def literal(node: ast.AST):
    try:
        return ast.literal_eval(node)
    except (ValueError, TypeError, SyntaxError):
        return None  # an expression (a dataclass, a dict comprehension): not a numbered constant


def constants() -> dict:
    tree = ast.parse((SRC / "constants.py").read_text())
    body = tree.body
    rows = []
    for i, n in enumerate(body):
        if isinstance(n, (ast.Assign, ast.AnnAssign)):
            tgt = n.targets[0] if isinstance(n, ast.Assign) else n.target
            name = getattr(tgt, "id", None)
            if not name or not name.isupper():
                continue
            val = literal(n.value)
            numeric = isinstance(val, (int, float)) and not isinstance(val, bool) or (
                isinstance(val, tuple) and val and all(isinstance(x, (int, float)) for x in val))
            if not numeric:
                continue
            doc = body[i + 1].value.value if i + 1 < len(body) and isinstance(body[i + 1], ast.Expr) \
                and isinstance(getattr(body[i + 1], "value", None), ast.Constant) else ""
            line_comment = (SRC / "constants.py").read_text().splitlines()[n.lineno - 1]
            tag = TAG.search(str(doc)) or TAG.search(line_comment)
            rows.append({"name": name, "tag": tag.group(0) if tag else None})
    by = Counter((r["tag"] or "none").split()[0].strip("[],").lower() for r in rows)
    return {"numbered_constants": len(rows), "with_a_tag": sum(1 for r in rows if r["tag"]),
            "without_a_tag": [r["name"] for r in rows if not r["tag"]], "by_tag": dict(by)}


def tests() -> dict:
    t0 = time.perf_counter()
    p = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider"], cwd=ROOT, capture_output=True,
                       text=True, check=False, env={"PYTHONPATH": str(ROOT / "src"), "PATH": "/usr/bin:/bin"})
    wall = time.perf_counter() - t0
    last = [ln for ln in p.stdout.splitlines() if " in " in ln and ("passed" in ln or "failed" in ln)][-1:]
    counts = {k: int(v) for v, k in re.findall(r"(\d+) (passed|failed|skipped|xfailed|xpassed|errors?)", last[0])} if last else {}
    failed = [ln for ln in p.stdout.splitlines() if ln.startswith("FAILED")]
    return {"summary_line": last[0] if last else None, "counts": counts, "wall_seconds": round(wall, 1),
            "failed": failed, "test_files": len(list((ROOT / "tests").glob("test_*.py")))}


def lint() -> dict:
    ruff = Path(sys.executable).with_name("ruff")
    if not ruff.exists():
        return {"configured": True, "ran": False, "why": "ruff not installed in this environment"}
    p = subprocess.run([str(ruff), "check", "src", "eval", "tests", "--output-format", "json", "--no-cache"], cwd=ROOT,
                       capture_output=True, text=True, check=False)
    found = json.loads(p.stdout or "[]")
    return {"configured": "ruff in pyproject.toml [dev]; settings: " + ("[tool.ruff] present" if "[tool.ruff" in (ROOT / "pyproject.toml").read_text() else "ruff defaults"),
            "ran": True, "findings": len(found), "by_rule": dict(Counter(f["code"] for f in found).most_common()),
            "by_area": dict(Counter(Path(f["filename"]).relative_to(ROOT).parts[0] for f in found))}


def main() -> None:
    res = {"protocol": __doc__.strip(), "lines_per_package": packages(), "interfaces": interfaces(),
           "constants": constants(), "lint": lint(), "tests": tests()}
    res["lines_total"] = {k: sum(d[k] for d in res["lines_per_package"].values()) for k in ("files", "lines", "code_lines")}
    out = Path("evidence") / f"M-code_{datetime.now():%Y%m%d-%H%M%S}.json"
    out.write_text(json.dumps(res, indent=2))
    print(json.dumps({k: v for k, v in res.items() if k != "protocol"}, indent=1)[:4000])
    print("saved", out)


if __name__ == "__main__":
    main()
