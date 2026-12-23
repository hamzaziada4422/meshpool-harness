"""What a Python program does to files, read from its syntax tree: under which name a library was imported (import xlsxwriter
as xw), in which order the arguments stand and how the lines are broken make no difference. Used for the question
"Read a.csv ...?" or "Change budget.csv?" (agent/command_words.py). Only libraries and calls listed here are known to
read; anything else that could write, run or hide something is "not known", never the milder reading."""
from __future__ import annotations

import ast
import functools
import re

_ONLINE = frozenset("requests httpx aiohttp urllib3 socket smtplib ftplib imaplib poplib telnetlib websockets websocket paramiko boto3 "
                    "http.client urllib.request webbrowser httplib2 pycurl".split())
# Libraries whose calls only compute, read, or write in the ways looked for below.
_KNOWN = frozenset(
    "__future__ abc argparse array base64 bisect bz2 calendar codecs collections colorsys contextlib copy csv dataclasses datetime "
    "ast cmath decimal difflib email enum errno fileinput fnmatch fractions functools glob gzip hashlib heapq html io itertools json keyword locale "
    "inspect ipaddress logging lzma math mimetypes numbers operator os pathlib pickle platform pprint random re secrets shutil statistics string struct sys tarfile "
    "stat textwrap time timeit tokenize tomllib traceback types typing unicodedata urllib uuid warnings wave xml zipfile zlib zoneinfo "
    "pandas numpy scipy sklearn statsmodels polars pyarrow duckdb openpyxl xlsxwriter xlrd docx docx2txt pptx pypdf PyPDF2 pdfplumber "
    "pdfminer fitz pymupdf reportlab fpdf xlwt PIL cv2 soundfile matplotlib seaborn plotly altair bs4 lxml yaml toml joblib dateutil pytz tabulate "
    "chardet charset_normalizer markdown jinja2 networkx sympy numpy_financial arabic_reshaper bidi tqdm rich odf requests httpx".split())
_OS_READS = frozenset("path listdir scandir walk stat lstat getcwd getenv environ sep linesep pathsep extsep altsep curdir pardir name access "
                      "cpu_count fspath readlink getpid getlogin PathLike F_OK R_OK error".split())
_SHUTIL_READS = frozenset({"which", "disk_usage", "get_terminal_size"})
_OPENERS = frozenset("open io.open io.FileIO codecs.open gzip.open bz2.open lzma.open tarfile.open wave.open zipfile.ZipFile gzip.GzipFile bz2.BZ2File "
                     "lzma.LZMAFile tarfile.TarFile fileinput.input fileinput.FileInput soundfile.SoundFile".split())
_READ_OPENERS = frozenset("PIL.Image.open fitz.open pymupdf.open pdfplumber.open fitz.Document pymupdf.Document".split())
# made with the path they write to: the file is there once they are closed or saved
_MAKERS = frozenset("xlsxwriter.Workbook xlsxwriter.workbook.Workbook pandas.ExcelWriter reportlab.pdfgen.canvas.Canvas "
                    "reportlab.platypus.SimpleDocTemplate reportlab.platypus.BaseDocTemplate reportlab.platypus.doctemplate.SimpleDocTemplate "
                    "matplotlib.backends.backend_pdf.PdfPages cv2.VideoWriter".split())
_COPY = frozenset({"shutil.copy", "shutil.copy2", "shutil.copyfile"})
_TEXT_BACK = re.compile(r"to_(?:csv|json|html|markdown|xml|string|latex|parquet|orc|yaml)$|write_(?:csv|json|ndjson)$")      # with no file: the text
_NO_FILE = re.compile(r"to_(?:numpy|dict|dicts|list|lists|datetime|timedelta|numeric|records|frame|period|timestamp|series|flat_index|"
                      r"pydatetime|pytimedelta|julian_date|pandas|polars|arrow|array|offset|coo|dense|bytes|rgb|rgba|hex|"
                      r"tuple|tuples|numpy_array|pandas_edgelist|adjacency|dict_of_lists|graph|graph_objs|eng_string|integral|"
                      r"integral_value|struct|physical|uppercase|lowercase|titlecase|image|plotly_json|dummies|datetime64|"
                      r"clipboard)$")
