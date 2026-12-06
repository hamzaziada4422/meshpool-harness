"""The test files for one of N parallel CI jobs (pr-fast), balanced by each file's recorded run time.

    python testkit/pr_shard.py 4 1     # the files for part 1 of 4, space separated, paths relative to app/
    python testkit/pr_shard.py --record report.xml   # rewrite testkit/test_times.json from a pytest --junitxml run

testkit/test_times.json holds seconds per file. A file it does not list yet (a new test file) is counted by its size,
at the suite's average seconds per byte.

Every file lands in exactly one part, and the split is the same on every run, so a failure always shows in the same
part."""
from __future__ import annotations

import json
import sys
from collections import defaultdict
from pathlib import Path

TESTS = Path(__file__).resolve().parents[1] / "app" / "tests"
TIMES = Path(__file__).with_name("test_times.json")


def _cost() -> dict[str, float]:
    files = sorted(TESTS.glob("test_*.py"))
    known = json.loads(TIMES.read_text(encoding="utf-8")) if TIMES.exists() else {}
    seen = [p for p in files if p.name in known]
    per_byte = (sum(known[p.name] for p in seen) / max(1, sum(p.stat().st_size for p in seen))) if seen else 1.0
    return {p.name: float(known.get(p.name, p.stat().st_size * per_byte)) for p in files}


def parts(n: int) -> list[list[str]]:
    cost = _cost()
    out: list[list[str]] = [[] for _ in range(n)]
    load = [0.0] * n
    for name in sorted(cost, key=lambda f: (-cost[f], f)):   # slowest first, each to the lightest part so far
        i = load.index(min(load))
        out[i].append(f"tests/{name}")
        load[i] += cost[name]
    return [sorted(x) for x in out]


def record(xml: str) -> None:
    import xml.etree.ElementTree as ET
    secs: dict[str, float] = defaultdict(float)
    for case in ET.parse(xml).iter("testcase"):
        f = case.get("file") or (case.get("classname", "").replace(".", "/") + ".py")
        name = Path(f).name
        if name.startswith("test_"):
            secs[name] += float(case.get("time") or 0)
    TIMES.write_text(json.dumps({k: round(v, 1) for k, v in sorted(secs.items())}, indent=0) + "\n", encoding="utf-8")
    print(f"wrote {TIMES.name}: {len(secs)} files, {sum(secs.values()):.0f} s in all")


def main() -> int:
    if sys.argv[1] == "--record":
        record(sys.argv[2])
        return 0
    n, k = int(sys.argv[1]), int(sys.argv[2])
    if not 1 <= k <= n:
        raise SystemExit(f"part {k} of {n}?")
    print(" ".join(parts(n)[k - 1]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
