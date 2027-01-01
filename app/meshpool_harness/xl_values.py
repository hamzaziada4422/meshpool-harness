"""Cached values for workbooks whose formulas have none. openpyxl writes a formula without its result, so a workbook an
agent made with it shows blanks in Quick Look, on a phone and in mail, and the app's own preview showed the formula
text. LibreOffice (the kept session) calculates the workbook once; the values are then read from that copy.

- ``values(path)`` for the preview: {(sheet, "B2"): value} for the formula cells with no cached value, or None when
  there is nothing to do or it cannot be done here. Cached by the file's mtime, so it runs once per version.
- ``fill(path)`` for a file made in a turn: writes those values into the file itself, as the cached results of the
  same formulas. Only the empty ``<v>`` of each formula cell changes; formulas, styles and the rest are untouched."""
from __future__ import annotations

import os
import re
import shutil
import tempfile
import threading
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape

MAX_FORMULAS = 5000
MAX_BYTES = 25 * 1024 * 1024
_ERRORS = ("#VALUE!", "#REF!", "#NAME?", "#DIV/0!", "#N/A", "#NUM!", "#NULL!", "#SPILL!", "#CALC!", "#GETTING_DATA")
_CACHE: dict = {}                      # (path, mtime_ns, size) -> {(sheet, cell): value} | None
_LOCK = threading.Lock()
_DONE: dict = {}                       # (path, mtime_ns, size) of versions that are filled or need nothing


def _key(path):
    try:
        st = Path(path).stat()
        return (str(Path(path).resolve()), st.st_mtime_ns, st.st_size)
    except OSError:
        return None


def _done(key) -> None:
    if key is None:
        return
    with _LOCK:
        if len(_DONE) > 64:
            _DONE.pop(next(iter(_DONE)))
        _DONE[key] = True


_EMPTY: dict = {}                      # (path, mtime_ns, size) of versions filled: the cells whose result is an empty text
_KNOWN: dict = {}                      # (path, mtime_ns, size) of versions an edit worked out: why some results are missing, "" when none is
_TOO_MANY: dict = {}                   # (path, mtime_ns, size) of versions with more than MAX_FORMULAS to calculate


def known(path, why: str) -> None:
    """An edit worked out the results of this version of the file (xl_cut): none is missing, or some are and this is why. The turn's end asks no more."""
    k = _key(path)
    if k is None:
        return
    _done(k)
    with _LOCK:
        if len(_KNOWN) > 64:
            _KNOWN.pop(next(iter(_KNOWN)))
        _KNOWN[k] = why


def _blank_formulas(src, left: int) -> dict:
    """{cell: formula} of the formula cells with no stored value in one sheet's XML, read row by row and never kept
    whole; it stops after left + 1 of them. openpyxl's own row reader is used, so shared and array formulas come out
    as openpyxl gives them, but only for these cells."""
    from openpyxl.utils import get_column_letter, range_boundaries
    from openpyxl.worksheet import _reader as R
    found: dict = {}

    class Rows(R.WorkSheetParser):
        def parse_cell(self, el):
            ref = el.get("r")
            self.col_counter = R.coordinate_to_tuple(ref)[1] if ref else self.col_counter + 1
            f = el.find(R.FORMULA_TAG)
            if f is None:
                return
            if el.get("t") == "inlineStr":
                blank = el.find(R.INLINE_STRING) is None
            else:
                blank = not el.findtext(R.VALUE_TAG)
            if not blank and (f.get("t") != "shared" or not f.text):
                return                                   # a shared formula's first cell is read: later cells follow it
            v = self.parse_formula(el)
            v = getattr(v, "text", v)
            if blank and isinstance(v, str) and v.startswith("="):
                found[(self.row_counter, self.col_counter)] = v

    rows = Rows(src, [])
    for _ in rows.parse():
        rows.row_dimensions.clear()
        if len(found) > left:
            break
    for r in getattr(rows.merged_cells, "mergeCell", None) or ():      # a cell hidden under a merged one shows nothing
        c1, r1, c2, r2 = range_boundaries(r.ref)
        for k in [k for k in found if r1 <= k[0] <= r2 and c1 <= k[1] <= c2 and k != (r1, c1)]:
            del found[k]
    return {f"{get_column_letter(c)}{r}": v for (r, c), v in found.items()}


