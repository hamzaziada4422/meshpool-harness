"""Which tests a branch has to pass before it is joined: the tests it changed, and those that name a module it changed.

    python testkit/join_branch.py finance/w-A1 [--base finance/integration]      # prints the test files, one line
    cd app && ../testkit/heavy.sh python -m pytest -q -n 2 $(python ../testkit/join_branch.py finance/w-A1)

Modules that hundreds of tests name (agent/core.py, ui/app.js) are matched by the functions that changed, not by name:
the whole suite covers the rest.
"""
import argparse
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WIDE = 60                                            # a module that more tests than this name is matched by function


def git(*a: str) -> str:
    return subprocess.run(["git", "-C", str(ROOT), *a], capture_output=True, text=True, check=True).stdout


def tests_for(branch: str, base: str) -> list[str]:
    span = f"{base}...{branch}"
    files = [f for f in git("diff", "--name-only", "--diff-filter=d", span).splitlines()]
    names = [f for f in git("ls-tree", "-r", "--name-only", branch, "app/tests").splitlines() if re.search(r"/test_[^/]+\.py$", f)]
    text = {n: git("show", f"{branch}:{n}") for n in names}
    out = {f for f in files if f in text}
    for f in files:
        if f in text or not f.startswith("app/") or not f.endswith((".py", ".js")):
            continue
        stem = Path(f).stem
        named = re.compile(rf"\bimport [^\n]*\b{stem}\b|\b(?:from|import) [\w.]*\b{stem}\b|\b{re.escape(Path(f).name)}\b")
        hits = {n for n, t in text.items() if named.search(t)}
        if stem in ("__init__", "core", "app", "server", "tools", "engine", "build") or len(hits) > WIDE:
            diff = git("diff", "-U0", span, "--", f)
            funcs = set(re.findall(r"(?m)^@@.*?\bdef (\w{4,})", diff)) | set(re.findall(r"(?m)^[+-]\s*def (\w{4,})", diff))
            by = [{n for n, t in text.items() if re.search(rf"\b{x}\b", t)} for x in funcs]
            hits = set().union(*(h for h in by if len(h) <= WIDE // 3))       # a common word names no function
        out |= hits
    return sorted(x.removeprefix("app/") for x in out)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("branch")
    ap.add_argument("--base", default="finance/integration")
    a = ap.parse_args()
    print(" ".join(tests_for(a.branch, a.base)))
