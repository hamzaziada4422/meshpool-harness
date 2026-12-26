"""How many special-case rules the app has: patterns (compiled, and written inside a
call), MH_ settings and "Not run" refusals, in the code that ships.

    python testkit/rule_count.py            # the numbers now
    python testkit/rule_count.py REV        # the same count on another commit, so before and after use one method
"""
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WHAT = {"patterns": r"\bre\.compile\(", "not_run": r"Not run\b",
        # the same rule written inside a call: left out, a pattern moved from one form to the other would count as removed
        "inline": r"\bre\.(?:search|match|fullmatch|findall|finditer|subn?|split)\(\s*(?:[rRbBfF]{0,2}[\"'])"}


def texts(rev: str | None):
    git = ["git", "-C", str(ROOT)]
    names = subprocess.run(git + (["ls-tree", "-r", "--name-only", rev, "app"] if rev else ["ls-files", "app"]),
                           capture_output=True, text=True, check=True).stdout.splitlines()
    names = [n for n in names if n.endswith(".py") and "/tests/" not in n and "/vendor/" not in n]
    if not rev:
        return [(ROOT / n).read_text(encoding="utf-8", errors="replace") for n in names if (ROOT / n).exists()]
    out = subprocess.run(git + ["cat-file", "--batch"], input="".join(f"{rev}:{n}\n" for n in names).encode(),
                         capture_output=True, check=True).stdout
    return [out.decode("utf-8", "replace")]


def count(rev: str | None = None) -> dict:
    ts = texts(rev)
    r = {k: sum(len(re.findall(p, t)) for t in ts) for k, p in WHAT.items()}
    r["settings"] = len({m for t in ts for m in re.findall(r"\bMH_[A-Z0-9_]+", t)})
    r["lines"] = sum(t.count("\n") for t in ts)
    return r


if __name__ == "__main__":
    print(count(sys.argv[1] if len(sys.argv) > 1 else None))
