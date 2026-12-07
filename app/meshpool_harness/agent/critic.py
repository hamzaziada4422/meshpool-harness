"""A cheap finish critic for code tasks. No model call, no tokens spent deciding.

Design from the OpenHands SDK critics (openhands-sdk 1.21, critic/impl/empty_patch.py and agent_finished.py, MIT): an
agent that claims it is done is judged by its patch. EmptyPatchCritic fails a run whose patch is empty. meshpool reads
the same facts from its own log, without a model: the request asked for a change and no file changed, or source files
changed after the last test run in a task that ran tests. The loop sends the agent back once per turn with one line.

It is on for long tasks (the ones planning.py says need a plan). MH_FINISH_CRITIC=1 turns it on for every code task,
MH_FINISH_CRITIC=0 (or MH_FINISH_CHECK=0) turns it off."""
from __future__ import annotations

import os
import re

_CHANGE = re.compile(
    r"\b(fix|implement|add|build|create|write|refactor|rewrite|rename|remove|delete|change|update|modify|patch|port|"
    r"migrate|make|convert|replace|support|extend)\b", re.I)
_QUESTION = re.compile(r"^\s*(?:how|why|what|which|where|when|who|can you explain|could you explain|explain|"
                       r"is there|are there|does|do you|tell me|show me|review|summari[sz]e|describe)\b", re.I)
_DOC_EXT = (".md", ".txt", ".rst", ".log", ".csv", ".json", ".lock", ".svg", ".png", ".jpg")


def enabled(long_task: bool) -> bool:
    """MH_FINISH_CRITIC: 1 always, 0 never; unset: on for a long task, and off when MH_FINISH_CHECK=0."""
    v = os.environ.get("MH_FINISH_CRITIC", "").strip()
    if v in ("0", "1"):
        return v == "1"
    return bool(long_task) and os.environ.get("MH_FINISH_CHECK", "1") != "0"


def asks_for_change(text: str) -> bool:
    """The request asks for a change to code (a verb of change, and it is not a plain question)."""
    t = (text or "").split("\n\n​")[0].strip()
    if not t or _QUESTION.match(t):
        return False
    return bool(_CHANGE.search(t[:4000]))


def _source(path: str) -> bool:
    return not str(path).lower().endswith(_DOC_EXT)


def verdict(asked: str, changed: list, commands: list, edits: int, is_test) -> str:
    """The reason to send the agent back, or "". changed: files changed this turn (file tools and anything newer than
    the turn start). commands: the shell commands run this turn, each {"cmd", "after_edit"}. edits: the edit count
    now. is_test: tells a test run from other commands."""
    if not changed:
        return ("[meshpool] You were asked to change code, but no file has changed. Make the change now. If none is "
                "needed, say why in one line.") if asks_for_change(asked) else ""
    commands = [c for c in commands if c.get("kind") not in ("flake-rerun", "base-check")]   # a subset re-run or a run on the base is not the check
    tests = [c for c in commands if is_test(str(c.get("cmd", "")))]
    if tests and tests[-1].get("after_edit", edits) < edits and any(_source(f) for f in changed):
        return ("[meshpool] You changed source files after the last test run, so it does not cover them. Run the "
                "tests again. If they cannot run, say why in one line.")
    return ""


def enabled_verify() -> bool:
    """MH_VERIFY_FINISH (default on): a code task that changed source ends only after a check ran (and, in core.py, the
    last check after the change passed or its failure was explained)."""
    return os.environ.get("MH_VERIFY_FINISH", "1") != "0"


def has_check(root) -> bool:
    """The project has something to run that checks code: a test folder or a test runner's config. Reads a few small
    files, starts no process."""
    from pathlib import Path
    r = Path(str(root))

    def text(name):
        try:
            return (r / name).read_text(encoding="utf-8", errors="replace")[:200000]
        except OSError:
            return ""
    try:
        if any((r / d).is_dir() for d in ("tests", "test")) or (r / "pytest.ini").is_file():
            return True
        if any((r / f).is_file() for f in ("Cargo.toml", "go.mod")):
            return True
        if "[tool.pytest" in text("pyproject.toml") or "[tool:pytest]" in text("setup.cfg"):
            return True
        if re.search(r'"test"\s*:', text("package.json")):
            return True
        if re.search(r"^test\s*:", text("Makefile"), re.M):
            return True
    except OSError:
        return False
    return False


def unchecked_verdict(changed: list, commands: list, edits: int, is_test, root) -> str:
    """Source files changed, the project has a runnable check, and nothing that checks ran after the last edit
    (a failed check is core.py's own "last check failed" nudge). Else ""."""
    if not changed or not any(_source(f) for f in changed) or not has_check(root):
        return ""
    commands = [c for c in commands if c.get("kind") not in ("flake-rerun", "base-check")]   # a subset re-run or a run on the base is not the check
    if any(is_test(str(c.get("cmd", ""))) and c.get("after_edit", -1) >= edits for c in commands):
        return ""
    return ("[meshpool] You changed source files and have not run anything that checks them. Run the project's tests "
            "(or its build or lint) now. If they cannot run here, say why in one line.")
