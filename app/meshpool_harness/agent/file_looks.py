"""Which file a step looks at, and whether it shows anything the model has not seen in this turn: the facts behind the guard
against looking at one file again and again (agent_guards._same_file_looks).

Counting looks alone goes wrong both ways. By the text of the command, `head -c 5 deck.pptx` and `head -c 6 deck.pptx` were two
files and 120 looks went by; by the name of the file alone, a model that reads an annual report one page at a time is
stopped at page 15. So a look counts only when it brings nothing new: no page, slide, sheet, range or text that was not seen before, and no new
question. What each customer owes is forty questions with one figure for an answer; the same question with a longer `head`, a
number printed beside the answer or a comment is the same question (question())."""
from __future__ import annotations

import ast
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
_NAMES = 40                                     # files named in one command: more is a list, or work on a whole folder
_LONG = 60_000                                  # characters of a command that are read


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
    out, by, near_ones = set(), None, 0
    t = _LIST.sub(" ", plain(str(text)[:_LONG]))
    for m in ENDS.finditer(t):
        if len(out) >= _NAMES:
            break
        line = t[max(0, m.end() - 260):m.end()].rsplit("\n", 1)[-1]
        low, end = line.casefold(), m.group(0).lower()
        whole = next((low[i:] for i in range(len(low)) if low[i:] in files and not low[:i][-1:].isalnum()), "")
        if whole:                                  # a file that is there: the longest name that ends here
            out.add(whole)
            continue
        name = (_in_quotes(line) or _word(line)).casefold()
        loose = re.sub(r"\$?\{[^}]*\}|\$\w+|%s", "*", name)
        loose = "*" + end if loose == end else loose
        if re.search(r"[*?]", loose):              # a pattern, a variable, `name.endswith('.pptx')`: the files it can mean
            out |= set(fnmatch.filter(files, loose)) or ({loose} if end in KINDS else set())
            continue
        if end not in KINDS:
            continue
        if by is None:                             # the files by the numbers in their names, once
            by = {}
            for f in files:
                by.setdefault(tuple(re.findall(r"\d+", f)), []).append(f)
        alike = [f for f in by.get(tuple(re.findall(r"\d+", name)), ()) if abs(len(f) - len(name)) <= 4] if near_ones < 8 and name not in out else []
        near_ones += bool(alike)
        near = difflib.get_close_matches(name, alike[:400], 1, 0.88)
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
_NR = re.compile(r"\bF?NR\s*(?:==|>=?)\s*(\d+)(?:\s*&&\s*F?NR\s*<=?\s*(\d+))?|\bF?NR\s*<=?\s*(\d+)")                    # the lines awk picks
_XML = re.compile(r"\b(slide|notesSlide|sheet|chart|page|header|footer|drawing|media/image)(\d+)\.\w{3,4}\b", re.I)            # a part by its name in the file
_CROP = re.compile(r"(?:^|\s)-([xyWH])\s*(\d+)")                                                                   # a piece of a page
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
    out += [(("line",), int(m[1] or 1), int(m[2] or m[3] or m[1]), 0, 0) for m in _NR.finditer(t)]
    out += [(("xml", m[1].lower()), int(m[2]), int(m[2]), 0, 0) for m in _XML.finditer(t)]
    piece = {m[1]: int(m[2]) for m in _CROP.finditer(t)}
    if len(piece) == 4 and piece["W"] and piece["H"]:
        where = tuple(x[1:3] for x in out if x[0][0] == "page")
        out.append((("piece", where), piece["y"], piece["y"] + piece["H"] - 1, piece["x"], piece["x"] + piece["W"] - 1))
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


def new_part(seen: dict, command: str, args: list | tuple = ()) -> bool:
    """The command names a page, slide, row or cell, or asks for a word, a value or with an argument, that none before it did."""
    asked, finds = parts("bash", command, {})
    _, values = question(command)
    return _add(seen, asked + [(("find", *x) if isinstance(x, tuple) else ("find", x.casefold()), 0, 0, 0, 0) for x in [*finds, *values, *args]])


