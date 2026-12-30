"""Which file a step looks at, and whether it shows anything the model has not seen in this turn: the facts behind the guard
against looking at one file again and again (agent_guards._same_file_looks).

Counting looks alone goes wrong both ways. By the text of the command, `head -c 5 deck.pptx` and `head -c 6 deck.pptx` were two
files and 120 looks went by; by the name of the file alone, a model that reads an annual report one page at a time is
stopped at page 15. So a look counts only when it brings nothing new: no page, slide, sheet, range or text that was not seen before."""
from __future__ import annotations

import difflib
import fnmatch
import hashlib
import json
import os
import re
import unicodedata

from meshpool_harness.agent import repeats as RP

KINDS = (".pptx", ".docx", ".xlsx", ".xlsm", ".pdf")
OLDER = (".pptm", ".ppt", ".doc", ".xls", ".xlsb", ".odt", ".odp", ".ods")    # only for a file that is there: `self.doc` is code
ENDS = re.compile(r"\.(?:pptx|docx|xlsx|xlsm|pdf|pptm|ppt|doc|xls|xlsb|odt|odp|ods)(?![\w])", re.I)
_SKIP = {".git", "node_modules", "__pycache__", ".run", ".meshpool", ".venv", "venv", ".pytest_cache", ".mypy_cache"}
_MARKS = re.compile("[\u200b-\u200f\u202a-\u202e\u2066-\u2069\ufeff\u0640]")   # unseen marks in Arabic names, and the stretch letter
_SHELLS = ("bash", "bash_many", "bash_start", "shell", "exec_command", "run_code")
_MANY = 4000                                    # files of a folder that are looked through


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
            if f.lower().endswith(KINDS + OLDER) and not f.startswith("~$"):
                try:
                    st = os.stat(os.path.join(d, f))
                except OSError:
                    continue
                out.setdefault(plain(f).casefold(), []).append((os.path.relpath(os.path.join(d, f), root), st.st_mtime_ns, st.st_size))
        if n > _MANY:
            break
    return out


def _word(line: str) -> str:
    """The last word of a line, without the folders before it: annual.pdf of `head -c 5 /Users/mona/annual.pdf`."""
    return re.split(r"[\\/]", re.split(r"[\s=(,;|<>&\[`\"']", line)[-1])[-1]


def _in_quotes(line: str) -> str:
    """The name in a quote that is still open at the end of this line, "" when none is. A whole command in quotes is no name."""
    at = max(line.rfind("'"), line.rfind('"'))
    if at < 0 or line[:at + 1].count(line[at]) % 2 == 0:
        return ""
    name = re.split(r"[\\/]", line[at + 1:])[-1]
    return "" if re.search(r"\s-\w|[|;&<>=(]", line[at + 1:]) else name.strip()


_LIST = re.compile(r"(?m)(?:^|(?<=[;&|(]))\s*(?:ls|du|find(?![^|;&\n]*-exec))\b[^|;&\n]*\*[^|;&\n]*")      # ls *.xlsx: which files are there


def names(text: str, files: dict) -> set:
    """The Office and PDF files this text names, each in one way however it is written: with spaces and no quotes, with a
    path of any system, in capitals, with a pattern (`*.pptx`), with a letter wrong."""
    out = set()
    t = _LIST.sub(" ", plain(text))
    for m in ENDS.finditer(t):
        line = t[max(0, m.end() - 260):m.end()].rsplit("\n", 1)[-1]
        low, end = line.casefold(), m.group(0).lower()
        whole = [f for f in files if low.endswith(f) and not low[:-len(f)][-1:].isalnum()]
        if whole:                                  # a file that is there: the longest name that ends here
            out.add(max(whole, key=len))
            continue
        name = (_in_quotes(line) or _word(line)).casefold()
        loose = re.sub(r"\$?\{[^}]*\}|\$\w+|%s", "*", name)
        loose = "*" + end if loose == end else loose
        if re.search(r"[*?]", loose):              # a pattern, a variable, `name.endswith('.pptx')`: the files it can mean
            out |= set(fnmatch.filter(files, loose)) or ({loose} if end in KINDS else set())
            continue
        if end not in KINDS:
            continue
        near = difflib.get_close_matches(name, [f for f in files if re.findall(r"\d+", f) == re.findall(r"\d+", name)], 1, 0.88)
        out.add(near[0] if near else name)         # deck_borad.pptx is deck_board.pptx; v2 is never v3
    return out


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


