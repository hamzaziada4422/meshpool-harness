"""Whose sheets are these: the ones a turn made, and the ones that stood in a file of the person.

31 December 2026: a person attached a workbook, the script of the model added one sheet and saved it under the same name
into the chat's folder. The file was new there, so the whole of it was taken for the turn's work, and the person's own
sheets were set to landscape, one page wide, with wider columns. Nobody had asked for it and nobody was told.

made() looks at each sheet instead. A sheet is the turn's only when that is known; everything else is the person's:
- the workbook was opened from a file (the day it was made, kept in the file, lies before the turn, or is that of a file
  of the chat): the sheets of that file are the person's under any name, and so are copies of them. What is left is the
  turn's when every sheet of that file is accounted for. With one missing, a sheet that looks new may be that one.
- the workbook was made from nothing in this turn: its sheets are the turn's, but for a copy of a sheet of a file.
Files of the chat: those sent with a message, those the steps of the turn name, those the folder held before the turn
and those in folders the person added."""
from __future__ import annotations

import datetime as dt
import io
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
CELLS, STRINGS, SECONDS = 3000, 200_000, 6.0                        # read of one sheet, of one file, and the time for all files
_SKIP = {".git", "node_modules", "__pycache__", ".venv", "venv"}
_MAIN = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
_REF = re.compile(r"\$?[A-Z]{1,3}\$?\d+")
_NAMED = re.compile(r"""["'`]((?:/|~/|[A-Za-z]:[\\/])[^"'`\n]{1,400}?\.xl[st][xm])["'`]|(?<![\w"'`])((?:/|~/)[^\s"'`]{1,400}?\.xl[st][xm])\b""", re.I)


class Made(NamedTuple):
    sheets: frozenset                 # the names of the sheets the turn made
    bare: frozenset | None            # _look of the person's fonts without a name or a size; None: it isn't known what they had


NOTHING = Made(frozenset(), None)


class _Pairs(NamedTuple):
    of: Counter
    n: int
    some: list                        # about 50 of them: two books of 60 sheets are 3,600 comparisons, and most are settled by these

    def share(self, other: "_Pairs") -> float:
        """How many of these the other has too, by the few."""
        return sum(x in other.of for x in self.some) / max(1, len(self.some))


class _Book(NamedTuple):
    sheets: dict                      # {name: (pairs with formulas, pairs with results, cells)}
    created: dt.datetime | None
    theme: str                        # "blank": the one the libraries of a script give a workbook that has none; "office": LibreOffice's own
    bare: frozenset


# ------------------------------------------------------------------------------------------------ one workbook
def _local(tag) -> str:
    return tag.rsplit("}", 1)[-1] if isinstance(tag, str) else ""


def _strings(z: zipfile.ZipFile) -> list:
    from lxml import etree
    out: list = []
    if "xl/sharedStrings.xml" not in z.namelist():
        return out
    with z.open("xl/sharedStrings.xml") as f:
        for _, el in etree.iterparse(f, events=("end",), tag="{*}si"):
            out.append("".join(t.text or "" for t in el.iter("{*}t") if _local(t.getparent().tag) != "rPh"))
            el.clear()
            if len(out) >= STRINGS:
                break
    return out


def _cells(f, strings: list):
    """(row, column, formula or value, value or formula) of the first cells of a sheet that hold something. A formula counts without the
    places it names, which move with the rows."""
    from lxml import etree
    from openpyxl.utils.cell import coordinate_to_tuple
    shared: dict = {}
    row = col = n = 0
    for _, el in etree.iterparse(f, events=("end",), tag=("{*}c", "{*}row")):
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


def _read(data) -> _Book:
    with zipfile.ZipFile(data) as z:
        strings, sheets, names = _strings(z), {}, set(z.namelist())
        for s, part in _worksheets(z).items():
            with z.open(part) as f:
                cells = list(_cells(f, strings))
            sheets[s] = (_pairs(cells, 2), _pairs(cells, 3), Counter(c[2] for c in cells))
        core = z.read("docProps/core.xml").decode("utf-8", "replace") if "docProps/core.xml" in names else ""
        theme = z.read("xl/theme/theme1.xml").lower() if "xl/theme/theme1.xml" in names else b""
        bare = frozenset(bare_fonts(z.read("xl/styles.xml")).values()) if "xl/styles.xml" in names else frozenset()
    day = re.search(r"<(?:\w+:)?created\b[^>]*>\s*([^<]+?)\s*<", core)
    kind = "blank" if not theme or b"1f497d" in theme and b"4f81bd" in theme else "office" if b'"libreoffice"' in theme else ""
    return _Book(sheets, _when(day.group(1)) if day else None, kind, bare)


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


