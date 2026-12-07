"""Turn incident logs into a ranked list of fixes.

Input: incidents.jsonl files (and their rotated copies) that users chose to share, for example from a support report,
plus your own. Each file, or each folder of files, counts as one install. Nothing here collects anything: it only
reads the files you give it.

    python3 testkit/incident_triage.py LOGS... [--latest 0.0.29] [--json] [--top 20]

A fix candidate is one failure fingerprint (app/meshpool_harness/incidents.py: component, code, step, exception type
and the innermost meshpool frame). Ranked by how much it hurts users:
    installs hit x (1 + unrecovered share) x log2(1 + count), x2 when it still happens on --latest
so a failure on many computers that meshpool could not recover from comes first, and one that the newest version
already fixed drops down. Each candidate names where to look (module:function), what meshpool already does about it,
and the likely cause (incidents.HINTS).
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

APP = Path(__file__).resolve().parents[1] / "app"
sys.path.insert(0, str(APP))

from meshpool_harness import incidents as IN  # noqa: E402


def load(paths: list[str]) -> list[tuple[str, dict]]:
    """(install, incident) for every line in the files given (a folder: every incidents.jsonl* inside it)."""
    out = []
    for raw in paths:
        p = Path(raw)
        files = sorted(p.rglob("incidents.jsonl*")) if p.is_dir() else [p]
        for f in files:
            install = str(p if p.is_dir() else f.with_name(f.name.split(".jsonl")[0]))
            try:
                rows = IN._parse(f.read_text(encoding="utf-8", errors="replace").splitlines())
            except OSError as e:
                print(f"skipped {f}: {e}", file=sys.stderr)
                continue
            out += [(install, r) for r in rows]
    return out


def _vkey(v: str) -> tuple:
    return tuple(int(x) if x.isdigit() else 0 for x in str(v or "").split("."))


def rank(items: list[tuple[str, dict]], latest: str = "") -> list[dict]:
    groups: dict = {}
    for install, r in items:
        g = groups.setdefault(r.get("fp"), {"rows": [], "installs": set()})
        g["rows"].append(r)
        g["installs"].add(install)
    if not latest:
        latest = max((r.get("app", "") for _i, r in items), key=_vkey, default="")
    out = []
    for fp, g in groups.items():
        d = IN.digest(g["rows"])[0]
        n, bad = d["count"], d["unrecovered"]
        on_latest = bool(latest) and latest in d["versions"]
        score = len(g["installs"]) * (1 + bad / n) * math.log2(1 + n) * (2 if on_latest else 1)
        d.update(installs=len(g["installs"]), on_latest=on_latest, score=round(score, 2))
        out.append(d)
    out.sort(key=lambda d: -d["score"])
    return out


def markdown(cands: list[dict], top: int) -> str:
    if not cands:
        return "No incidents in the files given."
    lines = ["| # | score | failure | installs | count | not recovered | latest | where |",
             "|---|---|---|---|---|---|---|---|"]
    for i, d in enumerate(cands[:top], 1):
        step = f" [{d['step']}]" if d["step"] else ""
        lines.append(f"| {i} | {d['score']} | {d['component']}/{d['code']}{step} {d['exc']} | {d['installs']} | "
                     f"{d['count']} | {d['unrecovered']} | {'yes' if d['on_latest'] else 'no'} | "
                     f"{' < '.join(d['where']) or '-'} |")
    lines.append("")
    for i, d in enumerate(cands[:top], 1):
        lines.append(f"{i}. {d['component']}/{d['code']} (fp {d['fp']}), versions {', '.join(d['versions']) or '?'}, "
                     f"OS {', '.join(d['os']) or '?'}")
        if d["sample"]:
            lines.append(f"   said: {d['sample']}")
        if d["auto"]:
            lines.append(f"   meshpool already: {d['auto']}")
        if d["fix"]:
            lines.append(f"   likely cause: {d['fix']}")
    return "\n".join(lines)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("logs", nargs="+")
    ap.add_argument("--latest", default="", help="the newest released version (default: the newest seen)")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--top", type=int, default=20)
    a = ap.parse_args(argv)
    cands = rank(load(a.logs), a.latest)
    print(json.dumps(cands[:a.top], indent=2) if a.json else markdown(cands, a.top))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
