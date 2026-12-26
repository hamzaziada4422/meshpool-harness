"""Finish-time checks shared by the benchmark loop (core/loop.py) and the app agent (agent/core.py)."""
from __future__ import annotations

from .guards import TEST_PATH


def scope_report(ws, done: str = "finish") -> str | None:
    """MH_SCOPE_CHECK=1: at the first finish, if the change spreads past a minimal fix (more than one non-test source
    file, or more than 30 changed non-test lines), show the per-file diff size once and ask to drop what the task
    does not need. Rule fixed in advance, not tuned on any task. None = nothing to show."""
    try:
        out, _ = ws._run("git diff --numstat HEAD -- . ':!.run' ':!.junie' 2>/dev/null", 30, "bash", record=False)
    except Exception:                                 # noqa: BLE001 - a report must never break a run
        return None
    rows = []
    for line in str(out).splitlines():
        parts = line.split("\t")
        if len(parts) != 3 or not parts[0].isdigit() or not parts[1].isdigit() or TEST_PATH.search(parts[2]):
            continue
        rows.append((parts[2], int(parts[0]) + int(parts[1])))
    if len(rows) <= 1 and sum(n for _, n in rows) <= 30:
        return None
    lines = "\n".join(f"  {f}: {n} lines" for f, n in sorted(rows, key=lambda r: -r[1])[:10])
    return (f"Scope check (shown once; {done} is accepted next time). Your change touches these non-test files:\n"
            + lines + "\nTests check the behaviour the task asks for, and every extra change is a chance to "
            "break one. Keep the smallest fix that does what the task asks: revert edits it does not need (git "
            "checkout -- <file> for a whole file), re-run your check, then {done}. If every change is needed, {done} "
            "again.".format(done=done))


# ---------- reading a request (agent/goal.py) ------------------------------------------------------------------------
import re  # noqa: E402

_ITEM = re.compile(r"^\s*(?:\d{1,2}[.)]|[-*•])\s+(.+)$", re.M)
_WORD = re.compile(r"[A-Za-z][A-Za-z'-]{4,}")
_STOP = frozenset("""about above after again against being below between could doesn't during every first having
other their there these those through under until where which while would should please thanks really still into
from with that this what when your yours make sure using based each also just like only very will want need
order adding""".split())
def is_question(ask) -> bool:
    """True for a question or a request to explain, compare or choose (not a request to do things)."""
    return bool(isinstance(ask, str) and _QUESTION.search(_FENCE.sub(" ", ask[:8000])))


def _last_list(ask: str) -> list:
    """The items of the request's last list, when the request ends with it (a closing line may follow). A list
    with an instruction after it is context ("Our stack:\n- PostgreSQL\n- Redis\nSet up docker compose")."""
    ms = list(_ITEM.finditer(ask))
    if not ms:
        return []
    block = [ms[-1]]
    for m in reversed(ms[:-1]):                        # the run of item lines that ends at the last item
        if ask[m.end():block[0].start()].strip():
            break
        block.insert(0, m)
    tail = ask[block[-1].end():]
    if len(tail.strip()) > 160 or len({w.lower() for w in _WORD.findall(tail)} - _STOP) >= 3:
        return []                                      # more than a closing line ("Thanks!") follows the list
    return [m.group(1).strip() for m in block]


_FENCE = re.compile(r"```.*?(?:```|$)", re.S)
_QUESTION = re.compile(r"[?\uff1f\u061f]|\b(?:explain|describe|compare|choose|pick|which|what|why|how|where|check if|tell me)\b"
                       r"|^\s*(?:is|are|can|could|does|do|did|should|would|will|has|have)\s+(?:there|it|this|that|i|we|you|they"
                       r"|[a-z]+ing)\b", re.I | re.M)