def _walk(folder: Path, kinds: tuple = BOOKS, most: int = 20_000):
    seen = 0
    for d, dirs, files in os.walk(folder):
        dirs[:] = [x for x in dirs if x not in _SKIP and not x.startswith(".")]
        for f in files:
            seen += 1
            if f.lower().endswith(kinds) and not f.startswith((".", "~$")):
                yield Path(d) / f
        if seen >= most:
            return


def _sources(cp, turn: dict, path: Path, start: dt.datetime, sent, named, folders):
    """What the files of the chat held before the turn: bytes, or the path of one the turn did not make."""
    pre = cp._pre_post(turn, live=True)[0]
    wrote = {os.path.realpath(Path(cp.root) / r) for r in [*pre, *(cp.turn_written() or [])]} | {os.path.realpath(path)}
    from meshpool_harness import checkpoints as CP
    for rel, v in pre.items():
        if v and rel.lower().endswith(BOOKS):
            yield cp._get(CP._sha(v)) if CP._stored(v) else None
    seen = set(wrote)
    given = [Path(p) for p in sent or ()]
    for p in (*given, *named, *(x for f in (cp.root, *folders) for x in _walk(Path(f)))):
        real = os.path.realpath(p)
        if real in seen or p.suffix.lower() not in BOOKS or not os.path.isfile(real):
            continue
        seen.add(real)
        if p not in given and os.stat(real).st_mtime >= start.timestamp() and (b := _book(p)) and b.created and b.created >= start:
            continue                                                                       # a draft the turn made in another folder
        yield p


_BOOKS: dict = {}
_MADE: dict = {}


def _book(src) -> _Book | None:
    """None: it can't be read, so nobody can have made an .xlsx of it here either."""
    try:
        if isinstance(src, bytes):
            return _read(io.BytesIO(src))
        st = os.stat(src)
        key = (str(src), st.st_size, st.st_mtime_ns)
        if key not in _BOOKS:
            while len(_BOOKS) >= 200:
                _BOOKS.pop(next(iter(_BOOKS)))
            _BOOKS[key] = _read(src)
        return _BOOKS[key]
    except Exception as e:  # noqa: BLE001 - damaged, locked with a password, or not a workbook at all
        swallowed(e, "xl_origin.book")
        return None


def of_agent(agent) -> dict:
    """What made() needs to know of the chat of meshpool's own agent."""
    from meshpool_harness.agent.honesty import attached
    said = getattr(agent, "messages", None) or []
    folders = list(getattr(getattr(agent, "ws", None), "extra_roots", None) or [])
    try:
        return {"sent": attached(said), "named": named(said), "folders": folders}
    except Exception as e:  # noqa: BLE001 - a message in another form never stops a turn
        swallowed(e, "xl_origin.of_agent")
        return {"folders": folders}


def made(cp, path, sent=(), named=(), folders=()) -> Made:
    """The sheets of `path` that the chat's open turn made. Nothing is the turn's when it can't be told.
    sent: the files of the person. named: those the steps name. folders: the ones the person added to the chat."""
    try:
        path = Path(path)
        turn = cp._open_turn() if cp is not None else None
        if turn is None or path.suffix.lower() not in BOOKS:
            return NOTHING
        st = path.stat()
        key = (str(cp.root), turn["n"], str(path), st.st_size, st.st_mtime_ns, *(tuple(map(str, x or ())) for x in (sent, named, folders)))
        if key not in _MADE:
            while len(_MADE) >= 50:
                _MADE.pop(next(iter(_MADE)))
            _MADE[key] = _made(cp, turn, path, sent or (), named or (), folders or ())
        return _MADE[key]
    except Exception as e:  # noqa: BLE001 - then every sheet counts as the person's
        swallowed(e, "xl_origin.made")
        return NOTHING


