"""Lint and size budget for the desktop UI (app/meshpool_harness/ui): plain scripts with no build step, so these are
the checks a bundler or a linter would otherwise make.

    python3 testkit/ui_lint.py            # exit 1 and list the problems
    python3 testkit/ui_lint.py --update   # write today's sizes, plus headroom, as the new budget

Checks:
- every .js file parses (node --check, when node is on PATH);
- no two scripts define the same top-level function, const, let, var or class: they share one global scope, and the
  later one silently replaces the earlier;
- no console.log or console.debug left in;
- every .js and .css file, and all of them together, stay within testkit/ui_budget.json. A file that grows past its
  budget fails; raise the budget in the same change, on purpose, with --update.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
UI = ROOT / "app" / "meshpool_harness" / "ui"
BUDGET = Path(__file__).with_name("ui_budget.json")
HEADROOM = 1.05                       # --update leaves 5% room per file, so ordinary fixes do not trip it
TOP = re.compile(r"^(?:async\s+)?function\s*\*?\s*([A-Za-z_$][\w$]*)|^(?:const|let|var|class)\s+([A-Za-z_$][\w$]*)", re.M)
LOG = re.compile(r"^(?!\s*//).*\bconsole\.(?:log|debug)\(", re.M)


def _files() -> list[Path]:
    out = [p for p in sorted(UI.glob("*.js")) + sorted(UI.glob("*.css")) + [UI / "brand" / "tokens.css"] if p.is_file()]
    return out


def _sizes() -> dict:
    return {p.relative_to(UI).as_posix(): p.stat().st_size for p in _files()}


def problems() -> list[str]:
    bad = []
    node = shutil.which("node")
    seen: dict[str, list[str]] = {}
    for p in sorted(UI.glob("*.js")):
        text = p.read_text(encoding="utf-8")
        if node:
            r = subprocess.run([node, "--check", str(p)], capture_output=True, text=True)
            if r.returncode:
                bad.append(f"{p.name}: does not parse: {(r.stderr.strip().splitlines() or ['?'])[-1][:200]}")
        for m in TOP.finditer(text):
            seen.setdefault(m.group(1) or m.group(2), []).append(p.name)
        for m in LOG.finditer(text):
            bad.append(f"{p.name}:{text[:m.start()].count(chr(10)) + 1}: console.log left in")
    for name, where in sorted(seen.items()):
        if len(where) > 1:
            bad.append(f"{name} is defined at the top level of {', '.join(where)}: the later one replaces the earlier")
    if not BUDGET.exists():
        return bad + ["testkit/ui_budget.json is missing: run python3 testkit/ui_lint.py --update"]
    budget = json.loads(BUDGET.read_text(encoding="utf-8"))
    sizes = _sizes()
    for name, size in sizes.items():
        cap = budget["files"].get(name)
        if cap is None:
            bad.append(f"{name} has no budget: run python3 testkit/ui_lint.py --update and commit testkit/ui_budget.json")
        elif size > cap:
            bad.append(f"{name} is {size:,} bytes, over its budget of {cap:,}")
    total = sum(sizes.values())
    if total > budget["total"]:
        bad.append(f"the UI is {total:,} bytes, over its budget of {budget['total']:,}")
    return bad


def update() -> None:
    sizes = _sizes()
    files = {k: int(v * HEADROOM) for k, v in sizes.items()}
    BUDGET.write_text(json.dumps({"doc": "Bytes per UI file and in all; see testkit/ui_lint.py. Raise on purpose.",
                                  "total": int(sum(sizes.values()) * HEADROOM), "files": files}, indent=1) + "\n",
                      encoding="utf-8")
    print(f"wrote {BUDGET.relative_to(ROOT)}: {len(files)} files, {sum(sizes.values()):,} bytes today")


def main() -> int:
    if "--update" in sys.argv:
        update()
        return 0
    bad = problems()
    for b in bad:
        print(b)
    if not bad:
        print(f"ui lint: {len(_files())} files, {sum(_sizes().values()):,} bytes, all within budget")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
