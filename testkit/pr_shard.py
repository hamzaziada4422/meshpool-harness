"""The test files for one of N parallel CI jobs (pr-fast), balanced by file size as a stand-in for run time.

    python testkit/pr_shard.py 4 1     # the files for part 1 of 4, space separated, paths relative to app/

Every file lands in exactly one part, and the split is the same on every run, so a failure always shows in the same
part."""
from __future__ import annotations

import sys
from pathlib import Path

TESTS = Path(__file__).resolve().parents[1] / "app" / "tests"


def parts(n: int) -> list[list[str]]:
    files = sorted(TESTS.glob("test_*.py"), key=lambda p: (-p.stat().st_size, p.name))
    out: list[list[str]] = [[] for _ in range(n)]
    load = [0] * n
    for p in files:                                  # largest first, each to the lightest part so far
        i = load.index(min(load))
        out[i].append(f"tests/{p.name}")
        load[i] += p.stat().st_size
    return [sorted(x) for x in out]


def main() -> int:
    n, k = int(sys.argv[1]), int(sys.argv[2])
    if not 1 <= k <= n:
        raise SystemExit(f"part {k} of {n}?")
    print(" ".join(parts(n)[k - 1]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