def others(path, made_: Made) -> list:
    """The sheets of a workbook, in its order, that aren't known as made by the turn."""
    try:
        with zipfile.ZipFile(path) as z:
            return [s for s in _worksheets(z) if s not in made_.sheets]
    except Exception as e:  # noqa: BLE001 - the look itself says what is wrong with the file
        swallowed(e, "xl_origin.others")
        return []


def words_before(cp, path, sent=(), named=(), folders=()) -> set:
    """The words with a "!" in them that stood in `path` before the turn, or, when it is new, in any workbook of the chat."""
    from meshpool_harness import xl_keep
    path, turn = Path(path), cp._open_turn()
    was = xl_keep.before_turn(cp, path)
    start = dt.datetime.fromtimestamp(float(turn["time"]) - 2, dt.timezone.utc)
    out: set = set()
    for src in [was] if was else _sources(cp, turn, path, start, sent, named, folders):
        try:
            with zipfile.ZipFile(io.BytesIO(src) if isinstance(src, bytes) else src) as z:
                out |= {s.strip() for s in _strings(z) if "!" in s}
                for part in _worksheets(z).values():
                    out |= {c[2].strip() for c in _cells_of(z, part) if "!" in c[2]} if b"inlineStr" in z.read(part) else set()
        except Exception as e:  # noqa: BLE001 - a file that can't be read has no words here
            swallowed(e, "xl_origin.words_before")
    return out


def _cells_of(z: zipfile.ZipFile, part: str) -> list:
    with z.open(part) as f:
        return list(_cells(f, []))


def _made(cp, turn: dict, path: Path, sent, named, folders) -> Made:
    from meshpool_harness import xl_keep
    now = _read(path)
    start = dt.datetime.fromtimestamp(float(turn["time"]) - 2, dt.timezone.utc)           # a file keeps whole seconds
    # openpyxl writes today's day into a file that has none, as one from the web or an old .xls that LibreOffice turned into this; its colours tell
    fresh = now.created is not None and now.created >= start and (now.theme == "blank" or now.theme == "office" and not any(
        Path(p).suffix.lower() in OTHER_BOOKS for p in (*sent, *_walk(Path(cp.root), OTHER_BOOKS))))
    was = xl_keep.before_turn(cp, path)
    if was is None and not xl_keep.made_this_turn(cp, path):
        return NOTHING                                                                     # it was there, and no copy of it is kept
    theirs, bare, lacks = set(), set(), []                  # lacks: for each file it can have been opened from, whether a sheet of it is gone
    end, whole = time.monotonic() + SECONDS, True
    for i, src in enumerate([*([was] if was else []), *_sources(cp, turn, path, start, sent, named, folders)]):
        if time.monotonic() > end or src is None:
            whole = False
            continue
        old = _book(src)
        if old is None:
            continue
        itself = bool(was) and not i
        by_name = {n.casefold(): n for n in old.sheets}
        same = {n.casefold() for n in now.sheets} & set(by_name)
        hit = {}
        for n, cells in now.sheets.items():
            own = by_name.get(n.casefold())
            hit[n] = {own} if own and _copied(cells, old.sheets[own], True) else {o for o in old.sheets if o != own and _copied(cells, old.sheets[o], False)}
        from_it = itself or any(hit.values()) and (old.created == now.created or old.created is None and old.theme == now.theme)
        # a small sheet changed through and through is known by its name, in a workbook that has the day and the names of that file
        from_it = from_it or not fresh and now.created is not None and old.created == now.created and len(same) == len(old.sheets)
        if not from_it and not any(hit.values()):
            continue
        bare |= old.bare
        theirs |= {n for n, o in hit.items() if o}
        if from_it:
            theirs |= {n for n in now.sheets if n.casefold() in same}
            lacks.append(any(o.casefold() not in same and not any(o in h for h in hit.values()) for o in old.sheets))
    if not lacks and not fresh:
        return NOTHING                                                                     # opened from a file nobody here knows
    missing = lacks[0] if was else bool(lacks) and all(lacks)
    if missing or not whole:
        return Made(frozenset(), frozenset(bare) if lacks and whole else None)
    return Made(frozenset(now.sheets) - theirs, frozenset(bare))