# ---- the question behind a command -----------------------------------------------------------------------------------------------------
_HERE = re.compile(r"(?s)<<-?\s*(['\"]?)(\w+)\1[^\n]*\n(.*?)\n\s*\2(?=\s|$)")
_DASH_C = re.compile(r"(?s)\bpython[\d.]*\s+-c\s+(?:\"((?:\\.|[^\"\\])*)\"|'([^']*)')")
_RUNS_PY = re.compile(r"\bpython[\d.]*(?:\s+-)?[^\n|;]*$")
# how much of an answer is shown, and how: `head -40`, `cut -c1-80`, `sed -n 1,12p`, -layout, a dpi, an echo beside it, a comment
_DISPLAY = re.compile(r"\b(?:head|tail|more|less|fold|cut|column|nl)\b(?:\s+[-+]\S+|\s+\d+)*|\bsed\s+-n\s+[\"']?\d+(?:,\d+)?p[\"']?|\becho\b[^|;&\n]*|"
                      r"\bF?NR\s*[<>=]+\s*\d+|\d?>&?\s*\S+|(?:^|(?<=\s))-{1,2}[\w-]+(?:=\S+)?(?:\s*\d+)?|(?m:(?:^|(?<=\s))#.*$)|(?<![\w./*-])[\w./*-]+\.(?:png|jpe?g|txt|csv|md|json|html?)\b")
_EQUALS = re.compile(r"(?:==?|!=|~|\blike\b|\bin\s*\()\s*(?:\\?[\"']([^\"'\n\\]{1,80})\\?[\"']|(-?\d[\d.,]*))", re.I)
_PATTERN = re.compile(r"\b(?:g?awk|mawk|perl|sed|jq)\b[^\n'\"]*(?:'([^']*)'|\"([^\"]*)\")")
_SLASHES = re.compile(r"(?<![\w<])/((?:\\.|[^/\n\\]){2,80})/")
_SHOWS = {"print", "pprint", "display"}
_SIZES = {"read", "head", "tail", "sleep", "round", "ljust", "rjust", "center", "zfill", "set_option", "to_string", "option_context"}


class _Pruned(ast.NodeTransformer):
    """The code without what only changes how its answer looks: a number printed beside it, `t[:900]`, `.head(12)`, round(x, 2)."""

    def __init__(self):
        self.values, self.used = [], set()

    def _beside(self, n):
        if isinstance(n, ast.Constant):
            return ast.Constant(0)
        if isinstance(n, ast.Name) or isinstance(n, ast.Subscript) and "argv" in ast.dump(n.value):       # printed as it is, or an argument
            return ast.Name("argv_shown" if isinstance(n, ast.Subscript) else "@" + n.id)
        if isinstance(n, (ast.Tuple, ast.List)):
            return ast.Tuple([self._beside(x) for x in n.elts])
        if isinstance(n, ast.BinOp):
            return ast.Tuple([self._beside(n.left), self._beside(n.right)])
        if isinstance(n, ast.JoinedStr):
            return ast.Tuple([self._beside(x.value) for x in n.values if isinstance(x, ast.FormattedValue)])
        return self.visit(n)

    def visit_Call(self, n):
        name = n.func.attr if isinstance(n.func, ast.Attribute) else getattr(n.func, "id", "")
        if name in _SHOWS:
            return ast.Call(ast.Name(name), [self._beside(x) for x in n.args if not isinstance(x, ast.Constant)], [])
        args = [x for x in n.args if not (name in _SIZES and isinstance(x, ast.Constant))]
        for x in args:
            if isinstance(x, ast.Constant) and isinstance(x.value, str):
                self._value(x)
        kws = [k for k in n.keywords if not (isinstance(k.value, ast.Constant) and not isinstance(k.value.value, str))]
        return ast.Call(self.visit(n.func), [self.visit(x) for x in args], [ast.keyword(k.arg, self.visit(k.value)) for k in kws])

    def visit_Subscript(self, n):
        if isinstance(n.slice, ast.Slice):           # which part: parts() reads that
            return self.visit(n.value)
        return ast.Subscript(self.visit(n.value), self.visit(n.slice))

    def visit_Compare(self, n):
        for x in (n.left, *n.comparators):
            self._value(x)
        return self.generic_visit(n)

    def visit_Name(self, n):
        self.used.add(n.id)
        return n

    def visit_Constant(self, n):
        return ast.Constant("") if isinstance(n.value, str) and ENDS.search(n.value) else n

    def _value(self, x):
        if isinstance(x, (ast.Tuple, ast.List, ast.Set)):
            for y in x.elts:
                self._value(y)
        elif isinstance(x, ast.UnaryOp):
            self._value(x.operand)
        elif isinstance(x, ast.Constant) and x.value not in (None, True, False, 0, 1, "") and not (isinstance(x.value, str) and ENDS.search(x.value)):
            self.values.append(str(x.value))