def _uncached(path) -> dict | None:
    """{(sheet, cell): formula} of the formula cells with no cached value; {} when none; None when unreadable or when
    there are more than MAX_FORMULAS of them (skipped_reason says which). The sheets are read as a stream: opening the
    whole workbook twice for this took 47 s and 567 MB on an export of 60,000 rows (hunt H12)."""
    out: dict = {}
    try:
        from openpyxl.reader.excel import ExcelReader
        book = ExcelReader(path, read_only=True, keep_links=False)
        with book.archive:
            book.read_manifest()
            book.read_workbook()
            for sheet, rel in book.parser.find_sheets():
                if rel.target not in book.valid_files or "chartsheet" in rel.Type:
                    continue
                with book.archive.open(rel.target) as src:
                    cells = _blank_formulas(src, MAX_FORMULAS - len(out))
                out.update({(sheet.name, c): f for c, f in cells.items()})
                if len(out) > MAX_FORMULAS:
                    k = _key(path)
                    if k is not None:
                        with _LOCK:
                            if len(_TOO_MANY) > 64:
                                _TOO_MANY.pop(next(iter(_TOO_MANY)))
                            _TOO_MANY[k] = True
                    return None
    except Exception:  # noqa: BLE001
        return None
    return out


_NO_RESULT = re.compile(rb"(?:</f>|<f\b[^>]*/>)\s*(?:<v\s*/>|<v>\s*</v>|</c>)")


def without_result(path) -> int:
    """How many formulas of a workbook have no stored result, read from the file as a stream. What fill() stored as an empty text is a result."""
    n = 0
    try:
        with zipfile.ZipFile(path) as z:
            for i in z.infolist():
                if i.filename.startswith("xl/worksheets/") and i.filename.endswith(".xml"):
                    n += len(_NO_RESULT.findall(z.read(i)))
    except (OSError, zipfile.BadZipFile):
        return 0
    return max(n - len(_EMPTY.get(_key(path), ())), 0)


def some_without_result(path) -> bool:
    """Whether a formula of a very large workbook has no stored result, read from the file as a stream."""
    try:
        with zipfile.ZipFile(path) as z:
            for i in z.infolist():
                if i.filename.startswith("xl/worksheets/") and i.filename.endswith(".xml"):
                    with z.open(i) as src:
                        end = b""
                        while part := src.read(1 << 20):
                            if _NO_RESULT.search(end + part):
                                return True
                            end = part[-200:]
    except (OSError, zipfile.BadZipFile):
        pass
    return False


def _size_reason(path) -> str:
    try:
        size = Path(path).stat().st_size
    except OSError:
        return ""
    if size > MAX_BYTES:
        return (f"the workbook is {size / 1024 / 1024:.0f} MB, over the {MAX_BYTES // 1024 // 1024} MB meshpool "
                "calculates")
    return ""


def _count_reason(path) -> str:
    """The formula cap's reason when the last scan of this version of the file found too many (no new scan)."""
    k = _key(path)
    if k is not None and k in _TOO_MANY:
        return f"it has more than {MAX_FORMULAS:,} formulas without stored results, more than meshpool calculates"
    return ""


def skipped_reason(path) -> str:
    """Why meshpool does not calculate this workbook's formula results at all, or "" when it does. Big models were
    skipped silently: no values stored, no note, and the checks said nothing (FAILURE_MODES_0032 X8)."""
    why = _size_reason(path)
    if why:
        return why
    k = _key(path)
    if k is not None and k not in _TOO_MANY and k not in _DONE:
        _uncached(path)                                  # marks this version when it is over the formula cap
    return _count_reason(path)