# ---- the parts of a file a look names -----------------------------------------------------------------------------------------
_INDEX = re.compile(r"\b([A-Za-z_]\w*)\[\s*(-?\d*)\s*(:?)\s*(-?\d*)")
_CELLS = re.compile(r"(?<=[\"'!\[(,;: ])\$?([A-Z]{1,3})\$?(\d{1,7})(?::\$?([A-Z]{1,3})\$?(\d{1,7}))?(?=[\"'\]),;\s]|$)")
_CELL = re.compile(r"\bcell\(\s*(?:row\s*=\s*)?(\d+)\s*,\s*(?:column\s*=\s*)?(\d+)")
_SHEET = re.compile(r"\[\s*[\"']([^\"'\]\n]+)[\"']\s*\]|\bsheet(?:_?name)?\s*[=:]\s*[\"']([^\"'\n]+)[\"']|[\"']([^\"'!\n]+)[\"']?![$A-Z]", re.I)
_PAGES = re.compile(r"(?:^|\s)-f\s*(\d+)(?:\s+-l\s*(\d+))?|(?:^|\s)(?:-p|--pages?|--range)[ =]?\s*(\d+)(?:\s*-\s*(\d+))?")
_ROWS = re.compile(r"\bmin_row\s*=\s*(\d+)(?:.{0,40}?max_row\s*=\s*(\d+))?|\bskiprows\s*=\s*(\d+)(?:.{0,40}?nrows\s*=\s*(\d+))?")
_RANGE = re.compile(r"\brange\(\s*(\d+)\s*(?:,\s*(\d+))?")
_SED = re.compile(r"\bsed\s+-n\s+[\"']?(\d+)(?:,(\d+))?p")
_FIND = re.compile(r"\b(?:[efz]?grep|pdfgrep|rg|findstr|Select-String)\b(?:\s+-[ABCm]\s*\d+|\s+-\S+)*\s+(\"[^\"\n]+\"|'[^'\n]+'|[^\s|;&]+)", re.I)
_IN = re.compile(r"(?:\"([^\"\n]{2,60})\"|'([^'\n]{2,60})')(?:\.\w+\(\))?\s+(?:not\s+)?in\b|"                              # 'stock' in p.text
                 r"(?:\.(?:find|index|count|startswith)|\bre\.\w+)\(\s*r?(?:\"([^\"\n]{2,60})\"|'([^'\n]{2,60})')")
_PART_KEY = re.compile(r"page|slide|sheet|range|cells?$|refs?$|offset|start|from|row|line|section|part", re.I)
_END_KEY = {"end", "to", "limit", "max_row", "end_line", "count"}
_FIND_KEY = {"query", "pattern", "search", "find", "question", "q"}
FAR = 10 ** 7


def _col(letters: str) -> int:
    n = 0
    for c in letters:
        n = n * 26 + ord(c) - 64
    return n