def _python(src: str) -> tuple | None:
    """(the code as one text without what changes only the look of its answer, the values it asks about), None when it is no Python."""
    try:
        tree = ast.parse(src)
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return None
    w, body = _Pruned(), []
    try:
        for n in tree.body:
            if not (isinstance(n, ast.Expr) and isinstance(n.value, ast.Constant)):
                body.append((n, w.visit(n) if not isinstance(n, ast.Assign) else n))
        keep = []
        for _ in range(3):                           # `customer = 'Nile Foods'` asks when the code uses it, not when it only prints it
            for n, _new in body:
                if isinstance(n, ast.Assign) and n not in keep and any(isinstance(x, ast.Name) and x.id in w.used for t in n.targets for x in ast.walk(t)):
                    keep.append(n)
                    w._value(n.value)
                    w.visit(n.value)
        out = [ast.dump(new) for n, new in body if not isinstance(n, ast.Assign)]
        out += [ast.dump(_Pruned().visit(n.value)) for n in keep]
    except (RecursionError, AttributeError, TypeError, ValueError):
        return None
    return "\n".join(out), w.values


def question(words: str) -> tuple:
    """(what a command asks, in one text that stays the same when only the look of the answer changes, the values it asks
    about). Two customers are two questions, and so are the largest shape and the smallest; `head -40` and `head -41` are one."""
    t = plain(str(words)[:_LONG])
    asks, values = [], []

    def code(src, m):
        got = _python(src)
        if got is None:
            return m.group(0)
        asks.append(got[0])
        values.extend(got[1])
        return " "
    t = _HERE.sub(lambda m: code(m[3], m) if _RUNS_PY.search(t[:m.start()]) or not t[:m.start()].strip() else m.group(0), t)
    t = _DASH_C.sub(lambda m: code(re.sub(r'\\(["\\$`])', r"\1", m[1]) if m[1] is not None else m[2], m), t)
    if not asks and re.match(r"\s*(?:from|import)\s", t):
        got = _python(t)
        if got:
            return got
    rest = ENDS.sub(" ", _DISPLAY.sub(" ", t))
    for m in _PATTERN.finditer(t):
        values += _SLASHES.findall(m[1] or m[2] or "")
    values += [a or b for a, b in _EQUALS.findall(rest)]
    return "\n".join([" ".join(rest.split()), *asks]), values


_RUN = re.compile(r"(?m)(?:^|(?<=[\s;&|(]))((?:[/\\]|[\w.~-]+[\\/])*[\w.-]+\.(?:py|sh|js|mjs|ps1|r|rb))\b[\"']?((?:[ \t]+(?:\"[^\"\n]*\"|'[^'\n]*'|[^\s|;&<>()\"']+))*)", re.I)
_USES = re.compile(r"\$\{?[1-9@*]|\bargv\b|\bARGV\b|commandArgs|\$args\b|\bparam\(")


def _source(root, name: str) -> str:
    try:
        with open(os.path.join(str(root), os.path.expanduser(name)), encoding="utf-8", errors="replace") as f:
            return f.read(_LONG)
    except (OSError, ValueError):
        return ""


def script_args(root, words: str) -> tuple:
    """([(script, its arguments)], the text of those scripts). `python3 total.py 'Nile Foods'` and `python3 total.py 'Delta Steel'` ask
    two things. Arguments a script only prints, or never reads, are left out."""
    out, text = [], ""
    for m in _RUN.finditer(_HERE.sub("\n", plain(str(words)[:_LONG]))):
        args = tuple(a.strip("\"'") for a in re.findall(r"\"[^\"\n]*\"|'[^'\n]*'|\S+", m[2] or "") if not ENDS.search(a))
        if not args:
            continue
        src = _source(root, m[1])
        got = _python(src) if src and m[1].lower().endswith(".py") else None
        if src and not _USES.search(got[0] if got else src) and "argparse" not in src:
            continue
        out.append((m[1].lower(), *args))
        text += src
    return out, text


# ---- what a look showed ------------------------------------------------------------------------------------------------------------
_TOP = re.compile(r"(?m)^(?:Chunk ID|Wall time|Total output lines|Original token count|Process exited with code|Output:|\[exit \d+\]|"
                  r"\(no output\)|\[\.\.\. the line above repeated \d+ more times\])[^\n]*\n?")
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


_NOTHING = {"none", "null", "nan", "nat", "na", "n", "a", "false", "0", "no", "not", "nothing", "found", "match", "matches", "empty", "missing", "result", "results",
            "aucun", "rien", "لا", "يوجد", "شيء", "غير", "موجود"}
# makes files and says nothing: a page as a picture, a table taken out
_MAKES = re.compile(r"\b(?:pdftoppm|pdftocairo|pdfimages|convert|magick|soffice)\b|\.save\w*\(|\.to_\w+\(")


def showed(words: str, out: str, asked: list | tuple = ()) -> bool:
    """The answer holds something: not the empty rows below a sheet (None, None, None, also with their numbers), not the lines after a
    file's end, not "none". asked: the parts the call named."""
    w = shown(out)
    if not w:
        return bool(_MAKES.search(words))
    rows = [x[1:3] for x in asked if 0 < x[1] and x[2] < FAR]
    said = set(w) - _NOTHING
    if {"none", "nan", "null"} & set(w):
        said = {x for x in said if not (x.isdecimal() and any(a <= int(x) <= b for a, b in rows))}
    return bool(said)