PENDING_NOTE = ("Some formulas in this workbook have no stored results yet (openpyxl writes none). meshpool "
                "calculates them and stores the values in the file when this turn ends, so the user sees every "
                "value: the values are not missing, and there is no need to recalculate it. If storing them does not "
                "work, meshpool says so under your answer.")
# The same workbook where meshpool cannot calculate the values (0.0.23: LibreOffice failed on a Mac, and the promise
# above still told the agent the values were not missing). Said plainly, never "nothing to worry about".
NO_VALUES_NOTE = ("Some formulas in this workbook have no stored results yet (openpyxl writes none), and meshpool "
                  "cannot calculate them here: {why}. So the formula results were not calculated or checked. Say "
                  "that in your answer, in one plain sentence: the values show when the file is opened in Excel.")


BIG_NOTE = ("meshpool did not calculate or check this workbook's formula results: {why}. Any formula without a stored "
            "result shows its value when the file is opened in Excel. Say that in your answer, in one plain sentence.")


def pending_note(path, recalc_failed: str = "") -> str:
    """PENDING_NOTE for an .xlsx whose formulas have no cached results (fill() stores them after the turn), else "".
    Priya: a workbook made with openpyxl, and the reply said "I did not recalculate it to confirm the total".
    When meshpool has no LibreOffice to calculate them, or `recalc_failed` says it just failed on this workbook, the
    note says the values were not calculated, never that they are not missing."""
    try:
        p = Path(path)
        if p.suffix.lower() not in (".xlsx", ".xlsm") or not p.is_file():
            return ""
        big = _size_reason(p)
        if big:                                          # too big to calculate here: said, never a silent skip
            return BIG_NOTE.format(why=big)
        if not _uncached(p):
            big = _count_reason(p)
            return BIG_NOTE.format(why=big) if big else ""
        why = str(recalc_failed or "").strip()
        if not why:
            from meshpool_harness import office_runtime
            why = office_runtime.unavailable_reason()
        return NO_VALUES_NOTE.format(why=why.rstrip(".")) if why else PENDING_NOTE
    except Exception:  # noqa: BLE001 - a note never breaks a tool
        return ""


def _open_elsewhere(path: Path) -> bool:
    """Its lock file sits next to it: Excel or LibreOffice has it open."""
    return (path.with_name("~$" + path.name).exists() or path.with_name("~$" + path.name[2:]).exists()
            or path.with_name(f".~lock.{path.name}#").exists())


def blank_reason(path) -> str:
    """Why fill() left a workbook's formula results blank, in plain words."""
    if _open_elsewhere(Path(path)):
        return "the file is open in another app, so meshpool did not change it"
    if _KNOWN.get(_key(path)):
        return _KNOWN[_key(path)]
    big = skipped_reason(path)
    if big:
        return big
    from meshpool_harness import office_runtime
    return office_runtime.unavailable_reason() or "LibreOffice could not calculate them"


def missing_after_fill(path) -> bool:
    """True when the workbook still has formulas with no stored result (fill() could not calculate them), or when it
    was too big for meshpool to calculate at all (skipped_reason): its results were not checked either way. An
    empty text that fill() stored, the result of =IF(A1="","",A1*2), is a result, though the file shows none there."""
    try:
        if (k := _key(path)) in _KNOWN:
            return bool(_KNOWN[k])
        return bool(_size_reason(path)) or bool(set(_uncached(path) or ()) - _EMPTY.get(_key(path), set())) or bool(_count_reason(path))
    except Exception:  # noqa: BLE001
        return False


def _recalc_profile(prof: Path) -> None:
    """A one-off LibreOffice profile that recalculates every formula on load (and carries meshpool's fonts), as the
    shared LibreOffice's profile does. The one-off runs below are the fallback when the shared one cannot be used;
    with a bare new profile they read back the values cached in the file, so an edited input gave the old result
    (Mac and Windows, Dec 2026 office audit: A2 = 20 where 30 is right)."""
    try:
        from engines.forge.common import _profile_fonts
        _profile_fonts(Path(prof))
    except Exception as _e:  # noqa: BLE001 - the run still goes ahead; the values check says when it is unsure
        from meshpool_harness.core.swallowed import swallowed
        swallowed(_e, "xl_values._recalc_profile")


