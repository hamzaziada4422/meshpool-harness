"""Whether a step looks at an Office or PDF file and learns nothing: the facts behind the guard against looking at one file again
and again (agent_guards._same_file_looks).

What counts is the answer, never what a command means: did it bring text that this turn has not seen. The very same call once
more, with nothing new, is a repeat, and after many of them tools go off. Another command that brings nothing new may be a
loop or honest work (forty invoices that are all paid, forty words that are not in the report), and no rule can tell which:
the model gets a word of advice, and nothing is refused. Three rounds read the commands to tell more than that, and each
time stopped honest work that was written in a way they didn't know."""
from __future__ import annotations

import json
import os
import re
import unicodedata

from meshpool_harness.agent import repeats as RP

KINDS = (".pptx", ".docx", ".xlsx", ".xlsm", ".pdf", ".pptm", ".ppt", ".doc", ".xls", ".xlsb", ".odt", ".odp", ".ods")
ENDS = re.compile(r"\.(?:pptx|docx|xlsx|xlsm|pdf|pptm|ppt|doc|xls|xlsb|odt|odp|ods)(?![\w])", re.I)
SHELLS = ("bash", "bash_many", "bash_start", "shell", "exec_command", "run_code")
_SKIP = {".git", "node_modules", "__pycache__", ".run", ".meshpool", ".venv", "venv", ".pytest_cache", ".mypy_cache"}
_MARKS = re.compile("[\u200b-\u200f\u202a-\u202e\u2066-\u2069\ufeff\u0640]")   # unseen marks in Arabic names, and the stretch letter
_MANY = 4000                                    # files of a folder that are looked through
_LONG = 8000                                    # characters of a command that are read for the name of a file
_READ = 200_000                                 # characters of an answer that are read


def plain(text: str) -> str:
    """A name as one way of writing it: a Mac keeps é as two characters, a shell writes a space as `\\ `, a link as %20."""
    t = unicodedata.normalize("NFC", _MARKS.sub("", str(text)))
    return re.sub(r"\\([ ()&\[\]])", r"\1", t).replace("%20", " ").replace("\u00a0", " ").replace("\u202f", " ")


def there(root) -> dict:
    """The Office and PDF files in the folder: name in small letters -> [(place, time of change, size)]."""
    out, n = {}, 0
    for d, dirs, names in os.walk(root):
        dirs[:] = sorted(x for x in dirs if x not in _SKIP)
        for f in names:
            n += 1
            if f.lower().endswith(KINDS) and not f.startswith("~$"):
                try:
                    st = os.stat(os.path.join(d, f))
                except OSError:
                    continue
                out.setdefault(plain(f).casefold(), []).append((os.path.relpath(os.path.join(d, f), root), st.st_mtime_ns, st.st_size))
        if n > _MANY:
            break
    return out


def name_in(words: str, files: dict) -> str:
    """The file a command names, for the count and for the sentence about it: the longest name of the folder that stands in
    it, else its last word that ends like an Office file."""
    t = plain(words[:_LONG]).casefold()
    known = max((f for f in files if f in t), key=len, default="")
    if known:
        return known
    m = ENDS.search(t)
    return re.split(r"[\s/\\=(,;|<>&\[`\"']", t[max(0, m.start() - 120):m.end()])[-1] if m else ""


def said(name: str, args: str) -> tuple:
    """(the words of a call, its arguments as a dict): the words are what a file can be named in."""
    try:
        a = json.loads(args or "{}")
    except ValueError:
        return str(args or ""), {}
    if not isinstance(a, dict):
        return str(args or ""), {}
    flat = lambda v: "\n".join(map(str, v)) if isinstance(v, (list, tuple)) else str(v)  # noqa: E731
    return "\n".join(flat(v) for v in a.values()), a


# ---- the answer --------------------------------------------------------------------------------------------------------------
_TOP = re.compile(r"(?m)^(?:Chunk ID|Wall time|Total output lines|Original token count|Process exited with code|Output:|\[exit \d+\]|"
                  r"\(no output\)|\[\.\.\. the line above repeated \d+ more times\])[^\n]*\n?")
_NOISE = re.compile(r"\b0x[0-9a-f]+\b|(?m:^[0-9a-f]{6,8}:? (?:[0-9a-f]{2,4} ){4,}[^\n]*$)", re.I)   # an object's address, a dump of bytes
_JUNK = re.compile(r"[\x00-\x08\x0e-\x1f\ufffd]")
_WORD = re.compile(r"\w+")


def bare(out: str) -> str:
    """An answer without what a tool or meshpool puts around it."""
    return _TOP.sub("", str(out or "")[:_READ].split("\n[meshpool] ")[0])


def _junk(t: str) -> bool:
    return len(_JUNK.findall(t)) * 10 > len(t)


def short(out: str) -> bool:
    """An answer of a few words ("paid", 0, [], nothing at all): it is as true of the next item, so it is no sign of a loop.
    A page without text prints one character that is no letter; the bytes of a file are many."""
    t = bare(out).strip()
    return (len(t) < 4 or not _junk(t)) and len(_WORD.findall(t)) < 8


def shown(out: str) -> list:
    """The words of an answer, without times and addresses. The bytes of a file that is no text show nothing."""
    t = bare(out)
    if _junk(t):
        return []
    return _WORD.findall(RP._TIMES.sub(" ", _NOISE.sub(" ", t)).casefold())


def news(seen: dict, words: str, out: str) -> int:
    """2 when the answer shows text that was not shown before (seen: of this file), a third of it or forty words; 1 when it was shown
    once: a clause looked up after the whole contract was read; 0 when all of it was shown twice or more. What the command says itself and gets printed
    again is not part of it, so the same passage a line longer each time brings nothing new."""
    w = shown(out)
    own = set(_WORD.findall(plain(words[:_LONG]).casefold()))
    w = [x for x in w if x not in own] or w
    now = {hash(tuple(w[i:i + 3])) for i in range(max(1, len(w) - 2))} if w else set()
    often = [seen.get(x, 0) for x in now]
    seen.update((x, n + 1) for x, n in zip(now, often))
    enough = lambda n: n >= 40 or 3 * n >= len(now) > 0  # noqa: E731
    return 2 if enough(often.count(0)) else 1 if enough(sum(n < 2 for n in often)) else 0


_FIND = re.compile(r"\b(?:[efz]?grep|pdfgrep|rg|findstr|Select-String)\b", re.I)
_ONE = re.compile(r"\[exit 1\]|exited with code 1\b")
_DIFF = re.compile(r"(?:^|[\s;&|(])(?:diff|cmp|comm)\s")


def answered(name: str, words: str, out: str) -> bool:
    """Exit code 1 as an answer, not as a failure: a search that found nothing, two files that differ."""
    if name not in SHELLS or not _ONE.search(str(out)[:200]):
        return False
    w = shown(out)
    return bool(_FIND.search(words)) and w in ([], ["0"]) or bool(_DIFF.search(words)) and bool(w)