class Look:
    """One call and its answer, read once for all the files it names."""

    def __init__(self, name: str, words: str, args: dict, out: str, failed: bool, made: list, given: list | tuple = (), at: str = ""):
        self.at, self.failed, self.made = at, failed, set(made)
        self.parts, finds = parts(name, words[:_LONG], args)
        if name in _SHELLS:
            self.asks, values = question(words)
            self.empty = not showed(words, out, self.parts)
        else:
            self.asks, values = json.dumps({k: v for k, v in args.items() if k not in _END_KEY}, sort_keys=True, ensure_ascii=False, default=str), []
            self.empty = not showed("", out, self.parts)
        self.asks = (self.asks, tuple(given))
        self.values = {v for v in (re.sub(r"\W+", " ", str(x)).strip().casefold() for x in [*finds, *values]) if v} | set(given)
        self.none = failed and nothing_found(name, words, out)
        w = shown(out)
        own = set(_WORD.findall(plain(words[:_LONG]).casefold()))
        self.says = tuple(x for x in w if x not in own) or tuple(w)      # without what the command itself says, printed again
        self.text, self.short = _threes(w), _threes(self.says)


def _threes(w) -> set:
    return {hash(tuple(w[i:i + 3])) for i in range(max(1, len(w) - 2))} if w else set()


VERDICT = 6                                     # words: "ok", "3 differences"; the same longer answer is the same passage
SEEN_AGAIN = 4                                  # so often an answer may be read once more after it was taken out of the chat


def brings(st: dict, look: Look) -> float:
    """What one look adds to what this turn has seen of a file: -1 new ground, 1 none, 0 a new question that the seen text
    answers (a figure looked up again for another reason, a word that is not in the contract), a part between for a new part
    with nothing in it, so that a model that reads on below the last row ends."""
    d = _brings(st, look)
    st.setdefault("log", []).append(look)
    times = st.setdefault("times", {})
    times[look.says] = times.get(look.says, 0) + 1
    return d


def _brings(st: dict, x: Look) -> float:
    known = st.setdefault("values", set())
    new_value = bool(x.values - known)
    known |= x.values
    asks = st.setdefault("asks", set())
    new_question = x.asks not in asks
    asks.add(x.asks)
    if x.failed:
        return 0 if new_value and x.none else 1
    old, answers = st.setdefault("text", set()), st.setdefault("answers", set())
    fresh, short = x.text - old, x.short - old
    said_before = x.says in answers
    if len(old) < MOST:
        old |= x.text | x.short
        answers.add(x.says)
    new_part = _add(st.setdefault("parts", {}), x.parts)
    # one cell of a sheet that was read as a whole: a figure checked once more is a question, the first time
    one_cell = not new_part and _add(st.setdefault("cells", {}), [p for p in x.parts if p[0][0] == "cells" and p[1:3] == (p[1],) * 2 and p[3] == p[4]])
    files = st.setdefault("made", set())
    new_file = bool(x.made - files)
    files |= x.made
    if new_file or not x.empty and (new_part or len(fresh) >= 40 or len(fresh) >= 8 and 3 * len(fresh) >= len(x.text)):
        return -1
    if x.empty:
        return 0 if new_value else 0.4 if new_part else 1
    if new_question and not said_before and 3 * len(short) >= len(x.short) > 0:      # one figure is an answer too
        return -1
    if new_value:
        return 0 if not said_before or len(x.says) <= VERDICT else 0.1 if any(isinstance(v, tuple) for v in x.values) else 0.5
    return 0 if one_cell else 1


def forget(st: dict, there: set) -> None:
    """Leave out what this turn saw of a file and the model can no longer see: meshpool shortened those answers itself, so
    they may be read again (not for ever: SEEN_AGAIN). there: the calls whose answers still stand in the chat as they were."""
    log = [x for x in st.get("log", ()) if not x.at or x.at in there or st["times"].get(x.says, 0) >= SEEN_AGAIN]
    if len(log) < len(st.get("log", ())):
        times = st["times"]
        st.clear()
        for x in log:
            _brings(st, x)
        st["log"], st["times"] = log, times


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


_SCRIPT = re.compile(r"((?<![\w.-])[\w.-]+\.(?:py|sh|js|mjs|ps1|r|rb))\b", re.I)


def scripts(text: str) -> set:
    """The names of the scripts a text names."""
    return {m.lower() for m in _SCRIPT.findall(str(text))}
