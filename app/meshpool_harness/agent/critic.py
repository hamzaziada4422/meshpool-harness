"""A cheap finish critic for code tasks. No model call, no tokens spent deciding.

Design from the OpenHands SDK critics (openhands-sdk 1.21, critic/impl/empty_patch.py and agent_finished.py, MIT): an
agent that claims it is done is judged by its patch. EmptyPatchCritic fails a run whose patch is empty. meshpool reads
the same facts from its own log, without a model: source files changed after the last test run in a task that ran tests.
The loop sends the agent back once per turn with one line. No word of the request decides anything here.

It is on for long tasks (the ones planning.py says need a plan). MH_FINISH_CRITIC=1 turns it on for every code task,
MH_FINISH_CRITIC=0 (or MH_FINISH_CHECK=0) turns it off."""
from __future__ import annotations

import os
import re

# files that are no source code: words, data, pictures and Office files
_DOC_EXT = (".md", ".txt", ".rst", ".log", ".csv", ".tsv", ".json", ".lock", ".svg", ".png", ".jpg", ".jpeg", ".gif", ".webp", ".pdf", ".doc", ".docx",
            ".odt", ".rtf", ".xls", ".xlsx", ".xlsm", ".ods", ".ppt", ".pptx", ".odp", ".key", ".parquet", ".eml", ".msg")


def enabled(long_task: bool) -> bool:
    """MH_FINISH_CRITIC: 1 always, 0 never; unset: on for a long task, and off when MH_FINISH_CHECK=0."""
    v = os.environ.get("MH_FINISH_CRITIC", "").strip()
    if v in ("0", "1"):
        return v == "1"
    return bool(long_task) and os.environ.get("MH_FINISH_CHECK", "1") != "0"


def _source(path: str) -> bool:
    return not str(path).lower().endswith(_DOC_EXT)


def verdict(changed: list, commands: list, edits: int, is_test) -> str:
    """The reason to send the agent back, or "". changed: files changed this turn (file tools and anything newer than
    the turn start). commands: the shell commands run this turn, each {"cmd", "after_edit"}. edits: the edit count
    now. is_test: tells a test run from other commands."""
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
    """Source files changed, there is a check (the project has one, or one ran in this turn), and nothing that checks ran after the last edit
    (a failed check is core.py's own "last check failed" nudge). Else ""."""
    if not any(_source(f) for f in changed):
        return ""
    commands = [c for c in commands if c.get("kind") not in ("flake-rerun", "base-check")]   # a subset re-run or a run on the base is not the check
    checks = [c for c in commands if is_test(str(c.get("cmd", "")))]
    if any(c.get("after_edit", -1) >= edits for c in checks) or not (checks or has_check(root)):
        return ""
    return ("[meshpool] You changed source files and have not run anything that checks them. Run the project's tests "
            "(or its build or lint) now. If they cannot run here, say why in one line.")
