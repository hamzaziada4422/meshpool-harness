"""Whether a step looks at an Office or PDF file in a way it has looked before: the facts behind the guard against looking at
one file again and again (agent_guards._same_file_looks).

One rule: a look counts only when the same question was asked before in this turn and its answer shows nothing the turn has not
seen. The question is the whole command, without the few things that only change how its answer looks (`| head -40`, a dpi, a
comment, a number printed beside it): ask(). So `head -c 5 deck.pptx` and `head -c 6 deck.pptx` are one question, and any other
difference, a page, a name in a variable, a rate, makes a new one, which never counts, whatever it answers. The one thing that
counts beside it is a look that fails, with nothing new in what it says.

Twice this guard guessed from the text of a command which part of a file it is about, and twice it stopped honest work written
in a way it didn't know. What a new question can't tell (forty invoices that are all paid, forty words that are not in the
report) ends elsewhere and later: repeats.note_run, after many equal answers in a row."""
from __future__ import annotations

import ast
import bisect
import hashlib
import itertools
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
_LONG = 8000                                    # characters: a longer command is a question of its own, as it stands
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


# ---- the question ------------------------------------------------------------------------------------------------------------
_HERE = re.compile(r"(?s)<<-?\s*(['\"]?)(\w+)\1[^\n]*\n(.*?)\n\s*\2(?=\s|$)")
_DASH_C = re.compile(r"(?s)\bpython[\d.]*\s+-c\s+(?:\"((?:\\.|[^\"\\])*)\"|'([^']*)')")
_PICTURE = re.compile(r"(?i)\.(?:png|jpe?g|webp|tiff?|bmp|gif)$")
_END = r"(?=\s*(?:;|&&|\|\||\n|$))"
_LOOKS_ONLY = [(re.compile(p, re.M), to) for p, to in (
    (r"(?:^|(?<=\s))#[^'\"\n]*$", ""),                                                             # a comment
    (r"(?:^|(?<=[;&\n]))\s*echo\s+(?:\"[^\"$`\n]*\"|'[^'\n]*'|[\w .,:-]*)" + _END, " "),              # said beside it. `echo x | f` asks
    (r"\|\s*(?:head|tail|more|less|fold)\b[^|;&\n]*" + _END, " "),                                    # how much of the answer is shown: the last step
    (r"\|\s*sed\s+-n\s+['\"]?1,\d+p['\"]?" + _END, " "),
    (r"((?:^|[;&\n(])\s*(?:head|tail|more|less))\s+(?:-\w+\s*\d+|-\d+|\+\d+)(?=[^|;&\n]*(?:[;&\n]|$))", r"\1"),
    (r"(\bpdfto(?:ppm|cairo)\b[^|;&\n]*?)\s-(?:r|rx|ry|scale-to(?:-[xy])?)\s*\d+", r"\1"),                 # a sharper picture of the same page
    (r"(\bpdfto(?:ppm|cairo)\b[^|;&\n]*\.pdf['\"]?)\s+[^\s|;&]+", r"\1"))]                              # ... and what it is called


class _Pruned(ast.NodeTransformer):
    """The code without a number printed beside the answer, `print(t[:900])`, `print(d.head(12))` and the size of a picture."""

    def _printed(self, n):
        if isinstance(n, ast.JoinedStr):
            return ast.Tuple([self._printed(x.value) for x in n.values if isinstance(x, ast.FormattedValue)], ast.Load())
        if isinstance(n, ast.Subscript) and isinstance(n.slice, ast.Slice) and n.slice.lower is None and isinstance(n.slice.upper, ast.Constant):
            return self.visit(n.value)
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr in ("head", "read") and all(isinstance(x, ast.Constant) for x in n.args):
            return self.visit(n.func.value)
        return self.visit(n)

    def visit_Call(self, n):
        name = n.func.attr if isinstance(n.func, ast.Attribute) else getattr(n.func, "id", "")
        if name in ("print", "pprint", "display"):
            return ast.Call(n.func, [self._printed(x) for x in n.args if not isinstance(x, ast.Constant)], [])
        n = self.generic_visit(n)
        n.keywords = [k for k in n.keywords if k.arg not in ("dpi", "zoom", "scale", "resolution")]
        if name == "Matrix":
            n.args = []
        if name.startswith(("save", "imwrite")):
            n.args = [x for x in n.args if not (isinstance(x, ast.Constant) and _PICTURE.search(str(x.value)))]
        return n


def _python(src: str) -> str:
    """The code in one way of writing it, "" when it is no Python."""
    try:
        return ast.dump(_Pruned().visit(ast.parse(src)))
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return ""


def ask(name: str, words: str, args: dict | None = None) -> str:
    """What a call asks: the same text for two calls that differ only in how their answer looks."""
    if name not in SHELLS:
        return name + json.dumps(args or {}, sort_keys=True, ensure_ascii=False, default=str)
    if len(words) > _LONG:
        return hashlib.md5(words.encode("utf-8", "replace")).hexdigest()
    code = []

    def py(src, whole):
        got = _python(src)
        code.append(got)
        return " " if got else whole
    t = plain(words)
    t = _HERE.sub(lambda m: py(m[3], m[0]), t)
    t = _DASH_C.sub(lambda m: py(re.sub(r'\\(["\\$`])', r"\1", m[1]) if m[1] is not None else m[2], m[0]), t)
    if not any(code) and re.match(r"\s*(?:from|import)\s", t):
        t = py(t, t)
    for rx, to in _LOOKS_ONLY:
        t = rx.sub(to, t)
    return "\n".join([" ".join(t.casefold().split()).strip(" ;&"), *filter(None, code)])


_SAVE = re.compile(r"\.save\w*\(\s*(?:f?(?:\"([^\"\n]*)\"|'([^'\n]*)')|([^)\n]*))")


