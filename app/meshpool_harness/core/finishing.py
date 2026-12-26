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


# ---------- 0.0.21: finish the whole ask ------------------------------------------------------------------------
# Pure checks for the app loop (agent/core.py _turn). No model calls: a short turn pays a few regex scans.
import os  # noqa: E402
import re  # noqa: E402

_ITEM = re.compile(r"^\s*(?:\d{1,2}[.)]|[-*•])\s+(.+)$", re.M)
_WORD = re.compile(r"[A-Za-z][A-Za-z'-]{4,}")
_STOP = frozenset("""about above after again against being below between could doesn't during every first having
other their there these those through under until where which while would should please thanks really still into
from with that this what when your yours make sure using based each also just like only very will want need
order adding""".split())
_NEEDS_USER = re.compile(r"\b(?:need|needs|needed) (?:your|you to|the user)|\bcan(?:no|')t [^.\n]{0,40}without\b"
                         r"|\bnot (?:possible|able) [^.\n]{0,40}without\b|\bplease (?:send|share|provide|confirm)\b",
                         re.I)


def _words(text: str) -> set:
    """Content words as 4-letter stems: "Optimized the DB query" covers "optimize database queries"."""
    return {w[:4] for w in ({w.lower().strip("'-") for w in _WORD.findall(text or "")} - _STOP)}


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


def _written(name: str, said: str, root) -> bool:
    """The turn names the file, or it is in the project up to three folders down (web/package.json)."""
    from pathlib import Path
    if name.lower() in said.lower():
        return True
    base = Path(root)
    skip = {".git", "node_modules", ".venv", "venv", "__pycache__", ".meshpool"}
    try:
        if (base / name).exists():
            return True
        for dirpath, dirnames, filenames in os.walk(base):
            depth = len(Path(dirpath).relative_to(base).parts)
            dirnames[:] = [d for d in dirnames if d not in skip and depth < 3]
            if name in filenames:
                return True
    except (OSError, ValueError):
        return True                                    # cannot tell: never claim it is missing
    return False


_FENCE = re.compile(r"```.*?(?:```|$)", re.S)
_DIFFISH = re.compile(r"^(?:diff --git|@@ |--- a/|\+\+\+ b/)", re.M)
_QUESTION = re.compile(r"[?\uff1f\u061f]|\b(?:explain|describe|compare|choose|pick|which|what|why|how|where|check if|tell me)\b"
                       r"|^\s*(?!do\s+(?:it|this|that)\b)(?:is|are|can|could|does|do|did|should|would|will|has|have)\s+(?:there|it|this|that|i|we|you|they"
                       r"|[a-z]+ing)\b", re.I | re.M)
_DIGEST = re.compile(r"\b(?:summari[sz]e|summary|review|translate|rewrite|rephrase|proofread)\b", re.I)


def unaddressed(ask, said, root=None) -> list:
    """What the request asked for that the turn shows no trace of, or []. ask: the user's own words (before hook
    notes and @file contents). said: the turn's replies, the arguments of its tool calls and the paths it wrote.
    Two rules, both conservative, and only for a request to do things (not a question, a summary, a review or a
    choice, and nothing inside code blocks or a pasted diff):
    - the request ends with a list of 2 to 12 items: an item with 2 or more content words, none of whose stems the
      turn mentions;
    - a file the request asks to be written (guards.deliverable_names) that the turn never names and that is not in
      the project (three folders deep).
    A reply that says it needs the user, or cannot go on without something, is an answer: nothing is missing."""
    from .guards import deliverable_names
    ask = ask if isinstance(ask, str) else ""
    said = said if isinstance(said, str) else ""
    ask = _FENCE.sub(" ", ask.split("\n\n\u200b")[0][:8000])
    if not ask.strip() or _DIFFISH.search(ask) or _QUESTION.search(ask) or _NEEDS_USER.search(said):
        return []
    out = []
    items = _last_list(ask)
    if 2 <= len(items) <= 12 and not _DIGEST.search(ask):    # a summary of a list is not a list of jobs
        seen = _words(said)
        for it in items:
            w = _words(it)
            if len(w) >= 2 and not (w & seen):
                out.append(it[:120])
    if root is not None:
        for n in sorted(deliverable_names(ask)):
            if not _written(n, said, root):
                out.append(f"write {n}")
    return out[:8]
