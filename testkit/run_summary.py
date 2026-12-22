"""The last step of testkit/run_all.sh: one line per suite, and exit 1 unless every suite really passed.

    python testkit/run_summary.py OUT_DIR SUITE...

For each suite run_all.sh leaves OUT_DIR/SUITE.txt (what it printed) and OUT_DIR/SUITE.rc (its exit code). A suite is
green only when both are there, the exit code is 0 and its last "N/M passed" line says all of a number above zero. One
that never ran, crashed before its result line or was stopped by the time limit counts as failed.

The run also fails when a test app called a model that is not on this computer: every app logs its calls in
usage/calls-*.jsonl with the host.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

RESULT = re.compile(r"^(\d+)/(\d+) passed\b", re.M)


def judge(out: Path, name: str) -> tuple[bool, int, int, str]:
    """(green, passed, failed, what happened) for one suite."""
    log, rc = out / f"{name}.txt", out / f"{name}.rc"
    if not log.is_file():
        return False, 0, 0, "did not run"
    text = log.read_text(encoding="utf-8", errors="replace")
    code = rc.read_text().strip() if rc.is_file() else ""
    m = (RESULT.findall(text) or [None])[-1]
    ok, total = (int(m[0]), int(m[1])) if m else (0, 0)
    if code == "":
        return False, ok, total - ok, "stopped before it finished"
    if code == "124":
        return False, ok, total - ok, "stopped by the time limit"
    if not m:
        return False, 0, 0, f"crashed: no result (exit {code})"
    if not total:
        return False, 0, 0, "checked nothing"
    if ok != total:
        return False, ok, total - ok, "failed"
    if code != "0":
        return False, ok, 0, f"crashed after its checks (exit {code})"
    return True, ok, 0, "ok"


def outside_calls(out: Path) -> list[str]:
    """One line for each host other than this computer in the call logs of the run's apps."""
    seen: dict[str, list] = {}
    for f in sorted(out.rglob("usage/calls-*.jsonl")):
        for line in f.read_text(encoding="utf-8", errors="replace").splitlines():
            if not line.strip():
                continue
            try:
                row = json.loads(line)
                host, cost = str(row.get("host") or "no host"), float(row.get("cost") or 0)
            except (ValueError, AttributeError, TypeError):
                host, cost = "unreadable line", 0.0          # a call nobody can account for is not a pass
            name = host.rsplit(":", 1)[0] if re.search(r":\d+$", host) else host
            if name.strip("[]") not in ("127.0.0.1", "localhost", "::1"):
                hit = seen.setdefault(f"{host} in {f.relative_to(out)}", [0, 0.0])
                hit[0] += 1
                hit[1] += cost
    return [f"{k}: {n} call{'' if n == 1 else 's'}, ${c:.6f}" for k, (n, c) in seen.items()]


def main(argv: list[str]) -> int:
    out, names = Path(argv[0]), argv[1:]
    rows = [(n, *judge(out, n)) for n in names]
    print(f"== summary ({out})")
    for n, green, ok, bad, what in rows:
        print(f"{n:<16} {ok:>4} passed  {bad:>4} failed  {'ok' if green else 'FAILED: ' + what}")
    red = [r[0] for r in rows if not r[1]]
    print(f"{len(rows) - len(red)} of {len(rows)} suites green" + (f"; look at: {', '.join(red)}" if red else ""))
    real = outside_calls(out)
    if real:
        print("FAILED: a test app called a model that is not on this computer")
        print("\n".join("  " + x for x in real))
    return 1 if red or real or not rows else 0


if __name__ == "__main__":
    if len(sys.argv) < 2:
        raise SystemExit("Usage: python testkit/run_summary.py OUT_DIR SUITE...")
    sys.exit(main(sys.argv[1:]))
