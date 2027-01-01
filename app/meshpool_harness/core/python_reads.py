"""A Python step that only reads a file: which names in `python -c "..."`, `python - <<'PY'` or `cat > make.py <<'PY'` can it write?

`pd.read_excel("Budget 2027.xlsx").to_excel("out.xlsx")` leaves the workbook that is open in Office alone. Used by
permrules.open_office_write, only to take a question back. What isn't understood (a target that isn't spelled out, another program
started, code that doesn't parse) is never "only reads"."""
from __future__ import annotations

import ast
import re

from meshpool_harness.core import permrules as PR

_PYTHON = re.compile(r"(?:python|pypy|py)[\d.]*w?", re.I)
_HEREDOC = re.compile(r"(?<!<)<<(?!<)-?[ \t]*(['\"]?)([\w.-]+)\1([^\n]*)\n(.*?\n)??[ \t]*\2[ \t]*(?=\n|$)", re.S)
_TO_SCRIPT = re.compile(r"(?:>|\btee\b)[^\n;|&]*\.py\b")
_READS = re.compile(r"read_\w+|load_workbook|Document|Presentation|ExcelFile|print|exists|isfile|getsize|getmtime|stat")
_BY_MODE = {"open", "ZipFile"}                                                        # they read, unless the mode says otherwise
_SAVES = {"save", "to_excel", "save_as", "SaveAs", "savefig", "ExcelWriter"}
_COPIES = {"copy", "copy2", "copyfile", "move", "rename", "renames", "replace", "link", "symlink"}
_SAME = {"Path", "PurePath", "join", "str", "fspath", "abspath", "realpath", "normpath", "expanduser", "resolve", "absolute", "basename"}
_LOOKS = {"exists", "is_file", "stat", "read_bytes"}                                 # of a Path
_PART = {"name", "stem", "suffix", "parent", "resolve", "absolute", "expanduser"}    # still the same file's name
_ELSEWHERE = {"exec", "eval", "__import__", "importlib", "runpy", "subprocess", "system", "popen", "Popen", "win32com", "xlwings", "uno", "chdir"}


def _last(f) -> str:
    return f.attr if isinstance(f, ast.Attribute) else f.id if isinstance(f, ast.Name) else ""


def _text(x) -> bool:
    return isinstance(x, ast.Constant) and isinstance(x.value, str)


def _mode(c: ast.Call):
    """The mode of open(name, mode) or Path(name).open(mode): a text, or None when it is not spelled out."""
    of_path = isinstance(c.func, ast.Attribute) and bool(c.args) and _text(c.args[0]) and bool(re.fullmatch(r"[rwaxbtU+]{1,4}", c.args[0].value))
    x = next((k.value for k in c.keywords if k.arg == "mode"), None) or (c.args[0] if of_path else c.args[1] if len(c.args) > 1 else ast.Constant("r"))
    return x.value if _text(x) else None


def _reading(c: ast.Call) -> bool:
    return not re.search(r"[wax+]", _mode(c) or "w")


class _Code:
    def __init__(self, code: str):
        self.nodes = list(ast.walk(ast.parse(code)))
        self.up = {child: n for n in self.nodes for child in ast.iter_child_nodes(n)}
        self.own = {n.name for n in self.nodes if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))}
        self.writers = {_last(n.targets[0]) for n in self.nodes if isinstance(n, ast.Assign) and self._writer(n.value)} | \
            {_last(n.optional_vars) for n in self.nodes if isinstance(n, ast.withitem) and self._writer(n.context_expr)}

    @staticmethod
    def _writer(x) -> bool:
        return isinstance(x, ast.Call) and _last(x.func) == "ExcelWriter"

    def spelled_out(self) -> bool:
        """Every file it writes is a text in the code, and it starts nothing else."""
        for n in self.nodes:
            said = {a.name.split(".")[0] for a in n.names} | {(getattr(n, "module", "") or "").split(".")[0]} if isinstance(n, (ast.Import, ast.ImportFrom)) \
                else {n.id} if isinstance(n, ast.Name) else {n.attr} if isinstance(n, ast.Attribute) else set()
            if said & _ELSEWHERE or isinstance(n, ast.Call) and not self._target_said(n):
                return False
        return True

    def _target_said(self, c: ast.Call) -> bool:
        name, base = _last(c.func), c.func.value if isinstance(c.func, ast.Attribute) else None
        module = base.id if isinstance(base, ast.Name) else ""
        if name in _SAVES:
            to = c.args[0] if c.args else next((k.value for k in c.keywords if k.arg in ("filename", "excel_writer", "path", "fname")), None)
            return _text(to) or name == "to_excel" and isinstance(to, ast.Name) and to.id in self.writers
        if name in _COPIES and (module in ("shutil", "os") or base is None or name not in ("rename", "replace") and len(c.args) > 1):
            to = c.args[1] if len(c.args) > 1 else next((k.value for k in c.keywords if k.arg == "dst"), None)
            return _text(to) and bool(re.search(r"\.\w+$", to.value))                # into a folder: under a name it does not say
        if name in ("rename", "replace") and len(c.args) == 1 and not c.keywords:    # Path(a).replace(b); a text's has two
            return _text(c.args[0]) or isinstance(c.args[0], ast.Dict)
        if name in ("write_bytes", "write_text") or name == "open" and base is not None and not _reading(c) and len(c.args) < 2:
            return isinstance(base, ast.Call) and _last(base.func) == "Path" and len(base.args) == 1 and _text(base.args[0])
        return name not in _BY_MODE or _reading(c) or bool(c.args) and _text(c.args[0])

    def only_read(self, node, seen=frozenset()) -> bool:
        """What stands here (a name of a file, sys.argv) goes only to calls that read, by itself or through a variable."""
        while True:
            at, node = node, self.up.get(node)
            if isinstance(node, ast.Call) and at is not node.func:
                name = _last(node.func)
                if name in self.own:
                    return False
                if _READS.fullmatch(name) or name in _BY_MODE and _reading(node) or \
                        name in ("copy", "copy2", "copyfile") and node.args[:1] == [at] and len(node.args) > 1:
                    return True
                if name not in _SAME:
                    return False
            elif isinstance(node, ast.Attribute):
                if node.attr in _LOOKS:
                    return True
                if node.attr not in _PART:
                    return False
            elif isinstance(node, (ast.Assign, ast.For, ast.comprehension)):
                to = node.targets[0] if isinstance(node, ast.Assign) and len(node.targets) == 1 else getattr(node, "target", None)
                if not isinstance(to, ast.Name) or at is not (node.value if isinstance(node, ast.Assign) else node.iter):
                    return False
                return to.id in seen or all(self.only_read(n, seen | {to.id}) for n in self.nodes
                                            if isinstance(n, ast.Name) and n.id == to.id and isinstance(n.ctx, ast.Load))
            elif isinstance(node, (ast.Expr, ast.Compare)):
                return True
            elif not isinstance(node, (ast.Call, ast.keyword, ast.List, ast.Tuple, ast.Subscript, ast.JoinedStr, ast.FormattedValue, ast.BinOp)):
                return False