def parts(name: str, words: str, args: dict) -> tuple:
    """(the parts a call names, the words it searches for). A part is (what it is a part of, first row, last row, first
    column, last column); a page, a slide or a line is a row."""
    out, finds = [], []
    if name not in _SHELLS:
        end = next((int(args[k]) for k in _END_KEY if str(args.get(k, "")).isdigit()), None)
        sheet = str(args.get("sheet") or "").casefold()
        for k, v in args.items():
            if k in _FIND_KEY and isinstance(v, str):
                finds.append(v)
            if not _PART_KEY.search(k):
                continue
            for one in v if isinstance(v, (list, tuple)) else re.split(r"[,;]", str(v)):
                one = str(one).strip()
                m = re.fullmatch(r"(\d{1,9})(?:\s*-\s*(\d{1,9}))?", one)
                c = _CELLS.search(" " + one)
                if m:
                    a = int(m[1])
                    out.append(((k,), a, int(m[2] or (end if end and end > a else a)), 0, 0))
                elif c:
                    out.append(_rect(("cells", sheet or one.rpartition("!")[0].casefold()), c))
                elif one:
                    out.append(((k, one.casefold()), 0, 0, 0, 0))
        return out, finds
    t = plain(words)
    for m in _FIND.finditer(t):
        finds.append(m[1])
    finds += [next(filter(None, m.groups())) for m in _IN.finditer(t)]
    sheets = tuple(sorted({s.casefold() for m in _SHEET.finditer(t) if not re.fullmatch(r"\$?[A-Z]{1,3}\$?\d+(?::.*)?", s := m[1] or m[2] or m[3])}))
    if sheets:
        out.append((("sheet", *sheets), 0, 0, 0, 0))
    before: dict = {}
    for m in _INDEX.finditer(t):
        if not (m[2] or m[4]):
            continue
        a = int(m[2] or 0)
        b = (int(m[4]) if m[4] else FAR) if m[3] else a
        rest = t[m.end():m.end() + 1]
        if not m[3] and rest != "]" and rest != ",":
            continue
        scope = (m[1], sheets, *(x for w, x in before.items() if w != m[1]))
        out.append((scope, a, max(a, b - 1) if m[3] else a, 0, 0))
        before[m[1]] = (m[1], a, b)
    out += [_rect(("cells", *sheets), m) for m in _CELLS.finditer(t)]
    out += [(("cells", *sheets), int(m[1]), int(m[1]), int(m[2]), int(m[2])) for m in _CELL.finditer(t)]
    for what, rx in (("page", _PAGES), ("row", _ROWS)):
        for m in rx.finditer(t):
            a = int(m[1] or m[3])
            b = int(m[2] or m[4] or a)
            out.append(((what, sheets), a, a + b if m[3] and what == "row" else max(a, b), 0, 0))
    out += [(("range", sheets), int(m[1]) if m[2] else 0, max(int(m[1]), int(m[2] or m[1]) - 1), 0, 0) for m in _RANGE.finditer(t)]
    out += [(("line",), int(m[1]), int(m[2] or m[1]), 0, 0) for m in _SED.finditer(t)]
    return out, finds


def _rect(scope: tuple, m) -> tuple:
    r1, c1 = int(m[2]), _col(m[1])
    return (scope, r1, int(m[4] or r1), c1, _col(m[3]) if m[3] else c1)


def _covered(one: tuple, seen: list) -> bool:
    """More than two thirds of this part was named before: rows 2 to 51 after rows 1 to 50 are no new ground."""
    _, r1, r2, c1, c2 = one
    size = (r2 - r1 + 1) * (c2 - c1 + 1)
    return any(max(0, min(r2, b) - max(r1, a) + 1) * max(0, min(c2, d) - max(c1, c) + 1) * 3 > 2 * size for a, b, c, d in seen)


def _add(seen: dict, asked: list) -> bool:
    """Remember these parts; True when one of them is new."""
    new = False
    for one in asked:
        was = seen.setdefault(one[0], [])
        if not _covered(one, was):
            new = True
            was.append(one[1:])
    return new


def new_part(seen: dict, command: str) -> bool:
    """The command names a page, slide, row or cell, or searches for a word, that none before it did."""
    asked, finds = parts("bash", command, {})
    return _add(seen, asked + [(("find", f.casefold()), 0, 0, 0, 0) for f in finds])


# ---- what a look showed ------------------------------------------------------------------------------------------------------------
_TOP = re.compile(r"(?m)^(?:Chunk ID|Wall time|Total output lines|Original token count|Process exited with code|Output:|\[exit \d+\]|"
                  r"\(no output\))[^\n]*\n?")