def calculated_file(path, timeout: float):
    """(a copy of path that LibreOffice calculated, its temp folder); None when it could not. The caller takes the folder away."""
    try:
        from meshpool_harness import lo_run, lo_session, office_runtime, xl_tables
        exe = office_runtime.find_soffice()
        if not exe:
            return None
        tmp = tempfile.mkdtemp(prefix="meshpool-lo-recalc-")
        made = lo_session.convert(exe, str(path), "xlsx", tmp, max(1, timeout), recalc=True)
        if made is None:
            prof = Path(tmp) / "lo-profile"
            _recalc_profile(prof)        # recalculate on load: without it the cached (stale) values come back
            try:                         # clean environment, own process group, a slow first start tried again
                lo_run.run_soffice([exe, f"-env:UserInstallation={prof.as_uri()}", "--headless", "--calc",
                                            "--norestore", "--convert-to", "xlsx", "--outdir", str(Path(tmp) / "out"),
                                            str(path)], max(1, timeout))
            except Exception:  # noqa: BLE001 - a timeout: no values, and no scratch folder left behind
                shutil.rmtree(tmp, ignore_errors=True)
                return None
            made = Path(tmp) / "out" / (Path(path).stem + ".xlsx")
        if not made or not Path(made).is_file():
            shutil.rmtree(tmp, ignore_errors=True)
            return None
        xl_tables.right(path, made)
        return Path(made), tmp
    except Exception:  # noqa: BLE001
        return None


def _recalculated(path, timeout: float):
    """An openpyxl data_only workbook of a LibreOffice-recalculated copy of path, and its temp folder; or None."""
    got = calculated_file(path, timeout)
    if got is None:
        return None
    try:
        import openpyxl
        return openpyxl.load_workbook(got[0], data_only=True), got[1]
    except Exception:  # noqa: BLE001
        shutil.rmtree(got[1], ignore_errors=True)
        return None


def own_error(formula: str, value):
    """The error a person sees in Excel. LibreOffice 26.2, the one the app brings, calls a formula with #REF! written in it #NAME?."""
    if value != "#NAME?":
        return value
    bare = "".join(str(formula).split('"')[::2])                 # not what stands in quotes
    return next((e for e in ("#REF!", "#DIV/0!", "#VALUE!", "#N/A", "#NUM!", "#NULL!") if e in bare), value)


def _compute(path, timeout: float, quick: bool = False) -> dict | None:
    """quick=True (the preview): the everyday formulas are worked out in Python first. A file written back (fill)
    always gets LibreOffice's results, never this calculator's."""
    try:
        if Path(path).stat().st_size > MAX_BYTES:
            return None
    except OSError:
        return None
    key = _key(path)
    need = _uncached(path)
    if not need:
        if need == {}:
            _done(key)                                # nothing to fill in this version of the file
        return None
    vals = {}
    try:
        if quick:
            from meshpool_harness import xl_eval
            vals = xl_eval.compute(path, need, whole=True)
    except Exception:  # noqa: BLE001
        vals = {}
    need = {k: f for k, f in need.items() if k not in vals}
    if not need:
        return vals or None
    got = _recalculated(path, timeout)
    if got is None:
        return vals or None
    wb, tmp = got
    try:
        for (sheet, cell) in need:
            if sheet in wb.sheetnames:
                v = wb[sheet][cell].value        # openpyxl reads the empty text of =IF(A1="","",A1*2) as None; it was "not
                vals[(sheet, cell)] = "" if v is None else own_error(need[(sheet, cell)], v)     # calculated" under a workbook with every result in it
        return vals or None
    finally:
        wb.close()
        shutil.rmtree(tmp, ignore_errors=True)


