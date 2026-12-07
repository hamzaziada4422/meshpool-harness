"""Tell a model that keeps failing the same check to change approach. No model call.

Reasoning: a check that fails the same way after the model's change means the change did not touch the cause, and
another small tweak on the same assumption rarely will. The signature of a failure (the check command plus the lines
that name what failed, without timings, addresses or line numbers) is compared between runs of the same check with an
edit in between. The notes ride on the tool result, so they cost no extra model round."""
from __future__ import annotations

import hashlib
import os
import re

_FAIL = re.compile(r"^(?:FAILED |ERROR )|Error:|error:|Traceback|AssertionError|^E {3}", re.M)
# Timings, addresses and line numbers change between runs of the same failure; the values in an assertion do not, and
# a change that turns "assert 3 == 4" into "assert 3 == 5" did reach the cause, so those numbers stay in.
_NUM = re.compile(r"0x[0-9a-fA-F]+|\b\d+(?:\.\d+)?\s*(?:ms|s|sec|seconds)\b|\bline \d+|:\d+(?::\d+)?\b|\bpid \d+")

REPEAT_NOTE = ("[meshpool] This check failed the same way as before your last change, so that change did not fix it. "
               "Before editing again: reread the full error, list the causes you have ruled out, and test a "
               "different cause first.")
THIRD_NOTE = ("[meshpool] Same failure three times. Stop editing for a moment: write down what the error says, what "
              "you changed each time and why it did not work, then choose a different approach (a different file, a "
              "different cause, or a smaller reproduction).")
ESCALATED_NOTE = ("[meshpool] Same failure three times. A stronger model is taking over: start from the error, not "
                  "from the previous attempts' assumptions.")


def enabled() -> bool:
    return os.environ.get("MH_STUCK_NOTE", "1") != "0"


def escalation_model() -> str:
    return os.environ.get("MH_ESCALATE_MODEL", "").strip()


def failure_lines(output: str) -> list[str]:
    """The lines that say what failed, normalized so the same failure reads the same on every run."""
    seen, out = set(), []
    for ln in str(output or "").splitlines():
        if not _FAIL.search(ln):
            continue
        ln = re.sub(r"\s+", " ", _NUM.sub("#", ln)).strip()
        if ln and ln not in seen:
            seen.add(ln)
            out.append(ln)
    return sorted(out)[:20]


def failure_sig(cmd: str, output: str) -> str:
    """A short hash of the check and what failed in it, or "" when the output shows no failure line."""
    lines = failure_lines(output)
    if not lines:
        return ""
    key = re.sub(r"\s+", " ", str(cmd or "")).strip() + "\n" + "\n".join(lines)
    return hashlib.sha1(key.encode("utf-8", "replace")).hexdigest()[:16]


def observe(state: dict, sig: str, edits: int) -> str:
    """Record a failing check run; returns "repeat" (2nd occurrence), "third" (3rd or later) or "". state is a dict
    kept for the turn. A run counts as a repeat only when an edit happened since the last run with the same signature."""
    runs = state.setdefault("runs", [])
    count = state.setdefault("n", {})
    prior = [e for s, e in runs if s == sig]
    runs.append((sig, edits))
    if not prior or edits <= prior[-1]:
        return ""
    count[sig] = count.get(sig, 1) + 1
    return "third" if count[sig] >= 3 else ("repeat" if count[sig] == 2 else "")
