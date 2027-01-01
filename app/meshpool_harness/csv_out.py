"""The CSV of a workbook, with its dates as the workbook has them (hunt 13.1-h16).

LibreOffice writes the values of the cells: 73.1666% in full, and each date month first, so a list that shows 01/09/2017 had
09/01/2017 in its CSV. Asked for the cells as they are shown, it gives the right dates and cuts the figures (73.2%). So both
are made, and the dates are taken from the second. A date format that names no order of its own (Excel's short date follows
the computer) or leaves out a part of the date ("Sep 17") is written as 2017-09-01."""
from __future__ import annotations

import re
import zipfile
from pathlib import Path

SHOWN = "csv:Text - txt - csv (StarCalc):44,34,76,1,,0,false,true"      # comma, ", UTF-8, from line 1, no types, language, quotes, as shown
MONTH_FIRST = ("The dates in it stand month first (10/25/2017), also where the workbook shows the day first: making them as shown failed. "
               "Run convert_document once more before you hand it over.")
_FIELD = re.compile(r'((?:"(?:[^"]|"")*"|[^",\n])*)(,|\n|\Z)')
_DATE = re.compile(r"\d{1,2}[/.-]\d{1,2}[/.-]\d{4}(?: (\d{1,2}:\d\d:(\d\d).*))?")
_DAY, _TIME = "yyyy-mm-dd", "yyyy-mm-dd hh:mm:ss"


def _letters(code: str) -> str:
    """The first section of a number format without its words and its colour or language."""
    return re.sub(r'"[^"]*"|\[[^\]]*\]|\\.|[_*].', "", code.replace("&quot;", '"')).split(";")[0].lower()


def dated(src: Path, into: Path) -> tuple[Path, bool]:
    """(src, or a copy whose dates without an order or a part have a format that says all, whether codes keep leading zeros by a format)."""
    try:
        with zipfile.ZipFile(src) as z:
            name = next((n for n in z.namelist() if n.lower() == "xl/styles.xml"), None)
            css = z.read(name).decode("utf-8") if name else ""
            codes = dict([next(iter(re.findall(rf'\b{k}="([^"]*)"', t)), "") for k in ("numFmtId", "formatCode")] for t in
                         re.findall(r"<(?:\w+:)?numFmt\b[^>]*>", css))
            own = {"14": "", "15": "", "16": "", "17": "", "22": "h"}

            def whole(m):
                code = _letters(codes.get(m[2], own.get(m[2], "0")))
                day = re.search("[yd]", code) or "m" in code and not re.search(r"[hs:0#?]", code)      # "September" alone; not minutes, nor [h]:mm
                if m[2] not in codes and m[2] not in own or not day and m[2] not in own or \
                        all(x in code for x in ("yyy", "m", "d")) or "general" in code:
                    return m[0]
                return f'{m[1]}{"9002" if re.search("[hs]", code) else "9001"}"'
            cells = re.search(r"<(?:\w+:)?cellXfs\b.*?</(?:\w+:)?cellXfs>", css, re.S)
            new = re.sub(r'(<(?:\w+:)?xf\b[^>]*?\bnumFmtId=")(\d+)"', whole, cells[0]) if cells else ""
            zeros = any(re.fullmatch("0{2,}", _letters(x)) for x in codes.values())
            if not cells or new == cells[0]:
                return src, zeros
            css = css.replace(cells[0], new)
            pre = re.search(r"<(\w+:)?styleSheet\b", css)[1] or ""
            more = "".join(f'<{pre}numFmt numFmtId="{i}" formatCode="{c}"/>' for i, c in (("9001", _DAY), ("9002", _TIME)))
            if re.search(r"</(?:\w+:)?numFmts>", css):
                css = re.sub(r"(</(?:\w+:)?numFmts>)", lambda m: more + m[1], css, count=1)
            else:
                css = re.sub(r"(<(?:\w+:)?styleSheet\b[^>]*>)", lambda m: f"{m[1]}<{pre}numFmts>{more}</{pre}numFmts>", css, count=1)
            into.mkdir(parents=True, exist_ok=True)
            with zipfile.ZipFile(into / src.name, "w", zipfile.ZIP_DEFLATED) as out:
                for x in z.infolist():
                    out.writestr(x, css.encode("utf-8") if x.filename == name else z.read(x))
        return into / src.name, zeros
    except (OSError, zipfile.BadZipFile, RuntimeError, UnicodeDecodeError, TypeError):
        return src, False


def _fields(text: str) -> list[tuple[str, str]]:
    return [m.groups() for m in _FIELD.finditer(text)]


def has_dates(made: Path) -> bool:
    return any(_DATE.fullmatch(f) for f, _ in _fields(made.read_text(encoding="utf-8")))


def merge(made: Path, shown: Path) -> str:
    """The dates and the codes of `shown` into `made`; what is to be said about them."""
    text = made.read_bytes().decode("utf-8")
    a, b = _fields(text), _fields(shown.read_bytes().decode("utf-8"))
    if [x for _, x in a] != [x for _, x in b] or "".join(map("".join, a)) != text:
        return MONTH_FIRST
    out, cut = [], 0
    for (raw, end), (seen, _) in zip(a, b):
        m, new = _DATE.fullmatch(raw), raw
        if m and seen != raw:
            new = seen if not m[1] or ":" in seen else f'{seen[:-1]} {m[1]}"' if seen.endswith('"') else f"{seen} {m[1]}"
            cut += bool(m[2]) and m[2] != "00" and ":" in seen and not re.search(rf":{m[2]}\b", seen)
        elif seen != raw and raw.isdigit() and seen.isdigit() and int(raw) == int(seen):
            new = seen                                     # 000042, which the cell holds as 42
        out.append(new + end)
    made.write_bytes("".join(out).encode("utf-8"))
    return f"{cut} time{'s' if cut > 1 else ''} in it stand{'' if cut > 1 else 's'} without the seconds, as in the workbook." if cut else ""
