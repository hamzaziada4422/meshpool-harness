"""Whose sheets are these: the ones a turn made, and the ones that stood in a file of the person.

31 December 2026: a person attached a workbook, the script of the model added one sheet and saved it under the same name
into the chat's folder. The file was new there, so the whole of it was taken for the turn's work, and the person's own
sheets were set to landscape, one page wide, with wider columns. Nobody had asked for it and nobody was told.

made() looks at each sheet instead. Where it would have to guess, the sheet counts as the person's and stays.
- A new workbook that says it was made during this turn is the turn's: openpyxl, pandas and XlsxWriter write the moment into it, and it keeps it
  however often and under whatever name a step opens it again. The person's figures in it have no look of their own. A sheet of it is theirs
  when it holds one of their sheets and looks like it. So is one from an earlier turn of the chat, written outside the folder or before the turn
  was cut off, when the file says that openpyxl or XlsxWriter made it and nobody saved it between the turns (_Runs).
- A workbook opened from a file has the day of that file. The sheets of the file are the person's under any name, and so are copies of them;
  what is left is the turn's, when every sheet of the file is accounted for. With one missing, a sheet that looks new may be that one.
- What this chat made in an earlier turn is still its own while the file is as the chat left it (remember, _left).
Files of the chat: those sent with a message, those the steps of the turn name, those the folder held before the turn and those in folders the
person added. A new workbook with an older day, or with none, that fits none of these comes from somewhere else, and nobody knows whose
sheets it holds.
The limits. openpyxl writes the day of today into a file that has none. Such a file of the person, opened from a place that is none of these and
saved under a new name, can't be told from a new one and is tidied with it, unless it has colours of its own. And these of the chat's own stay
as they are, because they could be the person's: a CSV that LibreOffice made an .xlsx of (it has no day), a workbook of an earlier turn that
XlsxWriter wrote and openpyxl saved again (nothing in it says who made it), one written outside the folder in a turn that was cut off, and one
dated in the local time of another zone than the computer's."""
from __future__ import annotations

import datetime as dt
import hashlib
import io
import json
import os
import re
import time
import zipfile
from collections import Counter
from pathlib import Path
from typing import NamedTuple

from meshpool_harness.core.swallowed import swallowed

BOOKS = (".xlsx", ".xlsm", ".xltx", ".xltm")
OTHER_BOOKS = (".xls", ".xlsb", ".ods", ".fods", ".numbers")      # not read here: only LibreOffice turns one into an .xlsx
CELLS, TAGS, STRINGS, SECONDS = 3000, 100_000, 200_000, 6.0         # read of one sheet: cells with something in them, and all; of one file; the time for all
_SKIP = {".git", "node_modules", "__pycache__", ".venv", "venv"}
_MAIN = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
_REF = re.compile(r"\$?[A-Z]{1,3}\$?\d+")
_NAMED = re.compile(r"""["'`]((?:/|~/|[A-Za-z]:[\\/])[^"'`\n]{1,400}?\.(?:xl[st][xmb]?|f?ods|numbers))["'`]|(?<![\w"'`])((?:/|~/)[^\s"'`]{1,400}?\.(?:xl[st][xmb]?|f?ods|numbers))\b""", re.I)


class Made(NamedTuple):
    sheets: frozenset                 # the names of the sheets the turn made, or the chat in a file nobody changed since
    bare: frozenset | None            # _look of the person's fonts without a name or a size; None: it isn't known what they had
    theirs: frozenset = frozenset()   # the sheets that are known to have stood in a file of the person; what is in neither isn't known


NOTHING = Made(frozenset(), None)


class Late(Exception):
    """The time for the comparison is over."""


def _tick(end: float) -> None:
    if time.monotonic() > end:
        raise Late()


class _Pairs(NamedTuple):
    of: Counter
    n: int
    some: list                        # about 50 of them: two books of 60 sheets are 3,600 comparisons, and most are settled by these

    def share(self, other: "_Pairs") -> float:
        """How many of these the other has too, by the few."""
        return sum(x in other.of for x in self.some) / max(1, len(self.some))