def values(path, timeout: float = 25) -> dict | None:
    """Computed values for the formula cells of path that have none stored (see the module doc). Once per file version."""
    try:
        st = Path(path).stat()
    except OSError:
        return None
    key = (str(path), st.st_mtime_ns, st.st_size)
    with _LOCK:
        if key in _CACHE:
            return _CACHE[key]
    res = _compute(path, timeout, quick=True)
    with _LOCK:
        for k in [k for k in _CACHE if k[0] == key[0]]:
            _CACHE.pop(k, None)
        if len(_CACHE) > 16:
            _CACHE.pop(next(iter(_CACHE)))
        _CACHE[key] = res
    return res


def _cell_xml(attrs: str, f: str, v) -> str | None:
    """One <c> element: attrs is its whole attribute string (r included), f its formula element, v the value."""
    from datetime import date, datetime, time as dtime
    attrs = re.sub(r'\st="[^"]*"', "", attrs)
    t = ""
    if isinstance(v, bool):
        t, text = ' t="b"', "1" if v else "0"
    elif isinstance(v, (int, float)):
        text = repr(float(v)) if isinstance(v, float) else str(v)
    elif isinstance(v, (datetime, date, dtime)):
        from openpyxl.utils.datetime import to_excel
        text = repr(float(to_excel(v)))
    elif isinstance(v, str):
        t, text = (' t="e"' if v.strip() in _ERRORS else ' t="str"'), escape(v)
    else:
        return None
    return f'<c{attrs}{t}>{f}<v>{text}</v></c>'


# One <c> element at a time: a self-closing <c .../> (no formula, left alone) or <c ...>...</c> that never runs past its
# own </c>. B1: a lazy ".*?</f>" across the sheet let a formula cell with no <v> swallow the cells after it, up to the
# next empty <v>, and the whole span was written back as one cell (B1 and A2 deleted from the sheet).
_CELL = re.compile(r'<c\b([^>]*?)(?:/>|>((?:(?!</c>).)*)</c>)', re.S)
_REF = re.compile(r'\sr="([A-Z]+\d+)"')
_FORMULA = re.compile(r'\s*(<f\b[^>]*?(?:/>|>(?:(?!</f>).)*</f>))\s*(?:<v\s*/>|<v\s*>\s*</v>)?\s*', re.S)


def _fill_xml(xml: str, cells: dict) -> tuple[str, int]:
    """xml of a sheet part with the values of cells ({"B2": value}) stored in those formula cells whose <v> is empty or
    missing. Every other cell, and all text between cells, stays byte for byte. Returns (xml, cells filled)."""
    n = 0

    def sub(m):
        nonlocal n
        inner = m.group(2)
        ref = _REF.search(m.group(1) or "")
        if inner is None or ref is None or ref.group(1) not in cells:
            return m.group(0)
        fm = _FORMULA.fullmatch(inner)                # only <f> and an empty or missing <v>, nothing else
        if fm is None:
            return m.group(0)
        new = _cell_xml(m.group(1), fm.group(1), cells[ref.group(1)])
        if new is None:
            return m.group(0)
        n += 1
        return new

    return _CELL.sub(sub, xml), n


_SI = re.compile(r"<si\b[^>]*>(.*?)</si>", re.S)
_T = re.compile(r"<t\b[^>]*>(.*?)</t>", re.S)
_TYPE = re.compile(r'\st="([^"]*)"')


def _shared_strings(z: zipfile.ZipFile) -> list[str]:
    from html import unescape                      # openpyxl writes Arabic as &#1575;
    try:
        xml = z.read("xl/sharedStrings.xml").decode("utf-8", "replace")
    except KeyError:
        return []
    return [unescape("".join(_T.findall(si))) for si in _SI.findall(xml)]


def _cell_text(attrs: str, inner: str | None, shared: list[str]):
    from html import unescape                      # openpyxl writes Arabic as &#1575;
    t = _TYPE.search(attrs or "")
    kind = t.group(1) if t else ""
    if inner is None or "<f" in inner:
        return None
    if kind == "s":
        v = re.search(r"<v>\s*(\d+)\s*</v>", inner)
        i = int(v.group(1)) if v else -1
        return shared[i] if 0 <= i < len(shared) else None
    if kind == "inlineStr":
        return unescape("".join(_T.findall(inner)))
    return None