def _left(code: str, args: list) -> list[str] | None:
    """The texts in the code, and the words it is started with, that are not only read. None: it cannot be told."""
    try:
        c = _Code(code)
        if not c.spelled_out():
            return None
        argv = [n for n in c.nodes if isinstance(n, (ast.Attribute, ast.Name)) and _last(n) == "argv"]
        return [n.value for n in c.nodes if _text(n) and not c.only_read(n)] + ([] if argv and all(map(c.only_read, argv)) else args)
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return None


def _said_again(w: list) -> str:
    """Words of a command as a command, its arrows outside the quotes."""
    parts = [re.match(r"(\d?&?>{1,2}\|?|)(.*)", x, re.S) for x in w]
    return " ".join(m[1] + (m[2] if re.fullmatch(r"[\w./:=@%+,&-]*", m[2]) else f'"{m[2]}"') for m in parts)


def _runs_python(w: list) -> int | None:
    """Where the Python of these words stands, when it takes its code from -c or from what it is fed, not from a script."""
    i = next((i for i, x in enumerate(w) if _PYTHON.fullmatch(PR._prog_name(x.lstrip("({!`")))), None)
    return i if i is not None and next((x for x in w[i + 1:] if x in ("-", "-c") or x[:1] not in "-<>"), "-")[:1] == "-" else None


def may_write(cmd: str, deep: int = 4) -> tuple[str, str] | None:
    """(the texts in the Python code of a command that it may write, the rest of the command). None when it runs no Python code,
    or when what that code writes cannot be told."""
    shell, codes, left, plain, at, since = "", [], [], [], 0, 0
    while m := _HEREDOC.search(cmd, at):
        if PR._scan(cmd[since:m.start() + 2])[0][-2:] != "<<":                       # inside quotes
            shell, at = shell + cmd[at:m.start() + 2], m.start() + 2
            continue
        head, body = cmd[at:m.start()], m[4] or ""
        w = PR.words_of((PR._segments(head) or [""])[-1]) or []
        i = _runs_python(w)
        if i is not None or _TO_SCRIPT.search(head.rsplit("\n", 1)[-1] + m[3]):
            if not m[1] and re.search(r"[$`\\]", body):                              # the shell puts something in first
                return None
            codes.append((body, w[i + 1:] if i is not None else []))
        else:
            left.append(body)
        shell, at, since = shell + head + m[3], m.end(), m.end()
    shell += cmd[at:]
    for seg in PR._segments(shell):
        w = PR.words_of(seg)
        if w is None:
            return None
        inner = next((s for i, x in enumerate(w) if (s := PR.inner_script([x.lstrip("({!`$"), *w[i + 1:]]))), None) if deep else None
        sub, i = may_write(inner, deep - 1) if inner else None, _runs_python(w)
        if sub:
            codes.append(("", []))
            left.append(sub[0])
            w = [x for x in w if x != inner]                                         # sh -c '...' _ "Budget 2027.xlsx": its $1
            left.append(_said_again(w) + ",")
            plain += [sub[1], _said_again(w)]
        elif i is not None and "-c" in w[i + 1:-1]:
            k = w.index("-c", i)
            codes.append((w[k + 1], w[k + 2:]))
            plain.append(_said_again(w[:k] + w[k + 2:]))
        else:
            plain.append(seg)
    got = [_left(*c) for c in codes]
    if not codes or None in got:
        return None
    return "\n".join([",", *left, *(f'"{x}",' for g in got for x in g)]), "\n".join(plain)