class _Head(NamedTuple):
    """What a workbook says without its cells: read in a millisecond, so that few have to be read as a whole."""
    sheets: dict                      # {name: {(column, width)} that somebody set}
    created: dt.datetime | None
    saved: dt.datetime | None
    library: bool                     # the file says that openpyxl or XlsxWriter made it and no other program saved it since
    kind: str                         # "blank": font and colours of a script's library; "font": only its colours; "office": LibreOffice saved it; "": neither
    bare: frozenset
    looks: frozenset                  # the fonts and fills in it that aren't those every new workbook has


# ------------------------------------------------------------------------------------------------ one workbook
def _local(tag) -> str:
    return tag.rsplit("}", 1)[-1] if isinstance(tag, str) else ""


def _strings(z: zipfile.ZipFile, end: float) -> list:
    from lxml import etree
    out: list = []
    if "xl/sharedStrings.xml" not in z.namelist():
        return out
    with z.open("xl/sharedStrings.xml") as f:
        for _, el in etree.iterparse(f, events=("end",), tag="{*}si"):
            out.append("".join(t.text or "" for t in el.iter("{*}t") if _local(t.getparent().tag) != "rPh"))
            el.clear()
            if not len(out) % 5000:
                _tick(end)
            if len(out) >= STRINGS:
                break
    return out


def _cells(f, strings: list, end: float):
    """(row, column, formula or value, value or formula) of the first cells of a sheet that hold something. A formula counts without the
    places it names, which move with the rows."""
    from lxml import etree
    from openpyxl.utils.cell import coordinate_to_tuple
    shared: dict = {}
    row = col = n = 0
    for tags, (_, el) in enumerate(etree.iterparse(f, events=("end",), tag=("{*}c", "{*}row"))):
        if not tags % 5000:
            _tick(end)
        if tags >= TAGS:                                  # a million coloured cells with nothing in them
            return
        if _local(el.tag) == "row":
            row, col = int(el.get("r") or row) + (0 if el.get("r") else 1), 0
            el.clear()
            continue
        if at := el.get("r"):
            r, col = coordinate_to_tuple(at)
        else:
            r, col = row + 1, col + 1
        kind, form, val = el.get("t"), None, None
        for x in el:
            tag = _local(x.tag)
            if tag == "f":
                form, si = (x.text or "").strip(), x.get("si")
                if x.get("t") == "shared" and si is not None:
                    form = shared.setdefault(si, form) or form
                form = "=" + _REF.sub("@", form.replace(" ", ""))
            elif tag == "v" and x.text is not None:
                val = x.text
                if kind == "s":
                    val = strings[int(val)] if int(val) < len(strings) else None
                elif kind in (None, "n"):
                    val = f"{float(val):.10g}"
            elif tag == "is":
                val = "".join(t.text or "" for t in x.iter("{*}t"))
        val = val.strip() if val else None
        if form or val:
            yield r, col, form or val, val or form
            n += 1
            if n >= CELLS:
                return