_WRITES = re.compile(r"(?:save|write|export|sink|dump|to_)\w*$|(?:imwrite|imsave|output|tofile|touch|mkdir|replace)$")
_LOSES = frozenset("truncate unlink symlink_to hardlink_to rmdir rename extract extractall chmod memmap".split())      # no one file to name
_ALIASED = re.compile(r"(?:save|savefig|write\w*|to_(?:csv|excel|json|html|parquet|pickle)|unlink|rmdir|touch)$")
_INNER_WRITE = frozenset({"write", "writelines", "writestr", "writerow", "writerows", "writeheader", "write_row", "write_column",
                          "write_string", "write_number", "write_formula", "write_url", "write_blank", "write_boolean", "write_datetime",
                          "write_rich_string", "write_comment", "write_array_formula", "writeframes"})
_TO_KEYS = ("path_or_buf", "path_or_buffer", "path", "buf", "fname", "filename", "file", "fp", "excel_writer", "filepath", "out", "dest",
            "stream", "f", "target", "workbook")
_HIDES = frozenset("exec eval compile __import__ getattr globals locals vars __builtins__ breakpoint".split())
_SQL_WRITES = re.compile(r"\b(?:copy|create|insert|update|delete|drop|alter|export|import|attach|install|load|replace\s+into|truncate|call)\b", re.I)
_DUNDER_OK = frozenset({"__name__", "__version__", "__file__", "__doc__", "__init__", "__len__", "__str__", "__repr__", "__post_init__"})


def _key(call: ast.Call, *names):
    return next((k.value for k in call.keywords if k.arg in names), None)


