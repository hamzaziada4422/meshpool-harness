"""Run a stubborn failing check on the base commit, to tell a failure the agent caused from one that was already
there. No model call, no network.

Reasoning: a check that keeps failing after edits may never have been touched by them; a model then spends many rounds
"fixing" a failure that exists on the untouched code too. Running the same command in a temporary worktree of the base
commit answers it in one run: it fails the same way (not caused by the edits), passes (caused by them) or fails
differently (the edits changed the failure). The worktree is separate from the project and from the shared stash;
nothing in the project is touched, and the worktree is always removed again."""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
import time

from meshpool_harness.agent import flaky as FL
from meshpool_harness.agent import stuck as ST

KIND = "base-check"      # the command log's kind for the base run: the finish checks and the receipt ignore it
MAX_PER_CHAT = 2
_DEFAULTS = ("origin/HEAD", "origin/main", "origin/master", "main", "master")

PREEXISTING_NOTE = ("[meshpool] The same check fails the same way on {ref} (before your changes), so your edits did "
                    "not cause it. Decide whether fixing it is part of the task; if it is not, say it was already "
                    "failing and stop editing for it.")
INTRODUCED_NOTE = ("[meshpool] On {ref} (before your changes) this check passes, so something you changed broke it. "
                   "Diff your changes against {ref} (git diff {ref} -- <files>) and look there first.")
DIFFERENT_NOTE = ("[meshpool] On {ref} this check also fails, but differently: {line}. Your changes changed the "
                  "failure; compare the two.")
MISSING_NOTE = ("[meshpool] The check could not run on {ref}: a file it needs (for example a local config that git "
                "does not track) is missing from a clean checkout, so this says nothing about your changes.")
STATUS = "Running the failing check on the base commit to see whether your change caused it"


def enabled() -> bool:
    return os.environ.get("MH_BASE_CHECK", "1") != "0"


def max_secs() -> float:
    try:
        return float(os.environ.get("MH_BASE_CHECK_MAX_S", "300"))
    except ValueError:
        return 300.0


def timeout_s(last: dict) -> int:
    return int(min(float(last.get("secs") or 0) * 2 + 30, 600))


def _git(root, *args, timeout: int = 20) -> tuple[int, str]:
    try:
        r = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=timeout)
    except (OSError, subprocess.SubprocessError):
        return 1, ""
    return r.returncode, r.stdout


def _rev(root, name: str) -> str:
    code, out = _git(root, "rev-parse", "--verify", "--quiet", name + "^{commit}")
    return out.strip() if code == 0 else ""


def base_ref(root) -> str | None:
    """The commit to compare with, or None (not git, no commit, nothing differs from the base)."""
    head = _rev(root, "HEAD")
    if not head:
        return None
    dirty = bool(_git(root, "status", "--porcelain")[1].strip())
    for name in _DEFAULTS:
        if _rev(root, name):
            code, mb = _git(root, "merge-base", "HEAD", name)
            mb = mb.strip()
            if code == 0 and mb:
                if mb != head:
                    return mb                        # commits of our own: the base is where the branch left the default
                return head if dirty else None       # no commits of our own: HEAD without the uncommitted edits
            break
    return head if dirty else None


def cwd_rel(root, cwd) -> str | None:
    """The folder a check ran in, relative to the repository's top folder ("." for the top); None when it is outside."""
    code, top = _git(root, "rev-parse", "--show-toplevel")
    if code != 0 or not top.strip():
        return None
    try:
        rel = os.path.relpath(os.path.realpath(str(cwd or root)), os.path.realpath(top.strip()))
    except ValueError:
        return None
    return None if rel.startswith("..") else rel


def run_on_base(root, ref: str, cmd: str, rel: str, timeout_s: int, runner) -> dict:
    """Run cmd in a temporary worktree of ref, in the folder rel of it, through runner(cmd, cwd, timeout_s) ->
    (output, exit code): the agent's own runner, so the sandbox, the permissions and Stop apply. -> {"code", "out",
    "secs"}; code None when the worktree could not be made. The worktree is always removed, also when runner raises."""
    tmp = tempfile.mkdtemp(prefix="meshpool-base-")
    wt = os.path.join(tmp, "wt")
    t0 = time.time()
    try:
        code, _ = _git(root, "worktree", "add", "--detach", wt, ref, timeout=180)
        if code != 0:
            return {"code": None, "out": "", "secs": 0.0}
        cwd = os.path.normpath(os.path.join(wt, rel or "."))
        out, rc = runner(cmd, cwd, timeout_s)
        return {"code": rc, "out": str(out or ""), "secs": round(time.time() - t0, 1)}
    finally:
        _git(root, "worktree", "remove", "--force", wt, timeout=120)
        _git(root, "worktree", "prune")
        shutil.rmtree(tmp, ignore_errors=True)


_SETUP = re.compile(r"error collecting|ImportError while|ModuleNotFoundError|No module named|command not found|"
                    r"Cannot find module|no tests ran|no test files|\[timed out after", re.I)
_MISSING = re.compile(r"No such file or directory|FileNotFoundError|file or directory not found|ENOENT|"
                      r"cannot find (?:the )?(?:file|path)", re.I)


def missing_file(base_res: dict) -> bool:
    return base_res.get("code") not in (0, None) and bool(_MISSING.search(str(base_res.get("out") or "")))


def first_failure(out: str) -> str:
    for ln in str(out or "").splitlines():
        if ST._FAIL.search(ln):
            return re.sub(r"\s+", " ", ln).strip()[:160]
    return ""


def compare(cmd: str, out_now: str, base_res: dict) -> str:
    """"preexisting" (the base fails the same way), "introduced" (the base passes), "different" (the base fails
    another way) or "inconclusive" (timeout, setup or collection error, nothing comparable)."""
    code, out = base_res.get("code"), str(base_res.get("out") or "")
    if code is None or code in (124, 126, 127):
        return "inconclusive"
    if code == 0:
        return "introduced"
    if re.search(r"\bpytest\b", cmd or "") and code in (4, 5):
        return "inconclusive"
    if _SETUP.search(out) and not FL.failed_ids(cmd, out):
        return "inconclusive"
    sig_base = ST.failure_sig(cmd, out)
    if not sig_base:
        return "inconclusive"
    if sig_base == ST.failure_sig(cmd, out_now):
        return "preexisting"
    ids_now, ids_base = FL.failed_ids(cmd, out_now), FL.failed_ids(cmd, out)
    if ids_now and set(ids_now) == set(ids_base):
        return "preexisting"
    return "different"


def note(verdict: str, ref: str, base_res: dict) -> str:
    """The note for the tool result; "" when the run says nothing (unless a missing file explains why)."""
    short = ref[:8]
    if verdict == "preexisting":
        return PREEXISTING_NOTE.format(ref=short)
    if verdict == "introduced":
        return INTRODUCED_NOTE.format(ref=short)
    if missing_file(base_res):
        return MISSING_NOTE.format(ref=short)
    if verdict == "different":
        return DIFFERENT_NOTE.format(ref=short, line=first_failure(base_res.get("out")) or "see its output")
    return ""


def context_line(verdict: str, ref: str) -> str:
    """One line for the fresh-context diagnosis sub-agent."""
    short = ref[:8]
    return {"preexisting": f"This check fails the same way on {short}, before any of the changes.",
            "introduced": f"This check passes on {short}, before the changes, so the changes broke it.",
            "different": f"This check also fails on {short}, before the changes, but differently."}.get(verdict, "")