def _pairs(cells: list, k: int) -> _Pairs:
    """Each cell with the one on its right and the one below it: a copy has nearly all of them, a summary of it has few."""
    out: Counter = Counter()
    over: dict = {}
    last = None
    for c in cells:
        if last is not None and last[0] == c[0]:
            out["r", last[k], c[k]] += 1
        if c[1] in over:
            out["d", over[c[1]], c[k]] += 1
        over[c[1]], last = c[k], c
    return _Pairs(out, out.total(), list(out)[::max(1, len(out) // 50)])


def bare_fonts(styles: bytes) -> dict:
    """{number: its look} of the fonts that name no typeface or no size. The look is coarse: size, bold, italic, underlined, struck, typeface."""
    from lxml import etree
    root = etree.fromstring(styles)
    out = {}
    for i, f in enumerate(root.findall("{*}fonts/{*}font")):
        has = {_local(x.tag): x.get("val") or "1" for x in f}
        if "name" not in has or "sz" not in has:
            on = tuple(has.get(t, "0").casefold() not in ("0", "false", "none") for t in ("b", "i", "strike", "u"))
            out[i] = (has.get("name"), float(has["sz"]) if "sz" in has else None, *on)
    return out


def _worksheets(z: zipfile.ZipFile) -> dict:
    from meshpool_harness.xl_values import _sheet_parts
    names = set(z.namelist())
    return {s: p for s, p in _sheet_parts(z).items() if p in names and "chartsheets/" not in p}


def fonts_used(z: zipfile.ZipFile, but=()) -> set:
    """The numbers of the fonts that the sheets other than `but` use: in their cells, rows and columns."""
    from lxml import etree
    root = etree.fromstring(z.read("xl/styles.xml"))
    base = [int(x.get("fontId") or 0) for x in root.findall("{*}cellStyleXfs/{*}xf")]
    looks = [(int(x.get("fontId") or 0), int(x.get("xfId") or 0)) for x in root.findall("{*}cellXfs/{*}xf")]
    used = {0}
    for s, part in _worksheets(z).items():
        if s in but:
            continue
        xml = z.read(part)
        for n in {*re.findall(rb'<(?:\w+:)?(?:c|row)\s[^>]*?\bs="(\d+)"', xml), *re.findall(rb'<(?:\w+:)?col\s[^>]*?\bstyle="(\d+)"', xml), b"0"}:
            if int(n) < len(looks):
                font, x = looks[int(n)]
                used |= {font, *base[x:x + 1]}
    return used


def keep_fonts(z: zipfile.ZipFile, made_, bare) -> set:
    """The numbers of the fonts without a name or a size that stay so: a sheet the turn did not make uses them, and the person's file had
    one like it (bare, from Made; None: not known, so all of them)."""
    mine = bare_fonts(z.read("xl/styles.xml"))
    if bare is not None:
        mine = {i: look for i, look in mine.items() if look in bare}
    return fonts_used(z, made_) & set(mine) if mine else set()


def _head(data) -> _Head:
    from lxml import etree
    with zipfile.ZipFile(data) as z:
        names, sheets = set(z.namelist()), {}
        for s, part in _worksheets(z).items():
            with z.open(part) as f:
                top = f.read(20_000).partition(b"<sheetData")[0]
            cols = [dict(re.findall(rb'(\w+)="([^"]*)"', c)) for c in re.findall(rb"<(?:\w+:)?col\s[^>]*>", top)]
            sheets[s] = frozenset((int(c[b"min"]), round(float(c[b"width"]), 2)) for c in cols if b"min" in c and b"width" in c and c.get(b"customWidth") in (b"1", b"true"))
        core = z.read("docProps/core.xml").decode("utf-8", "replace") if "docProps/core.xml" in names else ""
        app = z.read("docProps/app.xml") if "docProps/app.xml" in names else b""
        theme = z.read("xl/theme/theme1.xml").lower() if "xl/theme/theme1.xml" in names else b""
        styles = z.read("xl/styles.xml") if "xl/styles.xml" in names else b"<none/>"
    root, looks, first = etree.fromstring(styles), set(), {}
    for i, f in enumerate(root.findall("{*}fonts/{*}font")):
        has = {_local(x.tag): (x.get("val") or "", x.get("rgb") or x.get("theme") or x.get("indexed") or "") for x in f}
        first = first or has
        name, size, colour = has.get("name", ("",))[0], has.get("sz", ("11",))[0], has.get("color", ("", ""))[1]
        if i and (name not in ("", "Calibri") or float(size or 11) != 11 or colour not in ("", "1", "FF000000", "00000000")):
            looks.add((name, size, colour, "b" in has, "i" in has))
    looks |= {x.get("rgb") or x.get("theme") for x in root.findall("{*}fills/{*}fill/{*}patternFill/{*}fgColor")}
    said = {k: v.strip() for k, v in re.findall(r"<(?:\w+:)?(created|modified|creator|lastModifiedBy)\b(?:[^>]*[^>/])?>([^<]*)<", core)}
    # XlsxWriter says it is Excel 2007 and leaves both names empty; a file that openpyxl opened and saved keeps the name of its maker
    library = not said.get("lastModifiedBy") and (b"Openpyxl" in app and said.get("creator") == "openpyxl" or b"<AppVersion>12.0000<" in app and said.get("creator") == said.get("lastModifiedBy") == "")
    new = [first.get(k) for k in ("name", "sz", "scheme", "color")] == [("Calibri", ""), ("11", ""), ("minor", ""), ("", "1")]
    kind = "office" if b'"libreoffice"' in theme or b"LibreOffice" in app else "" if theme and not (b"1f497d" in theme and b"4f81bd" in theme) else "blank" if new else "font"
    return _Head(sheets, _when(said.get("created", "")), _when(said.get("modified", "")), library, kind, frozenset(bare_fonts(styles).values()), frozenset(looks))


def _read(data, end: float) -> dict:
    """{sheet: (pairs with formulas, pairs with results, cells)}"""
    with zipfile.ZipFile(data) as z:
        strings, sheets = _strings(z, end), {}
        for s, part in _worksheets(z).items():
            with z.open(part) as f:
                cells = list(_cells(f, strings, end))
            sheets[s] = (_pairs(cells, 2), _pairs(cells, 3), Counter(c[2] for c in cells))
    return sheets


def _when(text: str) -> dt.datetime | None:
    try:
        d = dt.datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=dt.timezone.utc)


def _copied(new: tuple, old: tuple, same_name: bool) -> bool:
    """Whether a sheet is that sheet of a file, or a copy of it: most of the old one is in it, or nearly all of it comes from there."""
    most = .2 if same_name else .5
    for k in (0, 1):
        a, b = new[k], old[k]
        if min(a.n, b.n) < 3 or b.share(a) < most / 3 and a.share(b) < .6:
            continue
        both = (a.of & b.of).total()
        if both >= most * b.n or both >= .9 * a.n:
            return True
    return bool(old[2]) and (new[2] == old[2] or same_name and (new[2] & old[2]).total() >= .5 * old[2].total())


# ------------------------------------------------------------------------------------------------ the files of the chat
def named(messages: list, last: int = 400) -> list[Path]:
    """The workbooks outside the chat's folder that its steps name with their whole path."""
    out: dict = {}
    for m in (messages or [])[-last:]:
        for c in (m.get("tool_calls") or []) if isinstance(m, dict) else []:
            said = str(((c or {}).get("function") or {}).get("arguments") or "").replace('\\"', '"').replace("\\\\", "\\")
            for a, b in _NAMED.findall(said):
                out[Path(os.path.expanduser(a or b))] = None
    return list(out)[:60]


def drafts(messages: list) -> dict:
    """{path: the sheets that a step since the person's last message made}, for each workbook that one of those steps saves under its whole path:
    wb.create_sheet("Summary"), then wb.save("/tmp/work/Plan.xlsx"). Only what stands there in so many words."""
    said, out = [], {}
    for m in messages or []:
        if isinstance(m, dict) and m.get("role") == "user" and not str(m.get("content") or "").lstrip().startswith("[meshpool]"):
            said = []
        for c in (m.get("tool_calls") or []) if isinstance(m, dict) else []:
            try:
                args = json.loads(str(((c or {}).get("function") or {}).get("arguments") or "{}"))
            except ValueError:                             # cut off: nothing is known of that step
                continue
            said += [v for v in args.values() if isinstance(v, str)] if isinstance(args, dict) else []
    text = "\n".join(said)
    new = {x[1] for x in re.finditer(r"""(?:create_sheet|add_worksheet)\(\s*(?:title\s*=\s*|name\s*=\s*)?["']([^"'\n]+)["']""", text)}
    new |= {x[1] for x in re.finditer(r"""\.to_excel\([^()\n]*?sheet_name\s*=\s*["']([^"'\n]+)["']""", text)}
    for a, b in _NAMED.findall(text):
        p = rf"""["']{re.escape(a or b)}["']"""
        ways = [p, *(rf"{x[1]}\b" for x in re.finditer(rf"(\w+)\s*=\s*(?:Path\()?{p}", text))]
        if re.search(rf"(?:\.save|ExcelWriter)\(\s*(?:{'|'.join(ways)})", text):
            out[os.path.realpath(os.path.expanduser(a or b))] = frozenset(new)
    return out


def _within(day: dt.datetime | None, start: dt.datetime, end: dt.datetime) -> bool:
    """Whether that is the time, taken for UTC, as it should be, or for the local time that datetime.now() gives."""
    if day is None or start <= day <= end:
        return day is not None
    try:
        return start <= day.replace(tzinfo=None).astimezone() <= end
    except (OverflowError, ValueError, OSError):           # the year 1, which some programs write for no day at all
        return False


class _Runs:
    """When the turns of the chat ran. A file that the person made or saved between two of them is none of the chat's."""
    def __init__(self, cp, turn: dict):
        self.start, self.end = _start(turn), dt.datetime.now(dt.timezone.utc) + dt.timedelta(seconds=2)
        self.before = [(_start(t), dt.datetime.fromtimestamp(float(t["end"]), dt.timezone.utc)) for t in cp._load()["turns"] if t.get("end") and t is not turn]

    def now(self, h: _Head) -> bool:
        return _within(h.created, self.start, self.end)

    def earlier(self, h: _Head | None) -> bool:
        """Made by a library in an earlier turn, and saved last in a turn. Only as UTC: with two readings a file from between them may fit."""
        return h is not None and h.library and h.kind == "blank" and h.created is not None and h.saved is not None and any(
            a <= h.created <= b for a, b in self.before) and any(a <= h.saved <= b for a, b in (*self.before, (self.start, self.end)))


class _File(NamedTuple):
    src: object                       # the path, or the bytes from before the turn; None: no copy was kept
    name: str
    own: frozenset                    # its sheets that this chat made, when nobody changed the file since


def _walk(folder: Path, end: float, kinds: tuple = BOOKS, most: int = 20_000):
    seen = 0
    for d, dirs, files in os.walk(folder):
        _tick(end)
        dirs[:] = [x for x in dirs if x not in _SKIP and not x.startswith(".")]
        for f in files:
            seen += 1
            if f.lower().endswith(kinds) and not f.startswith((".", "~$")):
                yield Path(d) / f
        if seen >= most:
            return


def _files(cp, turn: dict, path: Path, start: dt.datetime, end: float, sent, named, folders, drafts=None) -> list:
    """What the files of the chat held before the turn, the likeliest first: those sent last, those with a name like this one, the newest."""
    from meshpool_harness import checkpoints as CP
    pre, mine, runs = cp._pre_post(turn, live=True)[0], _left(cp), _Runs(cp, turn)
    root = os.path.realpath(cp.root) + os.sep
    seen = {os.path.realpath(Path(cp.root) / r) for r in [*pre, *(cp.turn_written() or [])]} | {os.path.realpath(path)}
    stem, out, mixed = path.stem.casefold(), [], {}

    def like(name: str) -> bool:
        other = Path(name).stem.casefold()
        return other[:4] == stem[:4] or other in stem or stem in other
    for rel, v in pre.items():
        if v and rel.lower().endswith(BOOKS) and os.path.realpath(Path(cp.root) / rel) != os.path.realpath(path):
            out.append(((1, not like(rel), 0), _File(cp._get(CP._sha(v)) if CP._stored(v) else None, Path(rel).name, mine.get(CP._hashed(v), frozenset()))))
    given = [Path(p) for p in sent or ()]
    for i, p in enumerate((*given, *named, *(x for f in (cp.root, *folders) for x in _walk(Path(f), end)))):
        _tick(end)
        real = os.path.realpath(p)
        if real in seen or p.suffix.lower() not in BOOKS or not os.path.isfile(real):
            continue
        seen.add(real)
        at = os.stat(real).st_mtime
        if i >= len(given) and not real.startswith(root) and at >= start.timestamp() and (h := _head_of(p)) and runs.now(h):
            continue                                                                       # a draft the turn made in another folder
        own = mine.get(hashlib.sha1(p.read_bytes()).hexdigest(), frozenset()) if mine else frozenset()
        if not own and len(given) <= i < len(given) + len(named) and not real.startswith(root) and runs.earlier(h := _head_of(p)):
            own = frozenset(h.sheets)                                                      # a draft of an earlier turn
        if not own and i >= len(given) and not real.startswith(root) and at >= start.timestamp() and real in (drafts or {}) and (h := _head_of(p)):
            mixed[p] = h, frozenset(n for n in h.sheets if n in drafts[real] and not any(re.fullmatch(re.escape(n) + r"\d+", x) for x in h.sheets))  # Summary1: theirs had the name
        out.append(((0, -i, 0) if i < len(given) else (1, not like(p.name), -at), _File(p, p.name, own)))
    out = [f for _, f in sorted(out, key=lambda x: x[0])]
    days = {h.created for f in out if f.src not in mixed and f.src is not None and (h := _head_of(f.src))} if mixed else set()
    # a draft made from a file of theirs that is here: what the steps made in it is the turn's
    return [f._replace(own=mixed[f.src][1]) if f.src in mixed and mixed[f.src][0].created in days else f for f in out]


_HEADS: dict = {}
_BOOKS: dict = {}
_MADE: dict = {}


def _kept(store: dict, most: int, src, read):
    """read(src), remembered for a file while it stays as it is. None: it can't be read, so nobody can have made an .xlsx of it here either."""
    try:
        if isinstance(src, bytes):
            return read(io.BytesIO(src))
        st = os.stat(src)
        key = (str(src), st.st_size, st.st_mtime_ns)
        if key not in store:
            while len(store) >= most:
                store.pop(next(iter(store)))
            store[key] = read(src)
        return store[key]
    except Late:
        raise
    except Exception as e:  # noqa: BLE001 - damaged, locked with a password, or not a workbook at all
        swallowed(e, "xl_origin.read")
        return None


def _head_of(src) -> _Head | None:
    return _kept(_HEADS, 5000, src, _head)


# ------------------------------------------------------------------------------------------------ what this chat made before
def remember(cp, path, sheets) -> None:
    """The turn's record in the chat's checkpoints keeps which sheets of the file are meshpool's own."""
    from meshpool_harness import checkpoints as CP
    turn, rel = cp._open_turn(), CP._rel_in_root(cp.root, path)
    if turn is not None and rel:
        with cp._lk:
            turn.setdefault("own", {})[rel] = sorted(sheets)
            cp._dirty = True


def _left(cp) -> dict:
    """{hash of a file as a turn left it: the sheets of it that the chat made}"""
    from meshpool_harness import checkpoints as CP
    out: dict = {}
    for t in cp._load()["turns"]:
        if not cp._done(t) or t.get("pruned") or "before" in t:
            continue
        pre, post = cp._pre_post(t)
        own = t.get("own") or {}
        out.update({h: frozenset(names) for rel, names in own.items() if names and (h := CP._hashed(post.get(rel)))})
        for rel, v in post.items():                       # new in a turn that was cut off before its end: what the file says itself
            if rel in own or rel not in pre or pre[rel] or not rel.lower().endswith(BOOKS) or not CP._stored(v):
                continue
            sha = CP._sha(v)
            if sha not in _CUT_OFF:
                while len(_CUT_OFF) >= 500:
                    _CUT_OFF.pop(next(iter(_CUT_OFF)))
                _CUT_OFF[sha] = _head_of(cp._get(sha))
            h = _CUT_OFF[sha]
            if h is not None and h.library and h.kind == "blank" and h.created is not None and h.created >= _start(t):
                out[sha] = frozenset(h.sheets)
    return out


_CUT_OFF: dict = {}
_WROTE: dict = {}


def wrote(path, sheets=None) -> frozenset:
    """For the office tools, which may have no chat to ask: the sheets that write_cells itself made in this file, as long as nothing else
    changed it. With sheets: what it made, kept for the file as it is now."""
    try:
        h = hashlib.sha1(Path(path).read_bytes()).hexdigest()
    except OSError:
        return frozenset()
    if sheets is not None:
        while len(_WROTE) >= 200:
            _WROTE.pop(next(iter(_WROTE)))
        _WROTE[h] = frozenset(sheets)
    return _WROTE.get(h, frozenset())


# ------------------------------------------------------------------------------------------------ whose sheets
def of_agent(agent) -> dict:
    """What made() needs to know of the chat of meshpool's own agent."""
    from meshpool_harness.agent.honesty import attached
    said = getattr(agent, "messages", None) or []
    folders = list(getattr(getattr(agent, "ws", None), "extra_roots", None) or [])
    try:
        return {"sent": attached(said), "named": named(said), "folders": folders, "drafts": drafts(said)}
    except Exception as e:  # noqa: BLE001 - a message in another form never stops a turn
        swallowed(e, "xl_origin.of_agent")
        return {"folders": folders}


def made(cp, path, sent=(), named=(), folders=(), drafts=None, seconds: float = SECONDS) -> Made:
    """The sheets of `path`, a file the chat's open turn wrote, that meshpool made. None of them when it can't be told.
    sent: the files of the person. named: those the steps name. folders: the ones the person added to the chat.
    drafts: what the steps of this turn saved outside the folder, and the sheets they made."""
    try:
        path = Path(path)
        turn = cp._open_turn() if cp is not None else None
        if turn is None or path.suffix.lower() not in BOOKS:
            return NOTHING
        st = path.stat()
        key = (str(cp.root), turn["n"], str(path), st.st_size, st.st_mtime_ns, *(tuple(map(str, x or ())) for x in (sent, named, folders)), str(drafts))
        if key not in _MADE:
            while len(_MADE) >= 50:
                _MADE.pop(next(iter(_MADE)))
            _MADE[key] = _made(cp, turn, path, sent or (), named or (), folders or (), time.monotonic() + seconds, drafts or {})
        return _MADE[key]
    except Exception as e:  # noqa: BLE001 - then every sheet counts as the person's
        swallowed(e, "xl_origin.made")
        return NOTHING


def whose(cp, path, **chat) -> tuple[list, list, list]:
    """The sheets of a workbook in its order: (meshpool's own, those that stood in a file from before the turn, those nobody knows of)."""
    from meshpool_harness import checkpoints as CP
    try:
        names = list(_head(path).sheets)
        turn, rel = cp._open_turn() if cp is not None else None, CP._rel_in_root(cp.root, path) if cp is not None else None
        if turn is not None and rel in cp._pre_post(turn, live=True)[0]:
            got = made(cp, path, **chat)
            ours, theirs = got.sheets, got.theirs
        else:                                             # the turn only looks at it
            ours = _left(cp).get(hashlib.sha1(Path(path).read_bytes()).hexdigest(), frozenset()) if cp is not None else frozenset()
            theirs = set(names) - ours if cp is not None else frozenset()
        return [n for n in names if n in ours], [n for n in names if n in theirs], [n for n in names if n not in ours and n not in theirs]
    except Exception as e:  # noqa: BLE001 - the tool itself says what is wrong with the file
        swallowed(e, "xl_origin.whose")
        return [], [], []


def words_before(cp, path, sent=(), named=(), folders=(), drafts=None, seconds: float = SECONDS) -> set | None:
    """The words with a "!" in them that stood in `path` before the turn, or, when it is new, in any workbook of the chat. None: there was no
    time to read them all, so any may be the person's."""
    from meshpool_harness import xl_keep
    path, turn, end = Path(path), cp._open_turn(), time.monotonic() + seconds
    was = xl_keep.before_turn(cp, path)
    out: set = set()
    try:
        for f in [_File(was, path.name, frozenset())] if was else _files(cp, turn, path, _start(turn), end, sent, named, folders):
            if f.src is None:
                return None
            try:
                with zipfile.ZipFile(io.BytesIO(f.src) if isinstance(f.src, bytes) else f.src) as z:
                    out |= {s.strip() for s in _strings(z, end) if "!" in s}
                    for part in _worksheets(z).values():
                        _tick(end)
                        out |= {c[2].strip() for c in _cells_of(z, part, end) if "!" in c[2]} if b"inlineStr" in z.read(part) else set()
            except Late:
                raise
            except Exception as e:  # noqa: BLE001 - a file that can't be read has no words here
                swallowed(e, "xl_origin.words_before")
    except Late:
        return None
    return out


def _cells_of(z: zipfile.ZipFile, part: str, end: float) -> list:
    with z.open(part) as f:
        return list(_cells(f, [], end))


def _start(turn: dict) -> dt.datetime:
    return dt.datetime.fromtimestamp(float(turn["time"]) - 2, dt.timezone.utc)           # a file keeps whole seconds


def _made(cp, turn: dict, path: Path, sent, named, folders, end: float, drafts: dict) -> Made:
    from meshpool_harness import checkpoints as CP, xl_keep
    start, was, head, runs = _start(turn), xl_keep.before_turn(cp, path), _head(path), _Runs(cp, turn)
    if was is None and not xl_keep.made_this_turn(cp, path):
        return NOTHING                                                                     # it was there, and no copy of it is kept
    try:
        files = _files(cp, turn, path, start, end, sent, named, folders, drafts)
        # an old .xls or .ods isn't read here: LibreOffice makes an .xlsx of it, and openpyxl writes the day of today into that. The colours can be
        # those that the old one had, but the font never says of itself what a new one says
        old_kind = head.kind != "blank" and any(Path(p).suffix.lower() in OTHER_BOOKS for p in (
            *sent, *named, *(x for f in (cp.root, *folders) for x in _walk(Path(f), end, OTHER_BOOKS))))
    except Late:
        return NOTHING
    # made in this turn, by what the file says itself. One from elsewhere keeps its day, and its colours when it has no day
    fresh = was is None and (runs.now(head) or runs.earlier(head)) and head.kind != "" and not old_kind
    if was is not None:
        rel = CP._rel_in_root(cp.root, path)
        files.insert(0, _File(was, path.name, _left(cp).get(CP._hashed(cp._pre_post(turn, live=True)[0].get(rel)), frozenset())))
    theirs, bare, lacks = set(), set(), []                  # lacks: for each file it can have been opened from, whether a sheet of it is gone
    now, whole = None, True
    try:
        for i, f in enumerate(files):
            _tick(end)
            old = _head_of(f.src) if f.src is not None else None
            if old is None:
                whole = whole and f.src is not None
                continue
            itself = was is not None and not i
            could = itself or old.created == head.created or old.created is None and old.kind == head.kind       # opened from it
            by_name = {n.casefold(): n for n in old.sheets}
            same = {n.casefold() for n in head.sheets} & set(by_name)
            if set(old.sheets) <= f.own:
                lacks += [False] if could and same else []
                continue
            if not could and not old.looks & head.looks and not any(a & b for a in head.sheets.values() for b in old.sheets.values()):
                continue                                                                   # nothing in here looks like anything in there
            now = now or _read(path, end)
            cells = _kept(_BOOKS, 200, f.src, lambda src: _read(src, end))
            if cells is None:
                whole = False
                continue
            hit = {}
            for n in now:
                _tick(end)
                own = by_name.get(n.casefold())
                hit[n] = {own} if own and _copied(now[n], cells[own], True) else {o for o in cells if o != own and _copied(now[n], cells[o], False)}
                if not could and not old.looks & head.looks:
                    hit[n] = {o for o in hit[n] if head.sheets[n] & old.sheets[o]}
            from_it = itself or could and any(hit.values())
            # a small sheet changed through and through is known by its name, in a workbook that has the day and the names of that file
            from_it = from_it or not fresh and head.created is not None and old.created == head.created and len(same) == len(old.sheets)
            taken = {n for n, o in hit.items() if o - f.own} | ({n for n in now if n.casefold() in same and by_name[n.casefold()] not in f.own} if from_it else set())
            theirs |= taken
            bare |= old.bare if taken else set()
            if from_it:
                lacks.append(any(o.casefold() not in same and o not in f.own and not any(o in h for h in hit.values()) for o in old.sheets))
    except Late:
        whole = False
    known = frozenset(theirs)
    if not lacks and not fresh:
        return Made(frozenset(), None, known)                                              # opened from a file nobody here knows
    missing = lacks[0] if was is not None else bool(lacks) and all(lacks)
    if missing or not whole:
        return Made(frozenset(), frozenset(bare) if lacks and whole else None, known)
    return Made(frozenset(head.sheets) - theirs, frozenset(bare), known)