_ERROR_CELL = re.compile(rb"""<(?:\w+:)?c\s[^>]*?\br="([A-Z]+\d+)"[^>]*?\bt="e"[^>]*>(?:(?!</(?:\w+:)?c>).)*?<(?:\w+:)?v>([^<]+)<""", re.S)


def saved_errors(path) -> list[tuple[str, str, str, int]]:
    """[(sheet, its first cell with an error value, the value, how many there are)] as the file was saved, read without opening the workbook."""
    out = []
    with zipfile.ZipFile(path) as z:
        for sheet, part in _sheet_parts(z).items():
            if part.startswith("xl/worksheets/") and (got := _ERROR_CELL.findall(z.read(part))):
                out.append((sheet, got[0][0].decode(), got[0][1].decode(), len(got)))
    return out


def _texts(path) -> dict:
    """{sheet: {cell: the text it holds, 0 for a figure or a formula, None for nothing}} of a workbook, from its parts."""
    with zipfile.ZipFile(path) as z:
        shared, out = _shared_strings(z), {}
        for sh, part in _sheet_parts(z).items():
            held = out[sh] = {}
            for m in _CELL.finditer(z.read(part).decode("utf-8")):
                if ref := _REF.search(m.group(1) or ""):
                    t = _cell_text(m.group(1), m.group(2), shared)
                    held[ref.group(1)] = t if t is not None else 0 if "<v" in (m.group(2) or "") or "<f" in (m.group(2) or "") else None
    return out


def link_text_refs(path, stood=b"") -> list[str]:
    """Turn every reference typed as text ('Valuation!$B$58' in a Cover answer cell, 0.0.35 live DCF) into the formula
    it should be, so the cell shows its number; fill() then stores the value. The rest of the file stays byte for byte.
    Returns the cells changed ("Cover!B14"); [] when none or when it could not be done (the file is left as it was).
    stood: the workbook as the person had it before the turn, b"" for one that the turn made, None when that isn't known. What stood there as text is the
    person's and stays: the answer says so (1 Jan 2027: asked for a bold heading, the app turned their cells into formulas after "I left it as it is"). For
    a new file it may be a function that gives the words of the person's other workbooks (xl_origin.words_before), since a sheet copied from one of them is
    theirs, too; it is asked only when there is such a reference, and None from it means that nobody knows."""
    import io

    from openpyxl.utils.cell import coordinate_to_tuple

    from meshpool_harness import xl_cells as XC
    path = Path(path)
    if stood is None or _open_elsewhere(path):
        return []
    changed: list[str] = []
    tmp = path.with_name(path.name + f".meshpool-link-{os.getpid()}.tmp")
    try:
        with zipfile.ZipFile(path) as zin:
            parts = _sheet_parts(zin)
            names = list(parts)
            now, had = _texts(path), {sh: {str(t).strip() for t in held.values() if t} for sh, held in (_texts(io.BytesIO(stood)) if isinstance(stood, bytes) and stood else {}).items()}
            new_parts, words = {}, None
            for sh, part in parts.items():
                if XC.LISTING_SHEET.search(sh):
                    continue
                xml = zin.read(part).decode("utf-8")
                held = now[sh]
                at = {coordinate_to_tuple(ref): ref for ref in held}
                hits = {at[k]: f for k, f in XC.text_ref_cells({k: held[ref] for k, ref in at.items()}, names).items()}
                if hits and callable(stood) and (words := stood() if words is None else words) is None:
                    return []
                theirs = (words or ()) if callable(stood) else had.get(sh, set().union(*had.values()))      # a sheet under a new name: whatever stood anywhere
                hits = {ref: f for ref, f in hits.items() if str(held[ref]).strip() not in theirs}

                def sub(m, hits=hits):
                    ref = _REF.search(m.group(1) or "")
                    if not ref or ref.group(1) not in hits:
                        return m.group(0)
                    attrs = _TYPE.sub("", m.group(1)).rstrip()
                    return f"<c{attrs}><f>{escape(hits[ref.group(1)][1:])}</f></c>"
                if hits:
                    new_parts[part] = _CELL.sub(sub, xml)
                    changed += [f"{sh}!{r}" for r in sorted(hits)]
            if not new_parts:
                return []
            with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zout:
                for info in zin.infolist():
                    data = new_parts[info.filename].encode("utf-8") if info.filename in new_parts else zin.read(info.filename)
                    zout.writestr(info, data)
        os.replace(tmp, path)
        return changed
    except Exception:  # noqa: BLE001 - the file stays as it was
        return []
    finally:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass


def _sheet_parts(z: zipfile.ZipFile) -> dict:
    """{sheet name: its part name in the zip}."""
    wbx = z.read("xl/workbook.xml").decode("utf-8", "replace")
    rels = z.read("xl/_rels/workbook.xml.rels").decode("utf-8", "replace")
    target = {}
    for m in re.finditer(r"<Relationship\b[^>]*>", rels):
        i, t = re.search(r'\bId="([^"]*)"', m.group(0)), re.search(r'\bTarget="([^"]*)"', m.group(0))
        if i and t:
            target[i.group(1)] = t.group(1)
    out = {}
    for m in re.finditer(r"<sheet\b[^>]*>", wbx):
        n, r = re.search(r'\bname="([^"]*)"', m.group(0)), re.search(r'\br:id="([^"]*)"', m.group(0))
        if n and r and r.group(1) in target:
            t = target[r.group(1)].lstrip("/")
            out[_unescape(n.group(1))] = t if t.startswith("xl/") else "xl/" + t
    return out


def _unescape(s: str) -> str:
    return s.replace("&lt;", "<").replace("&gt;", ">").replace("&quot;", '"').replace("&apos;", "'").replace("&amp;", "&")


def fill(path, timeout: float = 25, before: bytes | None = None, notes: list | None = None) -> int:
    """Write the computed results into the formula cells of path that have none. Returns how many cells were filled;
    0 when nothing needed it or it could not be done (the file is then left as it was). before: the workbook as it was
    before the change; a result LibreOffice cannot calculate keeps its value from there, and `notes` gets the sentence
    that says so (xl_keep.py)."""
    path = Path(path)
    # a workbook open in Excel or LibreOffice is never rewritten under it (its lock file sits next to it)
    if _open_elsewhere(path):
        return 0
    key = _key(path)
    if key is not None and key in _DONE:            # this version was filled or needed nothing (the agent's loop
        return 0                                    # and the turn's end both ask)
    vals = _compute(path, timeout)
    if not vals:
        return 0
    if before:
        from meshpool_harness import xl_keep
        vals, said = xl_keep.keep(path, _uncached(path) or {}, vals, before, timeout)
        if said and notes is not None:
            notes.append(said)
    by_sheet: dict = {}
    for (sheet, cell), v in vals.items():
        by_sheet.setdefault(sheet, {})[cell] = v
    n, tmp = 0, path.with_name(path.name + f".meshpool-{os.getpid()}.tmp")
    try:
        with zipfile.ZipFile(path) as zin:
            parts = _sheet_parts(zin)
            want = {parts[s]: c for s, c in by_sheet.items() if s in parts}
            with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zout:
                for info in zin.infolist():
                    data = zin.read(info.filename)
                    cells = want.get(info.filename)
                    if cells:
                        xml, k = _fill_xml(data.decode("utf-8"), cells)
                        if k:
                            data, n = xml.encode("utf-8"), n + k
                    zout.writestr(info, data)
        if n:
            os.replace(tmp, path)
            _done(_key(path))
            with _LOCK:
                if len(_EMPTY) > 64:
                    _EMPTY.pop(next(iter(_EMPTY)))
                _EMPTY[_key(path)] = {k for k, v in vals.items() if v == ""}
        return n
    except Exception:  # noqa: BLE001 - the file stays as it was
        return 0
    finally:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass


# ------------------------------------------------------------------------------------------------ a workbook in memory
class _Sheet:
    def __init__(self):
        self._cells = {}


