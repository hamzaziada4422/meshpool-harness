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


# ---------- the per-chat attempt record --------------------------------------------------------------------------
# Reasoning: the per-turn state above is forgotten when the user comes back with "still broken", so the agent tries
# the same changes again. The record keeps, per failure, what was changed between two runs of it and what came of
# it. It rides on the next user message and survives compaction. MH_ATTEMPT_LOG=0 turns all of it off.
MAX_SIGS = 8
MAX_TRIES = 6
MAX_FILES = 6
RECENT_TURNS = 3


def attempts_enabled() -> bool:
    return os.environ.get("MH_ATTEMPT_LOG", "1") != "0"


def norm_cmd(cmd: str) -> str:
    return re.sub(r"\s+", " ", str(cmd or "")).strip()


def first_failure_line(output: str) -> str:
    """The line that names what failed: a runner's FAILED / ERROR summary line when there is one (it names the test),
    else the first line that looks like a failure."""
    lines = str(output or "").splitlines()
    for ln in [x for x in lines if re.match(r"(?:FAILED|ERROR) ", x)] + [x for x in lines if _FAIL.search(x)]:
        return re.sub(r"\s+", " ", ln).strip()[:160]
    return ""


def record_failure(att: dict, sig: str, cmd: str, output: str, turn: int, files: list, edits: int) -> None:
    """A failing run of a check. A try is added to its failure when an edit happened since the previous run of it
    (`edits` is the workspace's edit counter); a different failure of the same check after an edit closes the earlier
    one as "different"."""
    cmd = norm_cmd(cmd)
    ent = att.get(sig)
    if ent is not None and ent.get("passed"):
        ent = None                                    # it passed once and failed again: a new episode
    if ent is None:
        ent = {"cmd": cmd, "first_line": first_failure_line(output), "tries": [], "last_edits": edits}
    att.pop(sig, None)
    att[sig] = ent                                    # the newest is last, so the cap drops the oldest
    files = [str(f) for f in files][:MAX_FILES]
    for other, o in att.items():                      # this check now fails differently: the earlier failure moved
        if other != sig and o.get("cmd") == cmd:
            if o.get("live") and not o.get("passed") and edits > o["last_edits"]:
                o["tries"] = (o["tries"] + [{"turn": turn, "files": files, "result": "different"}])[-MAX_TRIES:]
            o["live"] = False
    if edits > ent["last_edits"]:
        ent["tries"] = (ent["tries"] + [{"turn": turn, "files": files, "result": "same"}])[-MAX_TRIES:]
    ent["live"], ent["passed"], ent["turn"], ent["last_edits"] = True, False, turn, edits
    while len(att) > MAX_SIGS:
        att.pop(next(iter(att)))


def record_pass(att: dict, cmd: str) -> bool:
    """The check passed: every failure of it is resolved. True when something was marked."""
    cmd, hit = norm_cmd(cmd), False
    for o in att.values():
        if o.get("cmd") == cmd and not o.get("passed"):
            o["passed"], o["live"], hit = True, False, True
            if o["tries"]:
                o["tries"][-1]["result"] = "passed"
    return hit


def _tries_text(tries: list) -> str:
    out = []
    for i, t in enumerate(tries, 1):
        what = "changed " + ", ".join(t["files"]) if t.get("files") else "made edits"
        out.append(f"({i}) {what}: passed" if t["result"] == "passed" else f"({i}) {what}: {t['result']} failure")
    return "; ".join(out)


def attempts_summary(att: dict, turn: int, cap: int = 600, recent: int = RECENT_TURNS) -> str:
    """The still-failing checks of this chat with what was tried, or "". At most 2 failures, newest first, `cap`
    characters. recent: how many turns back the last run of a failure may be (0: any)."""
    live = [o for o in att.values() if o.get("live") and not o.get("passed") and o.get("tries")
            and (not recent or turn - int(o.get("turn", 0)) <= recent)][::-1][:2]
    if not live:
        return ""
    head = "[meshpool] Still failing from earlier in this chat: "
    tail = " Do not repeat those changes; start from a cause you have not tested."
    for keep in (MAX_TRIES, 4, 3, 2, 1):
        parts = [f"{o['cmd'][:80]}: {o['first_line']}. Tried so far: " + _tries_text(o["tries"][-keep:]) + "."
                 for o in live]
        text = head + " Also: ".join(parts) + tail
        if len(text) <= cap:
            return text
    return text[:cap - 3] + "..."
