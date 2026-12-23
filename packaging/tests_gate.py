#!/usr/bin/env python3
"""The release gate's first question: did the `tests` workflow pass on this exact commit? v0.0.51 went out while its own
tests run was red. Exit 0 only when it did; a missing, running, cancelled or failed run, a run of only some of the jobs,
or no answer from GitHub all stop the release. Reads only, through `gh` (GITHUB_TOKEN needs actions: read).

    python3 packaging/tests_gate.py COMMIT [OWNER/REPO]

Used by .github/workflows/release.yml before the Mac builds and again before anything is published, and by
packaging/release.sh.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys

NEEDED = ("pytest", "windows")          # the jobs of tests.yml a change on main runs; windows-perf alone proves nothing


def full(jobs: list[dict]) -> bool:
    """Did every needed job run and pass? A matrix job is listed once per leg, as "pytest (3.12)"."""
    legs = {n: [j for j in jobs if j.get("name") == n or str(j.get("name", "")).startswith(n + " (")] for n in NEEDED}
    return all(got and all(j.get("conclusion") == "success" for j in got) for got in legs.values())


def verdict(sha: str, runs: list[dict], jobs_of) -> tuple[bool, str]:
    """(may be released, why). The newest run decides. One that passed but ran only some jobs is no proof, and no
    objection either: the run before it is asked."""
    runs = [r for r in runs if r.get("head_sha") == sha and r.get("event") != "pull_request"]   # those run a few tests only
    for r in sorted(runs, key=lambda r: r.get("run_number") or 0, reverse=True):
        at = f"({r.get('html_url', '')})"
        if r.get("status") != "completed":
            return False, f"its tests run has not finished: {r.get('status')} {at}"
        if r.get("conclusion") != "success":
            return False, f"its tests run ended as {r.get('conclusion')} {at}"
        if full(jobs_of(r["id"])):
            return True, f"its tests run passed {at}"
    return False, "it has no tests run of all jobs" + (", only of some" if runs else "")


def _gh(path: str) -> dict:
    r = subprocess.run(["gh", "api", path], capture_output=True, text=True, timeout=60)
    if r.returncode:
        raise RuntimeError(f"GitHub could not be asked: {(r.stderr or r.stdout).strip()[:300]}")
    return json.loads(r.stdout)


def main(argv: list[str]) -> int:
    sha, repo = argv[0], argv[1] if len(argv) > 1 else os.environ.get("GITHUB_REPOSITORY", "")
    try:
        if len(sha) != 40 or not repo:
            raise RuntimeError(f"a full commit id and OWNER/REPO are needed, not {argv}")
        ok, why = verdict(sha, _gh(f"repos/{repo}/actions/workflows/tests.yml/runs?head_sha={sha}&per_page=100")["workflow_runs"],
                          lambda i: _gh(f"repos/{repo}/actions/runs/{i}/jobs?per_page=100")["jobs"])
    except Exception as e:  # noqa: BLE001  no answer is not a pass
        ok, why = False, str(e) or type(e).__name__
    if ok:
        print(f"Commit {sha[:12]}: {why}")
        return 0
    print(f"::error::Not released: commit {sha[:12]}: {why}. Run the tests workflow with all jobs on this commit (gh workflow "
          f"run tests.yml --ref BRANCH_OR_TAG -f jobs=all, where this commit is the newest), fix what fails, and start "
          "the release again once it is green.")
    return 1


if __name__ == "__main__":
    if len(sys.argv) < 2:
        raise SystemExit("Usage: python3 packaging/tests_gate.py COMMIT [OWNER/REPO]")
    sys.exit(main(sys.argv[1:]))