def only_draws(words: str) -> bool:
    """All it saves are pictures of a page: that is a look at the file, not work on it."""
    said = [a or b or c for a, b, c in _SAVE.findall(words[:_LONG * 4])]
    return bool(said) and all(_PICTURE.search(re.split(r"['\"]?\s*(?:,|$)", x)[0]) for x in said) and not re.search(r"to_excel\(|\.write_bytes\(|--convert-to", words)


# ---- the answer --------------------------------------------------------------------------------------------------------------
_TOP = re.compile(r"(?m)^(?:Chunk ID|Wall time|Total output lines|Original token count|Process exited with code|Output:|\[exit \d+\]|"
                  r"\(no output\)|\[\.\.\. the line above repeated \d+ more times\])[^\n]*\n?")
_NOISE = re.compile(r"\b0x[0-9a-f]+\b|(?m:^[0-9a-f]{6,8}:? (?:[0-9a-f]{2,4} ){4,}[^\n]*$)", re.I)   # an object's address, a dump of bytes
_JUNK = re.compile(r"[\x00-\x08\x0e-\x1f\ufffd]")
_WORD = re.compile(r"\w+")
_NOTHING = {"none", "null", "nan", "nat", "na", "false", "0", "no", "not", "nothing", "found", "match", "matches", "empty", "missing", "result", "results",
            "aucun", "rien", "لا", "يوجد", "شيء", "غير", "موجود"}


def bare(out: str) -> str:
    """An answer without what a tool or meshpool puts around it."""
    return _TOP.sub("", str(out or "")[:_READ].split("\n[meshpool] ")[0])


def shown(out: str) -> list:
    """The words of an answer, without times and addresses. The bytes of a file that is no text show nothing."""
    t = bare(out)
    if len(_JUNK.findall(t)) * 10 > len(t):
        return []
    return _WORD.findall(RP._TIMES.sub(" ", _NOISE.sub(" ", t)).casefold())


def news(seen: set, words: str, out: str, last: str = "") -> bool:
    """The answer shows something this turn has not seen. What the command says itself and gets printed again is not part of it,
    nor are a few words more of the last answer to the same question (`head -c 9`, then `head -c 10`)."""
    w = shown(out)
    own = set(_WORD.findall(plain(words[:_LONG]).casefold()))
    w = [x for x in w if x not in own] or w
    now = {hash(tuple(w[i:i + 3])) for i in range(max(1, len(w) - 2))} if w else set()
    fresh = now - seen
    seen |= now
    t = bare(out)[:_LONG].strip()
    if last and re.sub(r"\d+", "#", t) == re.sub(r"\d+", "#", last):
        return False                                         # the same question, and only a number is another one: a clock, a process
    longer = bool(last) and (t.startswith(last) or last.startswith(t))
    return len(fresh) >= 40 or 3 * len(fresh) >= len(now) > 0 and not (longer and len(fresh) < 5)


# makes files and says nothing: a page as a picture, a table taken out. Its silence is no answer
_MAKES = re.compile(r"\b(?:pdftoppm|pdftocairo|pdfimages|convert|magick|soffice|cp|mv|mkdir|touch|zip|tar)\b|\.save\w*\(|\.to_\w+\(|(?<![\d&>])>(?!&|\s*/dev/null)")


def nothing(words: str, out: str) -> bool:
    """The answer says that there is nothing: none, [], False, 0, no word at all, or only the numbers of the rows it looked at."""
    w = set(shown(out))
    if not w:
        return bool(re.search(r"\S", bare(out))) or not _MAKES.search(words)
    left = w - _NOTHING
    if left and len(left) < len(w):
        at = [int(x) for x in re.findall(r"\d{1,7}", words[:_LONG])]
        spans = sorted((a, b) for a, b in zip(at, at[1:]) if a <= b <= a + 1000)
        ends = list(itertools.accumulate((b for _, b in spans), max))
        left = {x for x in left if not (x.isdecimal() and (i := bisect.bisect_right(spans, (int(x), 10 ** 9))) and int(x) <= ends[i - 1])}
    return not left


_FIND = re.compile(r"\b(?:[efz]?grep|pdfgrep|rg|findstr|Select-String)\b", re.I)
_ONE = re.compile(r"\[exit 1\]|exited with code 1\b")
_DIFF = re.compile(r"(?:^|[\s;&|(])(?:diff|cmp|comm)\s")


def answered(name: str, words: str, out: str) -> bool:
    """Exit code 1 as an answer, not as a failure: a search that found nothing, two files that differ."""
    if name not in SHELLS or not _ONE.search(str(out)[:200]):
        return False
    w = shown(out)
    return bool(_FIND.search(words)) and w in ([], ["0"]) or bool(_DIFF.search(words)) and bool(w)


def failed(name: str, words: str, out: str) -> bool:
    """The look did not come off: a locked file, a PDF called .xlsx."""
    return bool(re.match(r"\s*(?:\[exit [1-9]|ERROR\b)", str(out)[:200])) and not answered(name, words, out)


_SCRIPT = re.compile(r"(?<![\w.~/\\-])([\w.~/\\-]*[\w-]\.(?:py|sh|js|mjs|ps1|r|rb))\b", re.I)


def reads(root, words: str) -> bool:
    """The command reads a file of the folder, by its name or with a script that names one."""
    if RP.looks_at_file(root, words):
        return True
    for name in list(dict.fromkeys(_SCRIPT.findall(words[:_LONG])))[:3]:
        try:
            with open(os.path.join(str(root), os.path.expanduser(name)), encoding="utf-8", errors="replace") as f:
                if RP.looks_at_file(root, f.read(20_000)):
                    return True
        except (OSError, ValueError):
            continue
    return False