_NOISE = re.compile(r"\b0x[0-9a-f]+\b|(?m:^[0-9a-f]{6,8}:? (?:[0-9a-f]{2,4} ){4,}[^\n]*$)", re.I)   # an object's address, a dump of bytes
_JUNK = re.compile(r"[\x00-\x08\x0e-\x1f\ufffd]")
_WORD = re.compile(r"\w+")
MOST = 400_000                                  # word groups kept in a turn


def shown(out: str) -> list:
    """The words of an answer, without what a tool or meshpool puts around it, times and addresses."""
    t = re.split(r"(?m)^\[meshpool\] ", str(out or ""))[0]
    t = _TOP.sub("", t)
    if len(_JUNK.findall(t)) * 10 > len(t):          # the bytes of a file that is no text show nothing
        return []
    return _WORD.findall(RP._TIMES.sub(" ", _NOISE.sub(" ", t)).casefold())


def nothing_found(name: str, words: str, out: str) -> bool:
    """A search that ran and found nothing: that is an answer, and grep says it with exit code 1."""
    return name in _SHELLS and bool(_FIND.search(words)) and bool(_ONE.search(str(out)[:200])) and shown(out) in ([], ["0"])


_ONE = re.compile(r"\[exit 1\]|exited with code 1\b")
_DIFF = re.compile(r"(?:^|[\s;&|(])(?:diff|cmp|comm)\s")


def answered(name: str, words: str, out: str) -> bool:
    """Exit code 1 as an answer, not as a failure: a search that found nothing, two files that differ."""
    return nothing_found(name, words, out) or (
        name in _SHELLS and bool(_DIFF.search(words)) and bool(_ONE.search(str(out)[:200])) and bool(shown(out)))


def brings(st: dict, name: str, words: str, args: dict, out: str, failed: bool, made: list) -> int:
    """What one look adds to what this turn has seen of a file: -1 new ground, 1 none, 0 a new question that the seen text
    answers (a figure looked up again for another reason, a word that is not in the contract)."""
    asked, finds = parts(name, words, args)
    seen, known = st.setdefault("parts", {}), st.setdefault("finds", [])
    new_find = False
    for f in (re.sub(r"\W+", " ", x).strip().casefold() for x in finds):
        if f and not any(f in k or k in f for k in known):
            known.append(f)
            new_find = True
    if failed:
        return 0 if new_find and nothing_found(name, words, out) else 1
    w = shown(out)
    text = {hash(tuple(w[i:i + 3])) for i in range(max(1, len(w) - 2))} if w else set()
    old = st.setdefault("text", set())
    fresh = text - old
    if len(old) < MOST:
        old |= fresh
    new_part = _add(seen, asked)
    # one cell of a sheet that was read as a whole: a figure checked once more is a question, the first time
    one_cell = not new_part and _add(st.setdefault("cells", {}), [p for p in asked if p[0][0] == "cells" and p[1:3] == (p[1],) * 2 and p[3] == p[4]])
    files = st.setdefault("made", set())
    new_file = bool(set(made) - files)
    files.update(made)
    if new_part or new_file or len(fresh) >= 40 or len(fresh) >= 8 and 3 * len(fresh) >= len(text):
        return -1
    return 0 if new_find or one_cell else 1


_OTHER = re.compile(r"[\w./~$-]+\.(?:png|jpe?g|svg|csv|tsv|txt|md|json|html?|parquet)\b", re.I)


def made_files(root, words: str, since: float) -> list:
    """What the files a command names and that were written in this turn hold: a chart, a page as a picture, a table taken out."""
    out = []
    for p in set(_OTHER.findall(words)):
        full = os.path.join(str(root), os.path.expandvars(os.path.expanduser(p)))
        try:
            if os.path.isfile(full) and os.stat(full).st_mtime >= since - 1:
                with open(full, "rb") as f:
                    out.append(hashlib.md5(f.read(1_000_000)).hexdigest())
        except (OSError, ValueError):
            continue
    return out


_SCRIPT = re.compile(r"([\w.-]+\.(?:py|sh|js|mjs|ps1|r|rb))\b", re.I)


def scripts(text: str) -> set:
    """The names of the scripts a text names."""
    return {m.lower() for m in _SCRIPT.findall(str(text))}