class Results:
    """The results of a workbook in memory, in the shape graph.Book reads them."""

    def __init__(self, got: dict, wb):
        from openpyxl.styles.numbers import is_date_format
        from openpyxl.utils.datetime import from_excel
        titles = wb.sheetnames
        self._by = {t: _Sheet() for t in titles}
        self.sheetnames = list(titles)
        self.worksheets = list(self._by.values())
        for (t, r, c), v in got.items():
            if type(v) in (int, float) and v >= 1 and is_date_format(wb[t]._cells[r, c].number_format):      # =EOMONTH(B1,1) shows a date
                try:
                    v = from_excel(v)           # the small calculator counts days from 1900, whatever the workbook does
                except (ValueError, OverflowError):
                    pass
            self._by[t]._cells[r, c] = _Value(v)

    def __getitem__(self, title):
        return self._by[title]


class _Value:
    def __init__(self, value):
        self.value = value


def worked_out(wb) -> tuple[dict, list]:
    """({(sheet, row, column): result} of every formula, the cells that can't be worked out here). By the small calculator; what it doesn't know, by LibreOffice."""
    from meshpool_harness import xl_eval
    from meshpool_harness import xl_refs as XR
    need, had = [], {ws.title: set(ws._cells) for ws in wb.worksheets}
    for ws in wb.worksheets:
        need += [(ws.title, r, c) for (r, c), x in ws._cells.items() if XR._is_formula(XR._raw(getattr(x, "value", None)))]

    def run():
        got, left, calc = {}, [], xl_eval.Calc(wb, wb, fresh=True)
        for t, r, c in need:
            try:
                v = calc.cell(t, f"{XR.name_of('col', c)}{r}")
            except xl_eval.XlError as e:
                v = e
            except Exception:  # noqa: BLE001 - a formula this calculator doesn't know
                left.append((t, r, c))
                continue
            got[t, r, c] = v.code if isinstance(v, xl_eval.XlError) else v
        return got, left
    got, left = xl_eval.deep(run)
    for ws in wb.worksheets:                          # cells that were only looked at
        for key in [k for k in ws._cells if k not in had[ws.title]]:
            if getattr(ws._cells[key], "value", None) is None:
                del ws._cells[key]
    if left:
        more = _by_office(wb)
        for key in left:
            if key in more:
                got[key] = more[key]
        left = [k for k in left if k not in more]
    return got, left


def _by_office(wb) -> dict:
    """{(sheet, row, column): value} of the workbook as LibreOffice works it out, {} without one. Pictures and macros stay out of the copy: writing them
    once closes them."""
    import shutil
    import tempfile
    from pathlib import Path

    from meshpool_harness import office_runtime
    if not office_runtime.find_soffice():
        return {}
    keep = [(ws, ws._images, ws._charts, getattr(ws, "_pivots", []), ws.legacy_drawing) for ws in wb.worksheets]
    vba, folder = wb.vba_archive, tempfile.mkdtemp(prefix="meshpool-results-")
    try:
        for ws, *_ in keep:
            ws._images, ws._charts, ws._pivots, ws.legacy_drawing = [], [], [], None
        wb.vba_archive = None
        path = Path(folder) / "book.xlsx"
        wb.save(path)
        got = _recalculated(path, 60)
        if got is None:
            return {}
        done, tmp = got
        try:
            return {(ws.title, r, c): x.value for ws, home in zip(done.worksheets, wb.worksheets) if ws.title == home.title for (r, c), x in ws._cells.items() if x.value is not None}
        finally:
            done.close()
            shutil.rmtree(tmp, ignore_errors=True)
    except Exception:  # noqa: BLE001 - no second opinion then; the cells are named as not worked out
        return {}
    finally:
        for ws, images, charts, pivots, legacy in keep:
            ws._images, ws._charts, ws._pivots, ws.legacy_drawing = images, charts, pivots, legacy
        wb.vba_archive = vba
        shutil.rmtree(folder, ignore_errors=True)