class _Reader:
    def __init__(self, tree: ast.Module):
        self.nodes = list(ast.walk(tree))
        self.names, self.wrote, self.paths, self.sure = {}, False, [], True
        self.values: dict = {}                      # names bound exactly once, to this expression
        self.handles: set = set()                   # names of open files and what writes into them
        self.later: list = []                       # out.write(x) where `out` is not known: judged once every open is seen
        self.folders = False
        self.classes = {n.name for n in self.nodes if isinstance(n, ast.ClassDef) and not n.bases}
        self.defs = {f.name for n in self.nodes if isinstance(n, ast.ClassDef) and not n.bases for f in n.body
                     if isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef))}
        bound: dict = {}

        def bind(target, value):
            for n in ast.walk(target):
                if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store):
                    bound.setdefault(n.id, []).append(value if n is target else None)
        for n in self.nodes:
            if isinstance(n, ast.Import):
                for a in n.names:
                    self.names[a.asname or a.name.split(".")[0]] = a.name if a.asname else a.name.split(".")[0]
            elif isinstance(n, ast.ImportFrom):
                for a in n.names:
                    self.names[a.asname or a.name] = f"{n.module or ''}.{a.name}"
            elif isinstance(n, ast.Assign):
                for t in n.targets:
                    bind(t, n.value)
            elif isinstance(n, (ast.AnnAssign, ast.NamedExpr)):
                bind(n.target, n.value)
            elif isinstance(n, (ast.AugAssign, ast.For, ast.AsyncFor, ast.comprehension)):
                bind(n.target, None)
                if isinstance(n, ast.AugAssign) and isinstance(n.target, ast.Name):
                    bound.setdefault(n.target.id, []).append(None)
            elif isinstance(n, ast.withitem) and n.optional_vars is not None:
                bind(n.optional_vars, n.context_expr)
            elif isinstance(n, ast.arg):
                bound.setdefault(n.arg, []).append(None)
            elif isinstance(n, (ast.Global, ast.Nonlocal)):
                for x in n.names:
                    bound.setdefault(x, []).append(None)
        self.values = {k: v[0] for k, v in bound.items() if len(v) == 1 and v[0] is not None}
        self.handles = {k for k, v in bound.items() if any(x is not None and self.is_handle(x) for x in v)}
        self.rebound = {k for k in bound if k in self.names}
        self.online = any(f == o or f.startswith(o + ".") for f in self.names.values() for o in _ONLINE) or any(
            isinstance(n, ast.Call) and n.args and self.called(n.func).split(".")[-1].startswith("read_") and
            re.match(r"(?:https?|s3|ftp)://", self.text(n.args[0]) or "") for n in self.nodes)

    def called(self, f) -> str:
        """The full name of what is called: "xlsxwriter.Workbook" for xw.Workbook; ".save" for a method of something else."""
        parts = []
        while isinstance(f, ast.Attribute):
            parts.append(f.attr)
            f = f.value
        if isinstance(f, ast.Name) and (f.id in self.names or not parts):
            return ".".join([self.names.get(f.id, f.id), *reversed(parts)])
        return "." + parts[0] if parts else ""

    def text(self, e, deep: int = 0) -> str | None:
        """The path an expression stands for: "a.csv", Path("out") / "a.csv", a name set once to one; else None."""
        if deep > 8 or e is None:
            return None
        if isinstance(e, ast.Constant):
            return e.value if isinstance(e.value, str) else None
        if isinstance(e, ast.JoinedStr):
            return "".join(v.value for v in e.values) if all(isinstance(v, ast.Constant) for v in e.values) else None
        if isinstance(e, ast.Name):
            return self.text(self.values.get(e.id), deep + 1)
        if isinstance(e, ast.BinOp) and isinstance(e.op, (ast.Div, ast.Add)):
            a, b = self.text(e.left, deep + 1), self.text(e.right, deep + 1)
            if a is None or b is None:
                return None
            return a + b if isinstance(e.op, ast.Add) else b if b.startswith("/") else a.rstrip("/") + "/" + b
        if isinstance(e, ast.Call):
            n = self.called(e.func)
            if n in ("str", "pathlib.Path", "pathlib.PurePath", "os.fspath", "os.path.join", "os.path.abspath") and e.args and not e.keywords:
                got = [self.text(a, deep + 1) for a in e.args]
                return None if None in got else "/".join(x.rstrip("/") if i < len(got) - 1 else x for i, x in enumerate(got))
            if n in _MAKERS:
                return self.text(e.args[0] if e.args else _key(e, *_TO_KEYS), deep + 1)
        return None

    def is_own(self, f: ast.Attribute) -> bool:
        """A method of a class this program defines, called on self or on one it made: judged by what is in the method."""
        e = f.value
        e = self.values.get(e.id, e) if isinstance(e, ast.Name) else e
        return f.attr in self.defs and (isinstance(e, ast.Name) and e.id == "self" or isinstance(e, ast.Call) and
                                        isinstance(e.func, ast.Name) and e.func.id in self.classes)

    def is_path(self, e, deep: int = 0) -> bool:
        if isinstance(e, ast.Name) and deep < 8:
            return e.id in self.values and self.is_path(self.values[e.id], deep + 1)
        if isinstance(e, ast.BinOp) and isinstance(e.op, ast.Div):
            return self.is_path(e.left, deep + 1) or self.is_path(e.right, deep + 1)
        return isinstance(e, ast.Call) and self.called(e.func) == "pathlib.Path"

    def add(self, p: str | None, loose: bool = False) -> None:
        self.wrote = True
        if p and "\n" not in p and not re.search(r"[*?{}]", p) and (loose or re.search(r"\.\w{1,7}$", p)):
            self.paths.append(p)
        else:
            self.sure = False

    def unknown(self) -> None:
        self.wrote, self.sure = True, False

    # ---------- the calls
    def opens(self, c: ast.Call, name: str) -> bool:
        """An open(...) of any library; True when it was one (its writing is noted)."""
        f = c.func
        method = isinstance(f, ast.Attribute) and f.attr == "open" and name not in _OPENERS and name not in _READ_OPENERS
        if not (name in _OPENERS or name in _READ_OPENERS or method):
            return False
        if name in _READ_OPENERS or method and self.is_handle(f.value):      # a member of an archive that is open
            return True
        if any(isinstance(a, ast.Starred) for a in c.args) or any(k.arg is None for k in c.keywords):
            self.unknown()
            return True
        if name in ("fileinput.input", "fileinput.FileInput"):
            v = _key(c, "inplace") or (c.args[1] if len(c.args) > 1 else None)
            if v is not None and not (isinstance(v, ast.Constant) and not v.value):
                what = c.args[0] if c.args else _key(c, "files")
                self.add(self.text(what), loose=True)
            return True
        on_path = method and (self.is_path(f.value) or name.startswith("."))
        file = f.value if on_path else (c.args[0] if c.args else _key(c, "file", "filename", "name"))
        at = 0 if on_path else 1
        mode = _key(c, "mode") or (c.args[at] if len(c.args) > at else None)
        if mode is None:
            if method and not on_path:
                self.unknown()                      # shelve.open, dbm.open, webbrowser.open: not a plain file
            return True
        m = self.text(mode)
        if m is None:
            self.unknown()
        elif re.fullmatch(r"[rwaxbtU+|:gzxc2*]{1,8}", m) and re.search(r"[wax+]", m):
            self.add(self.text(file), loose=True)
        elif on_path and not re.fullmatch(r"[rbtU|:gzx2*]{1,8}", m):
            self.unknown()                          # something.open("a.csv"): whose open it is cannot be told
        return True

    def is_handle(self, e, deep: int = 0) -> bool:
        """An open file, the screen, or a writer made on one (csv.writer(f)): what goes in was judged where it was opened."""
        if deep > 12:
            return False
        if isinstance(e, ast.Name):
            return e.id in self.handles or e.id in self.values and self.is_handle(self.values[e.id], deep + 1)
        if isinstance(e, ast.Attribute):
            return self.called(e) in ("sys.stdout", "sys.stderr", "sys.stdout.buffer", "sys.stderr.buffer") or self.is_handle(e.value, deep + 1)
        if isinstance(e, ast.Call):
            n = self.called(e.func)
            if n in _OPENERS or n in _MAKERS or n in ("io.StringIO", "io.BytesIO", "csv.writer", "csv.DictWriter", "io.TextIOWrapper"):
                return True
            return isinstance(e.func, ast.Attribute) and (e.func.attr == "open" or self.is_handle(e.func.value, deep + 1))
        return False

    def call(self, c: ast.Call) -> None:
        name = self.called(c.func)
        if self.opens(c, name):
            return
        first = c.args[0] if c.args else None
        if name in _COPY:
            self.add(self.text(c.args[1] if len(c.args) > 1 else _key(c, "dst")))
            return
        if name in _MAKERS:
            self.add(self.text(first if first is not None else _key(c, *_TO_KEYS)))
            return
        if name in ("os.makedirs", "os.mkdir"):
            self.wrote = self.folders = True
            return
        if name.startswith("logging.") and (_key(c, "filename") is not None or name.endswith("FileHandler")):
            self.add(self.text(first if first is not None else _key(c, "filename")))
            return
        if name == "duckdb.connect" and self.text(first) not in (None, ":memory:") and _key(c, "read_only") is None:
            self.unknown()
            return
        if not isinstance(c.func, ast.Attribute):
            return
        attr = c.func.attr
        if self.is_own(c.func):
            return
        if attr in ("execute", "executemany", "executescript", "sql", "query") and (name.startswith("duckdb.") or attr != "query"):
            said = self.text(first)
            if said is None or _SQL_WRITES.search(said):
                self.unknown()
            return
        if attr == "extract" and isinstance(c.func.value, ast.Attribute) and c.func.value.attr == "str" or _NO_FILE.match(attr):
            return
        if attr == "rename" and not c.args and all(k.arg in ("columns", "index", "mapper", "axis", "inplace", "level", "errors", "copy")
                                                   for k in c.keywords) or attr == "rename" and isinstance(first, (ast.Dict, ast.Lambda)):
            return
        if attr in _LOSES:
            self.unknown()
            return
        if not _WRITES.match(attr):
            return
        if attr == "replace":                       # text.replace(a, b) and df.replace({..}); Path(a).replace(b) moves a file
            if not self.is_path(c.func.value) and (len(c.args) != 1 or c.keywords or isinstance(first, (ast.Dict, ast.List))):
                return
            self.unknown()
            return
        if attr == "mkdir":
            self.wrote = self.folders = True
            return
        if attr in ("write_text", "write_bytes", "touch"):
            self.add(self.text(c.func.value), loose=True)
            return
        to = _key(c, *_TO_KEYS)
        if attr in _INNER_WRITE and self.is_handle(c.func.value):
            return
        if _TEXT_BACK.match(attr):
            if first is None and to is None or isinstance(first if first is not None else to, ast.Constant) and \
                    (first if first is not None else to).value is None:
                return                              # df.to_csv() gives the text back
        if attr in ("dump", "write_table"):         # json.dump(data, f), joblib.dump(model, "m.pkl")
            to = to if to is not None else c.args[1] if len(c.args) > 1 else None
            if to is None and name == "yaml.dump" or to is not None and self.is_handle(to):
                return
            self.add(self.text(to))
            return
        if attr == "dumps" or attr.startswith("dump_"):
            return
        where = first if first is not None else to
        if where is None and attr == "save" and self.is_handle(c.func.value):
            return                                  # canvas.save(): its file was named when it was made
        if attr in _INNER_WRITE and self.text(where) is None:
            self.later.append(c)
            return
        if self.is_handle(where) and attr.startswith(("save", "write", "to_")) and not isinstance(where, ast.Constant):
            return                                  # into an open file, or a writer whose file is named
        self.add(self.text(where))

    def judge(self) -> tuple:
        called = {id(n.func) for n in self.nodes if isinstance(n, ast.Call)}
        inside = {id(n.value) for n in self.nodes if isinstance(n, ast.Attribute)}
        notes = {id(x) for n in self.nodes for a in ("annotation", "returns") if getattr(n, a, None) is not None
                 for x in ast.walk(getattr(n, a))}
        for full in self.names.values():
            if full.split(".")[0] not in _KNOWN or full.endswith("*"):
                self.unknown()                      # a library this does not know may write files on its own
        if self.rebound:
            self.unknown()                          # an imported name that is set again: what it calls is not followed
        for n in self.nodes:
            if isinstance(n, ast.Call):
                self.call(n)
            elif isinstance(n, ast.Attribute):
                full = self.called(n)
                top, _, rest = full.partition(".")
                if top == "os" and rest.split(".")[0] not in _OS_READS | {"makedirs", "mkdir"} or \
                        top == "shutil" and rest.split(".")[0] not in _SHUTIL_READS and full not in _COPY or \
                        full in ("sys.modules", "sys.path", "sys.meta_path") or n.attr.startswith("__") and n.attr not in _DUNDER_OK or \
                        n.attr in ("os", "sys", "shutil", "subprocess", "builtins", "importlib"):      # glob.os.remove
                    self.unknown()
                elif id(n) not in called and isinstance(n.ctx, ast.Load) and (full in _OPENERS or full in _MAKERS or full in _COPY or (
                        _ALIASED.match(n.attr) and not self.is_own(n))) and id(n) not in inside:
                    self.unknown()                  # save = wb.save: used under another name
            elif isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load):
                full = self.names.get(n.id, n.id)
                if n.id in _HIDES or full.split(".")[0] in ("os", "shutil") and "." in full and (
                        full.split(".")[1] not in _OS_READS | _SHUTIL_READS | {"makedirs", "mkdir"} and full not in _COPY):
                    self.unknown()
                elif id(n) not in called and id(n) not in inside and id(n) not in notes and (
                        full == "open" or full in _OPENERS or full in _MAKERS or n.id in self.names and full in (
                            "os", "shutil", "sys", "io", "pathlib", "pandas", "numpy")):
                    self.unknown()                  # o = open, sh = shutil: used under another name
        if (self.folders or self.later) and not self.paths:
            self.unknown()                          # it only makes a folder, or writes into something that is not known
        return self.wrote, list(dict.fromkeys(self.paths)) if self.sure else None


@functools.lru_cache(maxsize=32)
def python_writes(code: str) -> tuple | None:
    """(does it write?, [the paths] or None when they are not all known, does it go online?) for a Python program; None when
    it is not Python that this version can parse."""
    if len(str(code or "")) > 200_000:
        return True, None, False                    # too long to read while a person waits for the question
    try:
        r = _Reader(ast.parse(str(code or "")))
        return (*r.judge(), r.online)
    except (SyntaxError, ValueError):
        return None
    except (RecursionError, MemoryError):
        return True, None, False
